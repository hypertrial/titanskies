"""Real-data audit for the GOES-19 GLM-L2-LCFA hierarchy claim.

Frozen sample frame (fixed before outcomes were inspected): the 15th day
of each month of 2026 plus day 353, hours 00/06/12/18 UTC, seven evenly
spaced files per hour from the anonymous ``noaa-goes19`` S3 bucket
(350 files landed in the December 2026 run; future hours on day 353 had
not been published yet), downloaded
over HTTPS and validated by HDF5 magic. Each file is decided by
:func:`ingest.glm.checker.check_glm_hierarchy` with the distributor
published S3 ETag (an MD5 digest) supplied as ``supplier_checksum``
provenance, and independently by the Lean checker; disagreements are
counted as failures of the audit itself.

Packed energies are recorded only as a diagnostic: the median relative
difference between stored group energy and the plain physical sum of its
event energies (quantization disagreement is expected; energies never
enter a verdict).
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
USER_AGENT = "titanskies-glm-audit/1.0"
# Day-of-year for the 15th of each month in 2026 (not a leap year), plus 353 (audit day).
DAYS = [15, 46, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349, 353]
HOURS = ["00", "06", "12", "18"]
FILES_PER_HOUR = 7


def _list_objects(prefix: str) -> list[tuple[str, str]]:
    """Return (key, etag-without-quotes) pairs for one S3 prefix."""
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


def _energy_diagnostic(path: Path) -> dict[str, Any]:
    import netCDF4
    import numpy as np

    with netCDF4.Dataset(str(path)) as ds:

        def physical(name: str) -> np.ndarray:
            variable = ds.variables[name]
            variable.set_auto_maskandscale(False)
            raw = np.asarray(variable[...]).astype(np.float64)
            return raw * float(getattr(variable, "scale_factor", 1.0)) + float(getattr(variable, "add_offset", 0.0))

        group_ids = np.asarray(ds.variables["group_id"][...]).astype(np.int64)
        parents = np.asarray(ds.variables["event_parent_group_id"][...]).astype(np.int64)
        event_energy = physical("event_energy")
        group_energy = physical("group_energy")
    if group_ids.size == 0:
        return {"medianGroupEnergyRelDiff": None, "groupsWithin1e6Rel": None}
    sorted_ids = np.unique(group_ids)
    parent_index = np.searchsorted(sorted_ids, parents)
    valid = (parent_index < sorted_ids.size) & (sorted_ids[np.minimum(parent_index, sorted_ids.size - 1)] == parents)
    sums_sorted = np.zeros(sorted_ids.size)
    np.add.at(sums_sorted, parent_index[valid], event_energy[valid])
    # group_energy is in group_id file order; gather sorted sums back to file order.
    file_positions = np.searchsorted(sorted_ids, group_ids)
    sums_in_file_order = sums_sorted[file_positions]
    rel = np.abs(sums_in_file_order - group_energy) / np.maximum(np.abs(group_energy), 1e-30)
    return {
        "medianGroupEnergyRelDiff": float(np.median(rel)),
        "groupsWithin1e6Rel": float(np.count_nonzero(rel <= 1e-6) / rel.size),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / ".cache" / "glm-audit")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--files-per-hour", type=int, default=FILES_PER_HOUR)
    args = parser.parse_args()

    from ingest.glm.checker import check_glm_hierarchy, count_glm
    from ingest.glm.contract import load_contract
    from ingest.glm.lean import check_glm_hierarchy_lean
    from ingest.glm.reader import read_lcfa

    files_dir = args.cache_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    contract = load_contract()

    sampled: list[tuple[str, str]] = []
    for day in DAYS:
        for hour in HOURS:
            prefix = f"GLM-L2-LCFA/2026/{day:03d}/{hour}/"
            try:
                objects = _list_objects(prefix)
            except Exception as error:  # listing failures are recorded, never hidden
                print(f"prefix {prefix}: listing failed ({type(error).__name__})", flush=True)
                continue
            if not objects:
                print(f"prefix {prefix}: no objects (future hour?)", flush=True)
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
            counts = count_glm(read_lcfa(dest))
            result = check_glm_hierarchy(counts, provenance)
            lean_status = check_glm_hierarchy_lean(counts)
            if lean_status != result.status:
                lean_disagreements += 1
            diagnostic = _energy_diagnostic(dest)
            row.update(
                {
                    "conclusive": "ok",
                    "status": result.status,
                    "leanStatus": lean_status,
                    "detail": result.detail[:200],
                    "events": counts.events,
                    "groups": counts.groups,
                    "flashes": counts.flashes,
                    "violations": counts.violations,
                    "provenanceVerified": result.provenance_verified,
                    "localSha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
                    "energyDiagnostic": diagnostic,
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
    for row in rows:
        key = row.get("status", "unavailable")
        by_status[key] = by_status.get(key, 0) + 1
    medians = [
        r["energyDiagnostic"]["medianGroupEnergyRelDiff"]
        for r in rows
        if r.get("energyDiagnostic", {}).get("medianGroupEnergyRelDiff") is not None
    ]
    summary = {
        "kind": "glm-real-audit",
        "schemaVersion": 1,
        "sampledFiles": len(sampled),
        "byStatus": by_status,
        "failures": failures,
        "leanDisagreements": lean_disagreements,
        "unsatKeys": [r["key"] for r in rows if r.get("status") == "UNSAT"],
        "contractVersion": contract.version,
        "medianGroupEnergyRelDiffDiagnostic": float(sorted(medians)[len(medians) // 2]) if medians else None,
        "rows": rows,
    }
    out_path = args.out or (args.cache_dir / "summary.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path}: {by_status} failures={failures} lean_disagreements={lean_disagreements}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
