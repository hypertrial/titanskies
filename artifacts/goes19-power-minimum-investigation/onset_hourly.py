"""Hourly onset pinpoint on 2025-05-21 for G18/G19 (tooling only)."""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUNDLE = Path(__file__).resolve().parent
sys.path.insert(0, str(BUNDLE))
sys.path.insert(0, str(ROOT))

from forensics import scalar_prepass_file  # noqa: E402
from onset_hunt import BUCKETS, list_hour, sha256_file  # noqa: E402


def probe(sat: str, dt: datetime) -> dict | None:
    bucket = BUCKETS[sat]
    doy = dt.timetuple().tm_yday
    prefix = f"ABI-L2-FDCC/{dt.year}/{doy:03d}/{dt.hour:02d}/"
    try:
        keys = list_hour(bucket, prefix)
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}
    if not keys:
        return {"error": "no objects"}
    outdir = BUNDLE / "evidence" / "onset-hourly" / sat
    outdir.mkdir(parents=True, exist_ok=True)
    for key in keys[:: max(1, len(keys) // 4)][:4]:
        dest = outdir / Path(key).name
        try:
            urllib.request.urlretrieve(f"https://{bucket}.s3.amazonaws.com/{key}", dest)  # noqa: S310
            scalars = scalar_prepass_file(dest)
        except Exception:  # noqa: BLE001
            continue
        pc = scalars.get("power", {}).get("count")
        if (pc or 0) > 0:
            return {
                "satellite": sat,
                "hourStart": dt.isoformat(),
                "key": key,
                "sha256": sha256_file(dest),
                "powerCount": pc,
                "powerMinimum": scalars.get("power", {}).get("minimum"),
                "tempMinimum": scalars.get("temperature", {}).get("minimum"),
                "areaMinimum": scalars.get("area", {}).get("minimum"),
                "kept": str(dest),
            }
        dest.unlink(missing_ok=True)
    return {"error": "all tried empty"}


def main() -> int:
    out_path = BUNDLE / "evidence" / "onset-hourly.jsonl"
    done = set()
    if out_path.exists():
        for line in out_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r.get("satellite"), r.get("hourStart")))
    with out_path.open("a", encoding="utf-8") as fh:
        for sat in ("G19", "G18"):
            for hour in range(0, 24):
                dt = datetime(2025, 5, 21, hour, tzinfo=UTC)
                if (sat, dt.isoformat()) in done:
                    continue
                rec = probe(sat, dt)
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                print(sat, hour, "->", (rec.get("powerMinimum"), rec.get("powerCount")) if rec and "powerMinimum" in rec else rec, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
