"""Real-data audit for the GOES-19 ABI RRQPE contract-v2 claim.

Frames (both fixed before outcomes are inspected):

- ``withheld`` (default, PRE-REGISTERED for the v2 promotion gate): the
  10th day of each month from 2025-02 through 2026-09, hours
  03/09/15/21 UTC, up to four evenly spaced files per hour from the
  anonymous ``noaa-goes19`` S3 bucket. Disjoint from the discovery
  frame (15th day, 00/06/12/18 UTC).
- ``discovery``: the v1 frame — the 15th day of each month from
  2025-01 through 2026-10 (the public GOES-19 RRQPEF stream ends at
  2026 day 306), hours 00/06/12/18 UTC, four files per hour.

Each file is decided by :func:`ingest.rrqpe.checker.check_rrqpe` with
the distributor published S3 ETag as supplier provenance; the v2
verdict sub-claims (successful/rain counts + maximum) are also decided
by the Lean checker and disagreements are counted. Stored
minimum/mean/standard-deviation are recorded as diagnostics only (the
December 2026 audit showed a provider definition change for mean/std
pre-mid-2025 and a non-DN-decidable minimum), as are the stored outlier
count and total rain volume.

Gate (``--frame withheld``): counts+maximum SAT on every sampled file
and 0 Lean disagreements. The script exits non-zero when the gate is
not met (including any unavailable file). Cached files under
``../titanskies-data/goes19`` with the same filename are reused when
present in the cache dir's sibling data tree.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import shutil
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BUCKET = "https://noaa-goes19.s3.amazonaws.com"
USER_AGENT = "titanskies-rrqpe-audit/2.0"
FILES_PER_HOUR = 4

# Discovery frame (v1): the 15th of each month 2025-01..2026-10,
# as (year, day-of-year of the 15th).
DISCOVERY_SAMPLE_DAYS: list[tuple[int, int]] = [
    (2025, 15),
    (2025, 46),
    (2025, 74),
    (2025, 105),
    (2025, 135),
    (2025, 166),
    (2025, 196),
    (2025, 227),
    (2025, 258),
    (2025, 288),
    (2025, 319),
    (2025, 349),
    (2026, 15),
    (2026, 46),
    (2026, 74),
    (2026, 105),
    (2026, 135),
    (2026, 166),
    (2026, 196),
    (2026, 227),
    (2026, 258),
    (2026, 288),
]
DISCOVERY_HOURS = ["00", "06", "12", "18"]


def _day_of_month(year: int, month: int, day: int) -> int:
    return datetime.date(year, month, day).timetuple().tm_yday


def _month_range(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    months: list[tuple[int, int]] = []
    year, month = start
    while (year, month) <= end:
        months.append((year, month))
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return months


# Withheld frame (pre-registered for v2): 10th of each month
# 2025-02..2026-09, hours 03/09/15/21 UTC. Disjoint from discovery.
WITHHELD_SAMPLE_DAYS: list[tuple[int, int]] = [(year, _day_of_month(year, month, 10)) for year, month in _month_range((2025, 2), (2026, 9))]
WITHHELD_HOURS = ["03", "09", "15", "21"]

FRAMES: dict[str, tuple[list[tuple[int, int]], list[str]]] = {
    "withheld": (WITHHELD_SAMPLE_DAYS, WITHHELD_HOURS),
    "discovery": (DISCOVERY_SAMPLE_DAYS, DISCOVERY_HOURS),
}

# Sibling cache tree populated by other GOES-19 work; reused read-only.
SIBLING_CACHE_ROOT = ROOT.parent / "titanskies-data" / "goes19"


def _list_objects(prefix: str) -> list[tuple[str, str]]:
    query = urllib.parse.urlencode({"list-type": "2", "prefix": prefix, "max-keys": "1000"})
    request = urllib.request.Request(f"{BUCKET}/?{query}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        root = ET.fromstring(response.read())
    namespace = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
    objects: list[tuple[str, str]] = []
    for contents in root.findall(".//s:Contents", namespace):
        key = contents.findtext("s:Key", namespaces=namespace)
        etag = (contents.findtext("s:ETag", namespaces=namespace) or "").strip('"')
        if key:
            objects.append((key, etag))
    return objects


def _download(key: str, dest: Path) -> None:
    request = urllib.request.Request(f"{BUCKET}/{urllib.parse.quote(key)}", headers={"User-Agent": USER_AGENT})
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(request, timeout=300) as response, tmp.open("wb") as out:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    tmp.replace(dest)


def _seed_from_sibling_cache(dest: Path) -> bool:
    """Copy a same-named RRQPEF file from ../titanskies-data/goes19 if present."""
    if not SIBLING_CACHE_ROOT.is_dir():
        return False
    for candidate in SIBLING_CACHE_ROOT.rglob(dest.name):
        if candidate.is_file() and "RRQPEF" in candidate.name:
            shutil.copyfile(candidate, dest)
            return True
    return False


def _expected_lean_status(subclaims: tuple[tuple[str, str], ...]) -> str:
    """Lean verdict precedence over verdict sub-claims (UNSAT > UNKNOWN > SAT)."""
    statuses = [status for _, status in subclaims]
    if "UNSAT" in statuses:
        return "UNSAT"
    if "UNKNOWN" in statuses:
        return "UNKNOWN"
    return "SAT"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frame", choices=sorted(FRAMES), default="withheld", help="sample frame (default: pre-registered withheld)")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "rrqpe-audit")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--files-per-hour", type=int, default=FILES_PER_HOUR)
    args = parser.parse_args()

    from ingest.landsat.checker import format_fraction
    from ingest.rrqpe.checker import check_rrqpe, count_rrqpe
    from ingest.rrqpe.contract import load_contract
    from ingest.rrqpe.lean import check_rrqpe_lean
    from ingest.rrqpe.reader import read_rrqpe

    sample_days, hours = FRAMES[args.frame]
    files_dir = args.cache_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    contract = load_contract()

    sampled: list[tuple[str, str]] = []
    listing_failures = 0
    for year, day in sample_days:
        for hour in hours:
            prefix = f"ABI-L2-RRQPEF/{year}/{day:03d}/{hour}/"
            try:
                objects = _list_objects(prefix)
            except Exception as error:
                listing_failures += 1
                print(f"prefix {prefix}: listing failed ({type(error).__name__})", flush=True)
                continue
            if not objects:
                print(f"prefix {prefix}: no objects", flush=True)
                continue
            step = max(1, len(objects) // args.files_per_hour)
            picked = objects[::step][: args.files_per_hour]
            sampled.extend(picked)
            print(f"{prefix}: {len(objects)} objects, picked {len(picked)}", flush=True)
    print(f"sampled {len(sampled)} files (frame={args.frame})", flush=True)

    rows: list[dict[str, Any]] = []
    failures: dict[str, int] = {}
    lean_disagreements = 0
    for index, (key, etag) in enumerate(sampled, start=1):
        dest = files_dir / Path(key).name
        row: dict[str, Any] = {"key": key, "etag": etag}
        try:
            if not dest.exists():
                _seed_from_sibling_cache(dest)
            if not dest.exists():
                _download(key, dest)
            if dest.read_bytes()[:8] != b"\x89HDF\r\n\x1a\n":
                dest.unlink(missing_ok=True)
                raise ValueError("download is not HDF5/NetCDF (possible interstitial)")
            provenance = {"supplier_checksum": etag} if len(etag) == 32 else None
            data = read_rrqpe(dest)
            counts = count_rrqpe(
                data,
                good_dqf=contract.good_dqf,
                fill_dn=contract.fill_dn,
                rain_threshold_mm_h=contract.rain_threshold_mm_h,
                moments_ceiling_mm_h=contract.maximum_ceiling_mm_h,
            )
            result = check_rrqpe(
                data,
                good_dqf=contract.good_dqf,
                fill_dn=contract.fill_dn,
                rain_threshold_mm_h=contract.rain_threshold_mm_h,
                moments_ceiling_mm_h=contract.maximum_ceiling_mm_h,
                provenance=provenance,
            )
            lean_status = check_rrqpe_lean(data, counts)
            if lean_status != _expected_lean_status(result.subclaims):
                lean_disagreements += 1
            row.update(
                {
                    "conclusive": "ok",
                    "status": result.status,
                    "subclaims": {name: sub for name, sub in result.subclaims},
                    "diagnosticSubclaims": {name: sub for name, sub in result.diagnostic_subclaims},
                    "leanStatus": lean_status,
                    "leanMomentsStatus": lean_status,  # compat alias (v1 key name)
                    "detail": result.detail[:300],
                    "successfulPixels": counts.successful,
                    "storedSuccessfulPixels": data.stored_successful_pixels,
                    "rainPixels": counts.rain_pixels,
                    "storedRainPixels": data.stored_rain_pixels,
                    "momentsPixels": counts.moments_n,
                    "computedMaximumMmH": format_fraction(result.computed_max) if result.computed_max is not None else None,
                    "storedMaximumMmH": format_fraction(data.stored_max) if data.stored_max is not None else None,
                    "computedMeanMmH": format_fraction(result.computed_mean) if result.computed_mean is not None else None,
                    "storedMeanMmH": format_fraction(data.stored_mean) if data.stored_mean is not None else None,
                    "provenanceVerified": result.provenance_verified,
                    "localSha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
                    "diagnosticsNotClaimed": {
                        "storedOutlierPixelCount": data.stored_outlier_pixels,
                        "storedTotalRainVolume": None if math.isnan(data.stored_volume) else data.stored_volume,
                    },
                }
            )
        except Exception as error:  # every failure is counted, never hidden
            kind = type(error).__name__
            failures[kind] = failures.get(kind, 0) + 1
            row.update({"conclusive": "unavailable", "error": f"{kind}: {error}"[:200]})
        rows.append(row)
        if index % 50 == 0:
            print(f"processed {index}/{len(sampled)}", flush=True)

    by_status: dict[str, int] = {}
    by_subclaim: dict[str, dict[str, int]] = {}
    by_diagnostic: dict[str, dict[str, int]] = {}
    for row in rows:
        key = row.get("status", "unavailable")
        by_status[key] = by_status.get(key, 0) + 1
        for name, sub in row.get("subclaims", {}).items():
            by_subclaim.setdefault(name, {})[sub] = by_subclaim.setdefault(name, {}).get(sub, 0) + 1
        for name, sub in row.get("diagnosticSubclaims", {}).items():
            by_diagnostic.setdefault(name, {})[sub] = by_diagnostic.setdefault(name, {}).get(sub, 0) + 1
    # Gate: counts+maximum SAT on every sampled file, 0 Lean disagreements,
    # no unavailable files, and a non-empty sample.
    conclusive = [r for r in rows if r.get("conclusive") == "ok"]
    gate_passed = (
        bool(sampled)
        and len(conclusive) == len(sampled)
        and all(r.get("status") == "SAT" for r in conclusive)
        and lean_disagreements == 0
        and listing_failures == 0
    )
    summary = {
        "kind": "rrqpe-real-audit",
        "schemaVersion": 2,
        "frame": args.frame,
        "sampleDays": [[year, day] for year, day in sample_days],
        "hours": hours,
        "filesPerHour": args.files_per_hour,
        "sampledFiles": len(sampled),
        "byStatus": by_status,
        "bySubclaim": by_subclaim,
        "byDiagnosticSubclaim": by_diagnostic,
        "failures": failures,
        "listingFailures": listing_failures,
        "leanDisagreements": lean_disagreements,
        "unsatKeys": [r["key"] for r in rows if r.get("status") == "UNSAT"],
        "contractVersion": contract.version,
        "contractContentSha256": contract.content_sha256,
        "gate": {
            "rule": "counts+maximum SAT every file and 0 Lean disagreements",
            "passed": gate_passed,
        },
        "rows": rows,
    }
    out_path = args.out or (args.cache_dir / ("summary-withheld.json" if args.frame == "withheld" else "summary.json"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {out_path}: frame={args.frame} {by_status} failures={failures} "
        f"listing_failures={listing_failures} lean_disagreements={lean_disagreements} gate_passed={gate_passed}",
        flush=True,
    )
    return 0 if gate_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
