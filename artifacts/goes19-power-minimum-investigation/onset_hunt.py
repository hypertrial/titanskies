"""Bracket the FDCC summary-minimum onset month by month (investigation tooling).

For each satellite (G16/G17/G18/G19) and month (2025-01..2026-04), list S3
objects for a few fire-prone hours, download candidates until one file with
power count > 0 is found (max 6 tries), and record its raw summary scalars.
Empty tries are recorded and deleted. Writes onset-samples.jsonl + kept .nc
files under evidence/onset/.
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUNDLE = Path(__file__).resolve().parent
OUTDIR = BUNDLE / "evidence" / "onset"
sys.path.insert(0, str(BUNDLE))
sys.path.insert(0, str(ROOT))

from forensics import scalar_prepass_file  # noqa: E402

BUCKETS = {"G16": "noaa-goes16", "G17": "noaa-goes17", "G18": "noaa-goes18", "G19": "noaa-goes19"}
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}


def list_hour(bucket: str, prefix: str) -> list[str]:
    url = f"https://{bucket}.s3.amazonaws.com/?prefix={prefix}&delimiter=/"
    with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310
        root = ET.fromstring(resp.read())
    keys = []
    for el in root.findall("s3:Contents/s3:Key", NS):
        if el.text and el.text.endswith(".nc"):
            keys.append(el.text)
    return sorted(keys)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def try_month(sat: str, year: int, month: int) -> dict:
    bucket = BUCKETS[sat]
    tries: list[dict] = []
    candidates: list[str] = []
    for day in (3, 10, 17, 24):
        for hour in (20, 8, 2, 14):
            dt = datetime(year, month, day, hour, tzinfo=UTC)
            doy = dt.timetuple().tm_yday
            prefix = f"ABI-L2-FDCC/{year}/{doy:03d}/{hour:02d}/"
            try:
                keys = list_hour(bucket, prefix)
            except Exception as exc:  # noqa: BLE001
                tries.append({"slot": dt.isoformat(), "error": f"list failed: {exc}"})
                continue
            if not keys:
                tries.append({"slot": dt.isoformat(), "error": "no objects"})
                continue
            candidates.append(keys[len(keys) // 2])
            if len(candidates) >= 6:
                break
        if len(candidates) >= 6:
            break
    for key in candidates[:6]:
        url = f"https://{bucket}.s3.amazonaws.com/{key}"
        sat_dir = OUTDIR / sat
        sat_dir.mkdir(parents=True, exist_ok=True)
        dest = sat_dir / Path(key).name
        try:
            urllib.request.urlretrieve(url, dest)  # noqa: S310
            scalars = scalar_prepass_file(dest)
        except Exception as exc:  # noqa: BLE001
            tries.append({"key": key, "error": str(exc)})
            continue
        rec = {
            "satellite": sat,
            "month": f"{year:04d}-{month:02d}",
            "key": key,
            "url": url,
            "sha256": sha256_file(dest),
            "size": dest.stat().st_size,
            "scalars": scalars,
        }
        pcount = scalars.get("power", {}).get("count")
        rec["powerCount"] = pcount
        rec["powerMinimumRaw"] = scalars.get("power", {}).get("minimum")
        rec["verdict"] = "nonempty" if (pcount or 0) > 0 else "empty"
        tries.append(rec)
        if rec["verdict"] == "nonempty":
            rec["keptFile"] = str(dest.relative_to(ROOT)) if dest.is_relative_to(ROOT) else str(dest)
            return {"satellite": sat, "month": rec["month"], "result": rec, "tries": tries}
        dest.unlink(missing_ok=True)
    return {"satellite": sat, "month": f"{year:04d}-{month:02d}", "result": None, "tries": tries}


def main() -> int:
    OUTDIR.mkdir(parents=True, exist_ok=True)
    out_path = BUNDLE / "evidence" / "onset-samples.jsonl"
    months = []
    y, m = 2025, 1
    while (y, m) <= (2026, 4):
        months.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    with out_path.open("a", encoding="utf-8") as fh:
        done = set()
        if out_path.exists() and out_path.stat().st_size:
            for line in out_path.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                    done.add((r.get("satellite"), r.get("month")))
                except ValueError:
                    pass
        for sat in ("G18", "G19", "G16", "G17"):
            for year, month in months:
                if (sat, f"{year:04d}-{month:02d}") in done:
                    continue
                res = try_month(sat, year, month)
                fh.write(json.dumps(res) + "\n")
                fh.flush()
                r = res["result"]
                print(sat, res["month"], "->", (r["powerMinimumRaw"], r["powerCount"]) if r else "NO NONEMPTY", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
