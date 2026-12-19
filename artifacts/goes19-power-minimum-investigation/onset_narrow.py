"""Daily onset narrowing, May-Jun 2025, G19 primary + G18 confirm (tooling only)."""
from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUNDLE = Path(__file__).resolve().parent
sys.path.insert(0, str(BUNDLE))
sys.path.insert(0, str(ROOT))

from forensics import scalar_prepass_file  # noqa: E402
from onset_hunt import BUCKETS, list_hour, sha256_file  # noqa: E402


def probe_day(sat: str, day: datetime) -> dict:
    bucket = BUCKETS[sat]
    doy = day.timetuple().tm_yday
    outdir = BUNDLE / "evidence" / "onset-narrow" / sat
    outdir.mkdir(parents=True, exist_ok=True)
    tries = []
    for hour in (20, 2, 8, 14, 23):
        prefix = f"ABI-L2-FDCC/{day.year}/{doy:03d}/{hour:02d}/"
        try:
            keys = list_hour(bucket, prefix)
        except Exception as exc:  # noqa: BLE001
            tries.append({"hour": hour, "error": str(exc)})
            continue
        if not keys:
            tries.append({"hour": hour, "error": "no objects"})
            continue
        for key in keys[:: max(1, len(keys) // 3)][:3]:
            url = f"https://{bucket}.s3.amazonaws.com/{key}"
            dest = outdir / Path(key).name
            try:
                import urllib.request
                urllib.request.urlretrieve(url, dest)  # noqa: S310
                scalars = scalar_prepass_file(dest)
            except Exception as exc:  # noqa: BLE001
                tries.append({"key": key, "error": str(exc)})
                continue
            pcount = scalars.get("power", {}).get("count")
            rec = {
                "satellite": sat,
                "day": day.strftime("%Y-%m-%d"),
                "key": key,
                "sha256": sha256_file(dest),
                "powerCount": pcount,
                "powerMinimum": scalars.get("power", {}).get("minimum"),
                "tempMinimum": scalars.get("temperature", {}).get("minimum"),
                "areaMinimum": scalars.get("area", {}).get("minimum"),
                "scalars": scalars,
            }
            tries.append(rec)
            if (pcount or 0) > 0:
                return {"found": rec, "tries": tries}
            dest.unlink(missing_ok=True)
    return {"found": None, "tries": tries}


def main() -> int:
    start = datetime(2025, 5, 4, tzinfo=UTC)
    days = [start + timedelta(days=i) for i in range(32)]  # May4..Jun4
    out_path = BUNDLE / "evidence" / "onset-narrow.jsonl"
    done: dict[tuple[str, str], dict] = {}
    if out_path.exists():
        for line in out_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done[(r["satellite"], r["day"])] = r
    with out_path.open("a", encoding="utf-8") as fh:
        for sat in ("G19", "G18"):
            for day in days:
                if (sat, day.strftime("%Y-%m-%d")) in done:
                    continue
                res = probe_day(sat, day)
                rec = {"satellite": sat, "day": day.strftime("%Y-%m-%d"), **res}
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                f = res["found"]
                print(sat, rec["day"], "->", (f["powerMinimum"], f["powerCount"]) if f else "NONE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
