"""Landsat Collection 2 QA_PIXEL counting and QA_RADSAT reserved-bit check.

Bit definitions mirror the pilot diagnostics in
``research/pilot/landsat.py`` exactly: bit 0 is fill (a pixel with bit 0
unset is usable/``good``), bit 6 is the clear bit, and the expected-clear
condition is bits 1 and 3 (dilated cloud and cloud) both unset.

Contract v2 (``landsat-qa-v2``, Dec 2026) promotes only the QA_RADSAT
reserved-bit claim below. The cloud-cover comparison
(:func:`check_cloud_cover`) is diagnostic-only: it reports the exact
clear percentage, the expected clear percentage ``100 - CLOUD_COVER``
(the MTL value is a cloud, not clear, percentage), and their gap, and
it never returns a SAT/UNSAT verdict, mirroring the diagnostic-only
sub-claims in ``ingest/rrqpe/checker.py``. The v1 verdict claim was
retired after the 480-scene audit found 349 provenance-gated
disagreements (median gap 3.08 percentage points against the v1
1/2-point allowance): MTL ``CLOUD_COVER`` is the CFMask scene
percentage over the entire WRS scene (USGS LSDS-1619 v6 section 6.1.1
defers the Cloud Cover Assessment to LSDS-1747 section 4.4.18), while
the QA_PIXEL clear-bit fraction is over usable Level-2 pixels with the
Table 6-2/6-3 dilated-cloud and water handling — different quantities,
with no USGS-stated allowance between them.

Provenance gate (pilot rule, kept for the verdict claims): a verified
contradiction (UNSAT) requires supplier lineage. ``provenance`` must
carry a hex digest under one of :data:`SUPPLIER_CHECKSUM_KEYS`; a
locally computed hash establishes future identity only and can never
ground UNSAT, so an otherwise-UNSAT verdict-claim result without a
supplier checksum is forced to UNKNOWN (the exported SMT-LIB still
encodes the contradiction). The diagnostic cloud comparison records
provenance verification informationally and is never gated by it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import numpy as np
import z3

from ingest.verification.core import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, run_solver

DIAGNOSTIC = "DIAGNOSTIC"


__all__ = [
    "DIAGNOSTIC",
    "ERROR",
    "SAT",
    "SUPPLIER_CHECKSUM_KEYS",
    "SUPPLIER_CHECKSUM_LENGTHS",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "BAND_TO_RADSAT_BIT",
    "L1_SATURATION_DN",
    "RESERVED_RADSAT_BITS",
    "TERRAIN_OCCLUSION_BIT",
    "CloudCoverResult",
    "QaCounts",
    "RadsatCounts",
    "RadsatResult",
    "SaturationL1BandResult",
    "SaturationL1Result",
    "check_cloud_cover",
    "check_radsat_reserved",
    "check_saturation_against_l1",
    "count_qa",
    "count_radsat",
    "format_fraction",
    "has_supplier_checksum",
]

# Provenance mapping keys accepted as a supplier (LandsatLook/STAC
# checksum or supplier digest) lineage field. A bare ``sha256`` /
# ``checksum`` key is deliberately NOT accepted: the caller must name
# supplier lineage, because a locally computed hash is not supplier
# provenance. The last four keys name forms verified on real served
# bytes in Dec 2026 (WS5): Planetary Computer's Azure ``Content-MD5``
# header (base64 MD5, passed as hex), CDSE S3 single-part ETags (MD5),
# and STAC ``file:checksum`` multihash suffixes (USGS SHA-512, CDSE
# SHA3-256; the audit strips the multihash prefix only after verifying
# the suffix against the downloaded bytes). Multipart S3 ETags
# (``<md5>-<n>``) are not hex digests and stay rejected by the length
# check below.
SUPPLIER_CHECKSUM_KEYS: tuple[str, ...] = (
    "supplier_checksum",
    "supplier_checksum_sha256",
    "supplier_sha256",
    "supplier_digest",
    "supplierSha256",
    "landsatlook_checksum",
    "stac_checksum",
    "supplier_content_md5",
    "supplier_s3_etag_md5",
    "supplier_checksum_sha512",
    "supplier_checksum_sha3_256",
)

# Hex-digest lengths accepted per key. Keys naming a specific algorithm
# accept only that algorithm's length (an MD5 key carrying a 64-hex
# SHA-256 verifies nothing); generic lineage keys accept any standard
# digest length (32 MD5, 40 SHA-1, 64 SHA-256/SHA3-256, 128 SHA-512).
SUPPLIER_CHECKSUM_LENGTHS: dict[str, frozenset[int]] = {
    "supplier_checksum": frozenset((32, 40, 64, 128)),
    "supplier_checksum_sha256": frozenset((64,)),
    "supplier_sha256": frozenset((64,)),
    "supplier_digest": frozenset((32, 40, 64, 128)),
    "supplierSha256": frozenset((64,)),
    "landsatlook_checksum": frozenset((32, 40, 64, 128)),
    "stac_checksum": frozenset((32, 40, 64, 128)),
    "supplier_content_md5": frozenset((32,)),
    "supplier_s3_etag_md5": frozenset((32,)),
    "supplier_checksum_sha512": frozenset((128,)),
    "supplier_checksum_sha3_256": frozenset((64,)),
}


def format_fraction(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def has_supplier_checksum(provenance: Mapping[str, Any] | None) -> bool:
    """True iff ``provenance`` carries a supplier checksum field holding a hex digest.

    Lengths are enforced per key (:data:`SUPPLIER_CHECKSUM_LENGTHS`):
    algorithm-named keys accept only their algorithm's hex length,
    generic lineage keys accept any standard digest length. Any other
    value under a supplier key does not verify provenance.
    """
    if provenance is None:
        return False
    for key in SUPPLIER_CHECKSUM_KEYS:
        value = provenance.get(key)
        if isinstance(value, str):
            candidate = value.strip().lower()
            if len(candidate) in SUPPLIER_CHECKSUM_LENGTHS[key] and all(c in "0123456789abcdef" for c in candidate):
                return True
    return False


@dataclass(frozen=True)
class QaCounts:
    total: int
    usable: int
    fill: int
    clear: int
    dilated_cloud: int
    cloud: int
    cloud_or_dilated_cloud: int
    clear_bit_mismatch: int

    @property
    def good(self) -> int:
        return self.usable

    @property
    def clear_count(self) -> int:
        return self.clear

    @property
    def clear_percent(self) -> Fraction | None:
        if self.usable == 0:
            return None
        return Fraction(self.clear * 100, self.usable)


def count_qa(qa: np.ndarray) -> QaCounts:
    """Count QA_PIXEL bits using the pilot definitions exactly.

    ``qa`` is cast to ``uint16`` as the pilot does, regardless of the
    stored integer dtype. Counts are over the whole array (no shape or
    grid requirement here; grid identity is a separate pilot check).
    """
    values = np.asarray(qa).astype(np.uint16)
    good = (values & 1) == 0
    clear_bit = (values & (1 << 6)) != 0
    dilated_cloud = (values & (1 << 1)) != 0
    cloud = (values & (1 << 3)) != 0
    expect_clear = (values & ((1 << 1) | (1 << 3))) == 0
    usable = int(np.count_nonzero(good))
    return QaCounts(
        total=int(values.size),
        usable=usable,
        fill=int(values.size - usable),
        clear=int(np.count_nonzero(good & clear_bit)),
        dilated_cloud=int(np.count_nonzero(good & dilated_cloud)),
        cloud=int(np.count_nonzero(good & cloud)),
        cloud_or_dilated_cloud=int(np.count_nonzero(good & (dilated_cloud | cloud))),
        clear_bit_mismatch=int(np.count_nonzero(good & (clear_bit != expect_clear))),
    )


@dataclass(frozen=True)
class CloudCoverResult:
    # Diagnostic-only under contract v2: ``status`` is always
    # ``DIAGNOSTIC`` and never a SAT/UNSAT/UNKNOWN verdict. ``smtlib``
    # is always empty (no claim is encoded) and solver fields are None.
    status: str
    detail: str
    counts: QaCounts
    smtlib: str
    computed_percent: Fraction | None
    reported: Fraction | None
    expected_clear_percent: Fraction | None
    gap_percent: Fraction | None
    solver_name: str | None
    solver_version: str | None
    provenance_verified: bool


def check_cloud_cover(
    counts: QaCounts,
    reported: Fraction | None,
    provenance: Mapping[str, Any] | None = None,
) -> CloudCoverResult:
    """Report the cloud-cover comparison as a diagnostic (never a verdict).

    ``reported`` is the MTL ``CLOUD_COVER`` percentage (a cloud fraction),
    so the expected clear percentage is ``100 - reported`` and
    ``gap_percent`` is ``computed_percent - expected_clear_percent``
    in percentage points (signed). The MTL value and the QA clear-bit
    fraction are different quantities (see module docstring), so no
    tolerance interval is applied and no SAT/UNSAT verdict is issued
    under any provenance: ``status`` is always ``DIAGNOSTIC``.
    ``usable == 0`` or ``reported is None`` leaves the gap undefined
    (``gap_percent is None``). ``provenance_verified`` records whether
    a supplier checksum field (see :data:`SUPPLIER_CHECKSUM_KEYS`) was
    supplied, for identity only; it gates nothing here.
    """
    computed = counts.clear_percent
    verified = has_supplier_checksum(provenance)
    expected_clear = Fraction(100) - reported if reported is not None else None
    gap = computed - expected_clear if computed is not None and expected_clear is not None else None
    if computed is None:
        detail = "diagnostic only; usable pixel count is zero, clear percentage and gap are undefined"
    elif reported is None:
        detail = "diagnostic only; no reported CLOUD_COVER percentage was supplied, gap is undefined"
    else:
        assert computed is not None and expected_clear is not None and gap is not None
        detail = (
            "diagnostic only (landsat-qa-v2): MTL CLOUD_COVER and the QA_PIXEL clear-bit fraction "
            "are related but different quantities and carry no verdict "
            f"(computed clear {format_fraction(computed)}%, expected clear "
            f"{format_fraction(expected_clear)}%, gap {format_fraction(gap)} percentage points)"
        )
    return CloudCoverResult(
        status=DIAGNOSTIC,
        detail=detail,
        counts=counts,
        smtlib="",
        computed_percent=computed,
        reported=reported,
        expected_clear_percent=expected_clear,
        gap_percent=gap,
        solver_name=None,
        solver_version=None,
        provenance_verified=verified,
    )


# --- QA_RADSAT saturation claim (Wave 0) -------------------------------------
#
# Guide-pinned bit assignments (USGS LSDS-1619 v6, Table 6-4): bits 0-6 are
# saturation in bands 1-7, bit 8 is saturation in band 9, bit 11 is terrain
# occlusion, and bits 7, 9, 10, 12-15 are unused and must be 0. Saturation
# itself is a sensor-capture (Level-1) phenomenon (DN 65535 or rollover to
# the low end of the valid range); surface-reflectance DN == 65535 counts
# are not the saturated population, so the promoted Level-2-internal claim
# is the reserved-bit discipline. The matched-Level-1 cross-check below is
# one-directional by guide construction: every Level-1 DN == 65535 pixel
# must carry its band's saturation bit. Rollover-form saturation has no
# numeric low-end bound in the guide and is never claimed.

BAND_TO_RADSAT_BIT: dict[int, int] = {1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 7: 6, 9: 8}
RESERVED_RADSAT_BITS: tuple[int, ...] = (7, 9, 10, 12, 13, 14, 15)
TERRAIN_OCCLUSION_BIT = 11
L1_SATURATION_DN = 65535


@dataclass(frozen=True)
class RadsatCounts:
    total: int
    band_saturation: tuple[tuple[int, int], ...]
    terrain_occlusion: int
    reserved_nonzero: int

    def count_for_band(self, band: int) -> int:
        return dict(self.band_saturation)[band]


def count_radsat(qa: np.ndarray) -> RadsatCounts:
    """Count QA_RADSAT bits using the LSDS-1619 v6 Table 6-4 assignments."""
    values = np.asarray(qa).astype(np.uint16)
    reserved_mask = 0
    for bit in RESERVED_RADSAT_BITS:
        reserved_mask |= 1 << bit
    return RadsatCounts(
        total=int(values.size),
        band_saturation=tuple((band, int(np.count_nonzero(values & (1 << bit)))) for band, bit in sorted(BAND_TO_RADSAT_BIT.items())),
        terrain_occlusion=int(np.count_nonzero(values & (1 << TERRAIN_OCCLUSION_BIT))),
        reserved_nonzero=int(np.count_nonzero(values & reserved_mask)),
    )


@dataclass(frozen=True)
class RadsatResult:
    status: str
    detail: str
    counts: RadsatCounts
    smtlib: str
    solver_name: str | None
    solver_version: str | None
    provenance_verified: bool


def _provenance_gate_detail(gate_subject: str) -> str:
    return (
        f"arithmetic contradiction ({gate_subject}), but the provenance gate blocks a verified "
        "contradiction: no supplier checksum field (accepted keys: "
        f"{', '.join(SUPPLIER_CHECKSUM_KEYS)}) was supplied; a locally computed hash "
        "establishes future identity only"
    )


def check_radsat_reserved(
    counts: RadsatCounts,
    provenance: Mapping[str, Any] | None = None,
    *,
    timeout_ms: int = 10000,
) -> RadsatResult:
    """Decide the reserved-bit discipline claim over one QA_RADSAT band.

    SAT iff every reserved bit (7, 9, 10, 12-15 per LSDS-1619 v6 Table 6-4)
    is 0 on every pixel. An empty band is UNKNOWN. UNSAT requires supplier
    provenance; without it the result is UNKNOWN while ``smtlib`` still
    encodes the contradiction.
    """
    verified = has_supplier_checksum(provenance)
    if counts.total == 0:
        return RadsatResult(
            status=UNKNOWN,
            detail="QA_RADSAT band has no pixels; reserved-bit discipline is undefined",
            counts=counts,
            smtlib="",
            solver_name=None,
            solver_version=None,
            provenance_verified=verified,
        )
    solver = z3.Solver()
    reserved = z3.Int("reserved_nonzero_pixels")
    solver.add(reserved == counts.reserved_nonzero)
    solver.add(reserved == 0)
    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    version = z3.get_version_string()
    if status == UNSAT and not verified:
        return RadsatResult(
            status=UNKNOWN,
            detail=_provenance_gate_detail("reserved QA_RADSAT bits are set"),
            counts=counts,
            smtlib=smtlib,
            solver_name="z3",
            solver_version=version,
            provenance_verified=False,
        )
    return RadsatResult(
        status=status,
        detail=detail,
        counts=counts,
        smtlib=smtlib,
        solver_name="z3",
        solver_version=version,
        provenance_verified=verified,
    )


@dataclass(frozen=True)
class SaturationL1BandResult:
    band: int
    l1_saturated: int
    flagged: int
    unflagged_saturated: int


@dataclass(frozen=True)
class SaturationL1Result:
    status: str
    detail: str
    bands: tuple[SaturationL1BandResult, ...]
    smtlib: str
    solver_name: str | None
    solver_version: str | None
    provenance_verified: bool


def check_saturation_against_l1(
    qa_radsat: np.ndarray,
    l1_bands: Mapping[int, np.ndarray],
    provenance: Mapping[str, Any] | None = None,
    *,
    timeout_ms: int = 10000,
) -> SaturationL1Result:
    """Decide the matched-Level-1 saturation claim for the supplied bands.

    For each supplied band b (1-7 or 9), every Level-1 pixel at DN 65535
    must carry band b's QA_RADSAT saturation bit on the same grid/shape.
    This is a preconditioned cross-product check (matched scene lineage and
    identical grids are the caller's precondition, as in the pilot): a
    shape mismatch, an unsupported band, or no bands at all is UNKNOWN.
    Rollover-form saturation is not decidable from the guide's text and is
    not claimed. UNSAT is provenance-gated exactly like the other claims.
    """
    verified = has_supplier_checksum(provenance)
    qa_values = np.asarray(qa_radsat).astype(np.uint16)
    if not l1_bands:
        return SaturationL1Result(
            status=UNKNOWN,
            detail="no Level-1 bands supplied; matched saturation claim is undefined",
            bands=(),
            smtlib="",
            solver_name=None,
            solver_version=None,
            provenance_verified=verified,
        )
    unsupported = sorted(set(l1_bands) - set(BAND_TO_RADSAT_BIT))
    if unsupported:
        raise ValueError(f"unsupported Level-1 bands for QA_RADSAT saturation bits: {unsupported}")
    band_results: list[SaturationL1BandResult] = []
    for band in sorted(l1_bands):
        l1_values = np.asarray(l1_bands[band])
        if l1_values.shape != qa_values.shape:
            return SaturationL1Result(
                status=UNKNOWN,
                detail=f"Level-1 band {band} shape {l1_values.shape} does not match QA_RADSAT shape {qa_values.shape}",
                bands=tuple(band_results),
                smtlib="",
                solver_name=None,
                solver_version=None,
                provenance_verified=verified,
            )
        flag = (qa_values & (1 << BAND_TO_RADSAT_BIT[band])) != 0
        saturated = l1_values == L1_SATURATION_DN
        band_results.append(
            SaturationL1BandResult(
                band=band,
                l1_saturated=int(np.count_nonzero(saturated)),
                flagged=int(np.count_nonzero(flag)),
                unflagged_saturated=int(np.count_nonzero(saturated & ~flag)),
            )
        )
    solver = z3.Solver()
    for band_result in band_results:
        unflagged = z3.Int(f"unflagged_saturated_band_{band_result.band}")
        solver.add(unflagged == band_result.unflagged_saturated)
        solver.add(unflagged == 0)
    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    version = z3.get_version_string()
    if status == UNSAT and not verified:
        return SaturationL1Result(
            status=UNKNOWN,
            detail=_provenance_gate_detail("Level-1 saturated pixels lack QA_RADSAT flags"),
            bands=tuple(band_results),
            smtlib=smtlib,
            solver_name="z3",
            solver_version=version,
            provenance_verified=False,
        )
    return SaturationL1Result(
        status=status,
        detail=detail,
        bands=tuple(band_results),
        smtlib=smtlib,
        solver_name="z3",
        solver_version=version,
        provenance_verified=verified,
    )
