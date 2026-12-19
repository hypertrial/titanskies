"""Probe empty-file summary encoding by month, Jun-Sep 2026 G19 (tooling only).

Finds power-count==0 files in Jun/Jul/Aug 2026 (and confirms Sep 2026) and
records their raw min/max/mean/std scalars, to date the -999 -> NaN empty-mean
encoding change observed between the May and Sep-Nov 2026 corpora.
"""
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
from onset_hunt import BUCKETS, list_hour  # noqa: E402


def main() -> int:
    bucket = BUCKETS["G19"]
    outdir = BUNDLE / "evidence" / "empty-probe"
    outdir.mkdir(parents=True, exist_ok=True)
    results = []
    for year, month in [(2026, 6), (2026, 7), (2026, 8), (2026, 9)]:
        found = 0
        for day in (2, 5, 9, 13, 17, 21, 25):
            if found >= 2:
                break
            dt = datetime(year, month, day, tzinfo=UTC)
            doy = dt.timetuple().tm_yday
            for hour in (8, 11, 14, 5, 17):
                if found >= 2:
                    break
                prefix = f"ABI-L2-FDCC/{year}/{doy:03d}/{hour:02d}/"
                try:
                    keys = list_hour(bucket, prefix)
                except Exception:  # noqa: BLE001
                    continue
                for key in keys[::3]:
                    dest = outdir / Path(key).name
                    try:
                        urllib.request.urlretrieve(f"https://{bucket}.s3.amazonaws.com/{key}", dest)  # noqa: S310
                        scalars = scalar_prepass_file(dest)
                    except Exception:  # noqa: BLE001
                        continue
                    pc = scalars.get("power", {}).get("count")
                    if pc == 0:
                        rec = {"month": f"{year:04d}-{month:02d}", "key": key, "powerScalars": scalars["power"],
                               "tempScalars": scalars["temperature"], "areaScalars": scalars["area"]}
                        results.append(rec)
                        print(rec["month"], "power min/max/mean/std=",
                              scalars["power"].get("minimum"), scalars["power"].get("maximum"),
                              scalars["power"].get("mean"), scalars["power"].get("standard_deviation"), flush=True)
                        found += 1
                        break
                    dest.unlink(missing_ok=True)
    (BUNDLE / "evidence" / "empty-probe.json").write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    print(f"empty files found: {len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
