"""Rebuild the fixed historical draw and radar interruption windows."""

import argparse
import calendar
import csv
from datetime import datetime, timedelta
import importlib.util
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ffg_replay", HERE.parents[1] / "baker-rerun/ffgstudy/replay.py")
ffg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ffg)


def draw():
    rng = random.Random(20261223)
    for year in range(2020, 2027):
        for month in range(1, 13):
            if (year, month) < (2020, 11):
                continue
            days = 18 if (year, month) == (2026, 12) else calendar.monthrange(year, month)[1]
            hours = [0, 6, 12, 18]
            rng.shuffle(hours)
            for day, hour in zip(sorted(rng.sample(range(1, days + 1), 4)), hours):
                yield f"{year}{month:02}{day:02}{hour:02}"


def run(raw, output, edges=False, minutes=False):
    rows = []
    products = dict(ffg.PRODUCTS)
    products["h"] = ("RadarOnly_QPE_01H", (6, 2))
    times = draw()
    keys = ["radar"]
    if edges:
        keys = ["h"]
        times = [
            (datetime.strptime(start, "%Y%m%d%H") + timedelta(hours=i)).strftime("%Y%m%d%H")
            for start, n in [("2022082400", 48), ("2023060400", 240), ("2023112700", 72)]
            for i in range(n)
        ]
    if minutes:
        products.update(rate=("PrecipRate", (6, 1)), quality=("RadarQualityIndex", (8, 0)))
        keys = ["rate", "quality"]
        times = [
            (datetime.strptime(start, "%Y%m%d%H") + timedelta(minutes=i)).strftime("%Y%m%d%H%M")
            for start in ("2023061215", "2023112814")
            for i in range(-10, 72, 2)
        ]
    for t in times:
        row = {"time": t}
        for key in keys:
            product, ident = products[key]
            name = f"MRMS_{product}_00.00_{t[:8]}-{t[8:].ljust(6, '0')}.grib2.gz"
            url = f"{ffg.BASE}{product}_00.00/{t[:8]}/{name}"
            if t == "2021071918":
                # Missing in the original sample. Preserve the denominator.
                row.update(radar=None, radar_east=None, radar_med=None, spike=None)
                continue
            row[key], row[key + "_east"], row[key + "_med"] = ffg.sample(
                ffg.fetch(url, raw / key / (t + ".gz")), t, ident, neighborhood=True
            )
            if key == "radar":
                row["spike"] = row[key] >= 50 and row[key] - row["radar_med"] >= 40
        rows.append(row)
        print(t, flush=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--edges", action="store_true")
    modes.add_argument("--minutes", action="store_true")
    args = parser.parse_args()
    run(args.raw, args.output, args.edges, args.minutes)
