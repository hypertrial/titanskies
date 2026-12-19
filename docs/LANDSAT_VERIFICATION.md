# Landsat Verification: Guarantees, Model, and Limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions for the promoted Landsat product. It is the contract for interpreting every Landsat result.

**The promoted claim.** Under the versioned `landsat-qa-v2` interpretation in [`shared/landsat-contract-v2.json`](../shared/landsat-contract-v2.json), the sole verdict claim is the `QA_RADSAT` reserved-bit discipline (see "Radiometric Saturation QA" below). The former cloud-cover verdict claim (`landsat-qa-v1`) is **retired to a diagnostic** under v2: the MTL `CLOUD_COVER` percentage and the `QA_PIXEL` clear-bit fraction are related but different quantities, so their comparison is reported as an exact gap and never decides SAT/UNSAT. Agreement or disagreement of that gap is internal to the scene package: it is not a claim about cloud-cover accuracy against the ground, and neither consistency nor a gap establishes anything about the sensor, the retrieval, or real-world cloudiness.

**Exact arithmetic.** The clear percentage is the exact rational `clear / usable * 100`, the expected clear percentage is the exact `Fraction` `100 - CLOUD_COVER`, and the diagnostic gap is their exact difference. No floating-point rounding decides a verdict. For the promoted RADSAT claim, Z3 and the Lean checker independently decide the same concrete claim, and a missing Lean binary is an error, never a silent skip.

## The Model and the Claim

The `QA_PIXEL` bit definitions mirror the pilot diagnostics in `research/pilot/landsat.py`, pinned to the USGS Landsat Collection 2 `QA_PIXEL` guide as `landsat-qa-v2` version 2:

| Bit | Meaning | Role in this checker |
| --- | --- | --- |
| 0 | Fill | A pixel with bit 0 set is not usable; all other pixels are usable. |
| 1 | Dilated cloud | Counted, and part of the expected-clear condition below. |
| 3 | Cloud | Counted, and part of the expected-clear condition below. |
| 6 | Clear | A usable pixel with this bit set counts as clear. |

