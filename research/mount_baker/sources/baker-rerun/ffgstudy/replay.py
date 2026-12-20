TIMES = [
    "2024100106",
    "2024110806",
    "2024122800",
    "2025010512",
    "2025010606",
    "2025010700",
    "2025010912",
    "2025012206",
    "2025020906",
    "2025021418",
    "2025021706",
    "2025021900",
    "2025022618",
    "2025030200",
    "2025041200",
    "2025041506",
    "2025041606",
    "2025041906",
    "2025042412",
    "2025042512",
    "2025042600",
    "2025050600",
    "2025050706",
    "2025051112",
    "2025052206",
    "2025060306",
    "2025062700",
    "2025092812",
    "2025113006",
    "2025123012",
    "2026010118",
    "2026011318",
    "2026011400",
    "2026011500",
    "2026011512",
    "2026011606",
    "2026012212",
    "2026020212",
    "2026020400",
    "2026020612",
    "2026020618",
    "2026020706",
    "2026030712",
    "2026032118",
    "2026032318",
    "2026032800",
    "2026040912",
    "2026041018",
    "2026042006",
    "2026042106",
    "2026042112",
    "2026042200",
    "2026050400",
    "2026051106",
    "2026051800",
    "2026052200",
    "2026061018",
    "2026101618",
    "2026111118",
    "2026111200",
    "2026112006",
    "2026120418",
]
"""Reacquire selected MRMS grids and compare them with six-hour guidance."""
import argparse
import csv
import gzip
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import eccodes as ec
import numpy as np
from PIL import Image

PRODUCTS = {
    "radar": ("RadarOnly_QPE_06H", (6, 4)),
    "ratio": ("FLASH_QPE_FFG06H", (12, 28)),
    "alt": ("MultiSensor_QPE_06H_Pass2", (6, 39)),
    "quality": ("RadarAccumulationQualityIndex_06H", (8, 12)),
}
BASE = "https://noaa-mrms-pds.s3.amazonaws.com/CONUS/"


def fetch(url, path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(url, timeout=120) as response:
            data = response.read()
        if not data:
            raise ValueError(f"empty response: {url}")
        path.write_bytes(data)
    return path


def sample(path, time, identity, neighborhood=False):
    with gzip.open(path) as f:
        data = f.read()
    if data[-4:] != b"7777":
        raise ValueError(f"incomplete GRIB: {path}")
    g = ec.codes_new_from_message(data)
    try:
        get = lambda key: ec.codes_get(g, key)
        assert (get("discipline"), get("Ni"), get("Nj"), get("scanningMode"), get("packingType"), get("bitmapPresent")) == (
            209,
            7000,
            3500,
            0,
            "grid_png",
            0,
        )
        assert (get("parameterCategory"), get("parameterNumber")) == identity
        assert get("validityDate") * 10000 + get("validityTime") == int(time.ljust(12, "0"))
        assert abs(get("latitudeOfFirstGridPointInDegrees") - 54.995) < 1e-5
        assert abs(get("longitudeOfFirstGridPointInDegrees") - 230.005) < 1e-5
        with Image.open(io.BytesIO(data[data.index(b"\x89PNG") :])) as im:
            value = np.asarray(im.crop((802, 607, 833, 638)), dtype=float)
            if value.ndim == 3:
                value = value @ np.array([65536, 256, 1])
        result = (value * 2 ** get("binaryScaleFactor") + get("referenceValue")) * 10 ** -get("decimalScaleFactor")
        result[result < 0] = np.nan
        if not np.isfinite(result[15, 15]):
            raise ValueError(f"missing value: {path}")
        if neighborhood:
            ring = result[np.maximum(*np.abs(np.indices(result.shape) - 15)) >= 2]
            return round(float(result[15, 15]), 4), round(float(result[15, 16]), 4), float(np.nanmedian(ring))
        return round(float(result[15, 15]), 4)
    finally:
        ec.codes_release(g)


def run(root, output):
    rows = []
    for t in TIMES:
        row = {"time": t}
        for key, (product, identity) in PRODUCTS.items():
            name = f"MRMS_{product}_00.00_{t[:8]}-{t[8:]}0000.grib2.gz"
            url = f"{BASE}{product}_00.00/{t[:8]}/{name}"
            row[key] = sample(fetch(url, root / key / (t + ".gz")), t, identity)
        valid = datetime.strptime(t, "%Y%m%d%H").replace(tzinfo=timezone.utc)
        url = "https://mesonet.agron.iastate.edu/api/1/ffg_bypoint.json?" + urlencode(
            {"lon": -121.825, "lat": 48.775, "valid": valid.isoformat()}
        )
        data = json.loads(fetch(url, root / "guidance" / (t + ".json")).read_text())
        row["guidance_mm"] = next(x["ffg_mm"] for x in data["ffg"] if x["hour"] == 6)
        row["initial_time"] = data["forecast_initial_time"]
        row["source"] = data.get("grib_source")
        row["ratio_from_guidance"] = row["radar"] / row["guidance_mm"] * 100
        row["pass2_guidance_ratio"] = row["alt"] / row["guidance_mm"] * 100
        rows.append(row)
        print(t, flush=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, type=Path, help="local cache, outside Git")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("guidance_comparison.csv"))
    args = parser.parse_args()
    run(args.raw, args.output)
