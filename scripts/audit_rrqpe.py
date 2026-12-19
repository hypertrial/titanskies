"""Real-data audit for the GOES-19 ABI RRQPE claim.

Frozen sample frame (fixed before outcomes were inspected): the 15th day
of each month from 2025-01 through 2026-10 (the public GOES-19 RRQPEF
stream ends at 2026 day 306), hours 00/06/12/18 UTC, four evenly spaced
files per hour from the anonymous ``noaa-goes19`` S3 bucket. Each file is
decided by :func:`ingest.rrqpe.checker.check_rrqpe` with the distributor
published S3 ETag as supplier provenance; the moments sub-claims are also
decided by the Lean checker and disagreements are counted. The stored
outlier count and total rain volume are recorded as diagnostics only
(the volume is NaN in pre-flight files; the outlier definition is
unpinned).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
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
USER_AGENT = "titanskies-rrqpe-audit/1.0"
# (year, day-of-year of the 15th) for 2025-01..2026-10.
SAMPLE_DAYS: list[tuple[int, int]] = [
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
HOURS = ["00", "06", "12", "18"]
FILES_PER_HOUR = 4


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


def _expected_moments_status(subclaims: tuple[tuple[str, str], ...]) -> str:
    moments = [status for name, status in subclaims if name in {"minimum", "maximum", "mean", "standard_deviation"}]
    if "UNSAT" in moments:
        return "UNSAT"
    if "UNKNOWN" in moments:
        return "UNKNOWN"
    return "SAT"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "rrqpe-audit")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--files-per-hour", type=int, default=FILES_PER_HOUR)
    args = parser.parse_args()

    from ingest.landsat.checker import format_fraction
    from ingest.rrqpe.checker import check_rrqpe, count_rrqpe
    from ingest.rrqpe.contract import load_contract
    from ingest.rrqpe.lean import check_rrqpe_moments_lean
    from ingest.rrqpe.reader import read_rrqpe

    files_dir = args.cache_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    contract = load_contract()

    sampled: list[tuple[str, str]] = []
    for year, day in SAMPLE_DAYS:
        for hour in HOURS:
            prefix = f"ABI-L2-RRQPEF/{year}/{day:03d}/{hour}/"
            try:
                objects = _list_objects(prefix)
            except Exception as error:
                print(f"prefix {prefix}: listing failed ({type(error).__name__})", flush=True)
                continue
            if not objects:
                print(f"prefix {prefix}: no objects", flush=True)
                continue
            step = max(1, len(objects) // args.files_per_hour)
            picked = objects[::step][: args.files_per_hour]
            sampled.extend(picked)
            print(f"{prefix}: {len(objects)} objects, picked {len(picked)}", flush=True)
    print(f"sampled {len(sampled)} files", flush=True)

    rows: list[dict[str, Any]] = []
    failures: dict[str, int] = {}
    lean_disagreements = 0
    for index, (key, etag) in enumerate(sampled, start=1):
        dest = files_dir / Path(key).name
        row: dict[str, Any] = {"key": key, "etag": etag}
        try:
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
                moments_ceiling_mm_h=contract.moments_ceiling_mm_h,
            )
            result = check_rrqpe(
                data,
                good_dqf=contract.good_dqf,
                fill_dn=contract.fill_dn,
                rain_threshold_mm_h=contract.rain_threshold_mm_h,
                moments_ceiling_mm_h=contract.moments_ceiling_mm_h,
                provenance=provenance,
            )
            lean_status = check_rrqpe_moments_lean(data, counts)
            if lean_status != _expected_moments_status(result.subclaims):
                lean_disagreements += 1
            row.update(
                {
                    "conclusive": "ok",
                    "status": result.status,
                    "subclaims": {name: sub for name, sub in result.subclaims},
                    "leanMomentsStatus": lean_status,
                    "detail": result.detail[:300],
                    "successfulPixels": counts.successful,
                    "storedSuccessfulPixels": data.stored_successful_pixels,
                    "rainPixels": counts.rain_pixels,
                    "storedRainPixels": data.stored_rain_pixels,
                    "momentsPixels": counts.moments_n,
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
    for row in rows:
        key = row.get("status", "unavailable")
        by_status[key] = by_status.get(key, 0) + 1
        for name, sub in row.get("subclaims", {}).items():
            by_subclaim.setdefault(name, {})[sub] = by_subclaim.setdefault(name, {}).get(sub, 0) + 1
    summary = {
        "kind": "rrqpe-real-audit",
        "schemaVersion": 1,
        "sampledFiles": len(sampled),
        "byStatus": by_status,
        "bySubclaim": by_subclaim,
        "failures": failures,
        "leanDisagreements": lean_disagreements,
        "unsatKeys": [r["key"] for r in rows if r.get("status") == "UNSAT"],
        "contractVersion": contract.version,
        "rows": rows,
    }
    out_path = args.out or (args.cache_dir / "summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path}: {by_status} failures={failures} lean_disagreements={lean_disagreements}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