`count_qa` in [`ingest/landsat/checker.py`](../ingest/landsat/checker.py) reports, over usable pixels, the clear count, the dilated-cloud and cloud counts, and the clear-bit mismatch count (usable pixels whose clear bit disagrees with "cloud and dilated cloud both unset", the pilot's consistency condition). The mismatch count is a diagnostic: the cloud-cover comparison itself is decided by the clear-bit fraction, exactly as published, so a mismatch does not move the percentage.

The cloud-cover comparison is a diagnostic, not a claim. With `clear` clear pixels among `usable` usable pixels, `check_cloud_cover` reports the signed gap

```text
gap = clear / usable * 100 - (100 - reported),
```

where `reported` is the MTL `CLOUD_COVER` percentage — a cloud fraction, so the expected clear percentage is `100 - reported`. There is no tolerance interval and no verdict: the v1 contract allowance (`1/2` percentage point) is removed under v2, because the metadata percentage and the QA clear-bit fraction are different quantities (see "Real-Data Audit" below) and no allowance between them is stated by USGS. Two cases have no gap to report (`gap` is undefined, still DIAGNOSTIC, never coerced): `usable == 0`, and no reported percentage supplied. Supplier provenance is recorded on the diagnostic result for byte identity only and gates nothing.

No Z3 encoding is exported for the cloud diagnostic (`smtlib` is empty): there is no claim to replay. The Lean checker likewise decides no cloud claim under v2; its only verdict line is the RADSAT line below, and a retired v1 `LANDSAT1` line prints `error`.

The Lean checker in [`lean/LandsatMain.lean`](../lean/LandsatMain.lean) decides the sole remaining verdict claim in integers. Its stdin line is `RADSAT1 <total> <reservedNonzero>`, built by [`ingest/landsat/lean.py`](../ingest/landsat/lean.py). It prints SAT exactly when `reservedNonzero == 0`, UNSAT otherwise, and UNKNOWN when `total` is 0. Malformed lines print `error`.

## The Provenance Gate and Other Limits

A verified contradiction on the promoted claim requires supplier lineage. The provenance mapping passed to `check_radsat_reserved` (and `check_saturation_against_l1`) must carry a non-empty string under one of the accepted supplier checksum keys (`SUPPLIER_CHECKSUM_KEYS` in [`ingest/landsat/checker.py`](../ingest/landsat/checker.py), including the WS5 forms below): `supplier_checksum`, `supplier_checksum_sha256`, `supplier_sha256`, `supplier_digest`, `supplierSha256`, `landsatlook_checksum`, `stac_checksum`, `supplier_content_md5`, `supplier_s3_etag_md5`, `supplier_checksum_sha512`, or `supplier_checksum_sha3_256`. Without one, an arithmetic contradiction is forced to UNKNOWN with the gate named in the result detail (the exported SMT-LIB still encodes the contradiction). A locally computed hash establishes future identity only: it is not supplier provenance, and a bare `sha256` or `checksum` key is deliberately not accepted because the caller must name supplier lineage explicitly. This is the pilot rule, kept. The diagnostic cloud comparison is never gated.

**Supplier-provenance experiment record (WS5, 19 Dec 2026) — gate now satisfiable.** Every published checksum form was tested against md5/sha1/sha256/sha512 of the exact served bytes for real scenes (cached Planetary Computer downloads for `LC08_L2SP_037041_20250331_02_T1`, `LC09_L2SP_029043_20250331_02_T1`, `LC09_L2SP_029037_20250331_02_T1`, plus three further scenes for the Content-MD5 form): Planetary Computer STAC asset metadata publishes **no** checksum field on any tested asset (0 forms); the Azure blob **ETag** (`"0x8DD7917D0F3F753"` on the first scene's QA_PIXEL) is an opaque version id, not a digest (0/12 assets); the Azure **`Content-MD5` response header** (base64) decodes to the MD5 of the served bytes on **12/12 assets** (6 scenes × QA_PIXEL + MTL) — e.g. QA_PIXEL of `LC08_L2SP_037041_20250331_02_T1`: header `3nj/CjbLwL21grIo+nke1w==` → `de78ff0a36cbc0bdb582b228fa791ed7`, equal to the locally computed MD5; the USGS LandsatLook STAC (`landsat-c2l2-sr`) **`file:checksum`** is a 132-hex SHA-512 multihash (`1340` prefix + digest) whose suffix equals the local SHA-512 on **4/4 checked assets** (3 QA_PIXEL + 1 MTL.txt) — e.g. `134046a5c524…6914` for the same QA_PIXEL, whose local SHA-512 is `46a5c5242deb090e7e745ddc9b570db9e71df7901ae1b44ff7eca9d8e886500782ad50f821b076622e6234f1b98217ae4a91aaad0581c16a139b3294bd6e6914`. A CDSE Landsat search was attempted and returned HTTP 400, so no CDSE form is claimed. Accordingly the gate additionally accepts `supplier_content_md5` (32-hex decoded Content-MD5; wired in `scripts/audit_landsat.py` and `scripts/audit_landsat_radsat.py`, passed only when the decoded header equals the MD5 of the downloaded bytes), `supplier_s3_etag_md5`, `supplier_checksum_sha3_256`, and `supplier_checksum_sha512` (128-hex; the USGS multihash suffix form, accepted by the gate but not wired into the audit, which downloads from Planetary Computer). Hex-length validation is per key (`SUPPLIER_CHECKSUM_LENGTHS` in `ingest/landsat/checker.py`): algorithm-named keys accept only their algorithm's length (MD5 keys 32, SHA3-256/SHA-256 keys 64, SHA-512 key 128; generic lineage keys 32/40/64/128), bare `sha256`/`checksum` keys remain rejected, and a local hash alone still never counts.

Beyond the gate, the limits of this checker are:

- **No ground truth.** Consistency says the metadata and the band can describe the same pixels. It says nothing about whether the cloud cover is accurate against the ground.
- **Preconditions are not re-decided here.** The pilot's matched-scene lineage and grid-identity checks (same scene, same product lineage, identical CRS/transform/shape between L1 and L2 bands) remain preconditions for interpreting a verdict; `count_qa` counts the array it is given and the reader returns one band. No resampling is performed or assumed.
- **Saturation is a separate claim on a separate band.** Saturation flags live in the `QA_RADSAT` band, not in `QA_PIXEL`; see the QA_RADSAT section below. `count_qa` mirrors the pilot `QA_PIXEL` bits only.
- **UNKNOWN is a first-class outcome (verdict claims).** Solver timeout, solver error, and solver unknown are reported as themselves and never coerced to SAT or UNSAT, and a gated RADSAT contradiction is UNKNOWN rather than UNSAT. The cloud diagnostic carries no UNKNOWN: it is always DIAGNOSTIC, with an undefined gap when it cannot be computed.
- **Interpretation is pinned.** If the USGS guide's bit definitions change, bump `landsat-qa-v2`; old evidence remains interpretable under its recorded interpretation and contract content hash. The v1 cloud-cover verdict claim is retired, not redefined: v1 evidence records remain interpretable under `landsat-qa-v1` as historical v1 diagnostics.

## Radiometric Saturation QA (QA_RADSAT)

USGS LSDS-1619 v6 §6.1.2 and Table 6-4 pin the `QA_RADSAT` bits: bits 0–6 saturation in bands 1–7, bit 8 saturation in band 9, bit 11 terrain occlusion, and bits 7, 9, 10, 12–15 unused. Saturation is a sensor-capture (Level-1) phenomenon — DN 65535 or rollover to the low end of the valid range — and it does **not** survive into surface-reflectance DNs as a fixed value: in the December 2026 pre-flight scene `LC08_L2SP_043034_20250731_02_T1`, 54 pixels carry saturation flags while **zero** SR pixels sit at DN 65535 (band maxima 48k–61k). Counting SR DN == 65535 pixels therefore does not decide saturation, and that claim form was rejected in pre-flight rather than shipped.

The promoted Level-2-internal claim is the guide-pinned reserved-bit discipline: `check_radsat_reserved` in [`ingest/landsat/checker.py`](../ingest/landsat/checker.py) decides SAT exactly when every reserved bit is 0 on every pixel (empty band UNKNOWN; UNSAT provenance-gated, supplier checksum required). The Lean checker decides the same claim via `RADSAT1 <total> <reservedNonzero>` lines. `count_radsat` also reports the per-band saturation counts and terrain-occlusion count as record fields, not verdicts.

A second, matched-Level-1 claim is implemented (`check_saturation_against_l1`): every Level-1 DN == 65535 pixel must carry its band's saturation bit on the same grid. It is one-directional because rollover-form saturation has no numeric low-end bound in the guide. It is synthetic-tested but **not yet promoted on real data**: no anonymous mirror carries Landsat 8/9 Collection 2 Level-1 bands (Planetary Computer's `landsat-c2-l1` ends in 2013), so a real audit needs LP DAAC/USGS access first.

[`scripts/audit_landsat_radsat.py`](../scripts/audit_landsat_radsat.py) audited 480 stratified real scenes (same frame as the cloud-cover audit; QA_RADSAT band only): **480 SAT, 0 UNKNOWN, 0 failures**, and zero reserved-bit violations even before the provenance gate. The sample carries 531,392 saturation-flagged pixels across 294 scenes (terrain occlusion: 0 pixels; band 9 saturation: 0), so the bands exercised real saturation content while the reserved-bit claim held everywhere. This is a zero-yield assurance result: it establishes that the delivered bit packing honours the guide's reserved bits on real scenes, and finds no contradictions to adjudicate. Sealed records use kind `landsat-radsat-evidence` via `build_radsat_evidence`.

## Real-Data Audit (December 2026)

[`scripts/audit_landsat.py`](../scripts/audit_landsat.py) pulled a stratified sample of 480 real Collection 2 Level-2 scenes (four cloud-cover bands × eight calendar quarters, 2025–2026, CONUS bounding box) from the Microsoft Planetary Computer mirror with TIFF-validated downloads, and decided each scene with the v1 checker at the time. No scene failed to download or process. The v1 outcome, recorded here as the retirement evidence, was:

- **131 SAT, 349 UNKNOWN — and every UNKNOWN was a provenance-gated arithmetic disagreement** under the v1 claim (the exported SMT-LIB re-solved to UNSAT; the gate blocked a verified contradiction, by design).
- By cloud-cover band, SAT counts were 53/120 (0–10%), 0/120 (10–40%), 0/120 (40–70%), and 78/120 (70–100%).
- The median absolute gap between the QA clear percentage and `100 - CLOUD_COVER` was **3.08 percentage points** (349 of 480 scenes beyond the v1 0.5-point allowance; 25 beyond 10 points). Comparing the QA cloud-bit fraction against `CLOUD_COVER` directly gave the identical median, so the gap was not a formulation artefact.

Interpretation, stated plainly: the 349 gated disagreements measured a **quantity mismatch, not 349 contradictions**. The MTL `CLOUD_COVER` percentage is the CFMask (v3.3.1) scene percentage over the entire WRS scene (USGS LSDS-1619 v6 §6.1.1; the Cloud Cover Assessment details are deferred there to LSDS-1747 §4.4.18, and the USGS land-cloud-cover page defines `CLOUD_COVER` as the full-scene CFMask percentage with `CLOUD_COVER_LAND` as the land-only companion), while the QA_PIXEL clear-bit fraction is over usable (non-fill) Level-2 pixels, with the clear bit (Table 6-2, bit 6) set exactly when cloud and dilated cloud are unset and with water, dilated-cloud, cirrus, cloud-shadow, and snow handled per Tables 6-2/6-3 — including dilated cloud whose clear bit stays set and water pixels whose clear bit stays unset. No quantity computable from the same scene package is definitionally the MTL value (the cloud-bit fraction gave the identical median gap in the audit), and LSDS-1619 states no rounding or allowance procedure between the two quantities, so neither repair criterion for a re-scoped verdict claim is met: (a) no same-package quantity is definitionally `CLOUD_COVER`, and (b) any allowance would have to be fitted to these 480 gaps rather than derived from a USGS-stated procedure. The cloud-cover comparison is therefore **retired to a diagnostic under `landsat-qa-v2`**: `check_cloud_cover` reports the exact counts and gap and never returns SAT/UNSAT, and `scripts/audit_landsat.py` now reports the diagnostic gap distribution (per-band medians recorded in its summary) with no contradiction or UNKNOWN-gating language for cloud. The December 2026 WS5 experiment (above) showed the Planetary Computer Azure `Content-MD5` header satisfies the supplier-provenance gate; that gate now decides the promoted QA_RADSAT reserved-bit claim, which remains a verdict claim unchanged under v2. All 480 scenes' arithmetic gaps and locally computed SHA-256 hashes from the v1 audit remain recorded in that audit's summary as the retirement evidence.

## Evidence Records and Replay

The promoted RADSAT check can be sealed as a `landsat-radsat-evidence` record by `build_radsat_evidence` in [`ingest/landsat/evidence.py`](../ingest/landsat/evidence.py). The record carries the source description as supplied, a `validator` sub-record (contract version, contract content SHA-256 over the canonical contract JSON, interpretation id and version, rule-set version, validator git revision), the result with its counts, the exported SMT-LIB under `constraint.smtlib`, the solver name/version/result, and the provenance fields with whether a supplier checksum verified. The record is sealed with the shared `seal_record` digest over its canonical JSON; `verify_seal` recomputes that digest. As with fire evidence, the digest detects changes but cannot authenticate the source. The v1 cloud-cover evidence kind (`landsat-evidence`) is retired under v2: the diagnostic cloud comparison seals no verdict record, and v1 records remain interpretable only under their recorded `landsat-qa-v1` interpretation.

To replay a RADSAT finding, verify the seal, then re-solve the recorded SMT-LIB: SAT and UNSAT must reproduce exactly, while a recorded UNKNOWN (including a provenance-gated RADSAT contradiction, whose SMT-LIB alone re-solves to UNSAT) makes no logical claim on its own and must be read together with the recorded provenance fields. A record with no SMT-LIB (empty QA_RADSAT band) replays as digest-only.

## Running the Checks

The test suite is fully synthetic and offline. From the repository root:

```sh
uv run python -m pytest tests/python/landsat -q
```

The Lean differential tests need the `titanskies_landsat` executable built (the parent build step); until it exists they fail on the missing binary rather than skipping. The Lean logic itself can be exercised without building, by interpreting the single file:

```sh
printf '%s\n' 'RADSAT1 4 0' 'RADSAT1 4 2' 'RADSAT1 0 0' 'LANDSAT1 4 3 75 1 1' | lake env lean --run lean/LandsatMain.lean
```

The expected output is `SAT`, `UNSAT`, `UNKNOWN`, `error`: no reserved bits set is SAT, reserved bits set is UNSAT, an empty band is UNKNOWN, and the retired v1 `LANDSAT1` cloud-cover line is an error under v2.
