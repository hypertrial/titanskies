"""Reconstruct the archived Mount Baker storage-study inputs offline.

``root`` is the titanskies-data directory. Cell indices are the archived
2025 ordering, and the sorted (y, x) ordering for the 2024 experiment.
"""

import csv
import datetime as dt
import math
import struct
from pathlib import Path

import netCDF4 as nc

CELLS = [(3132, 573), (3133, 572), (3133, 573), (3134, 573)]
CAPS = (5000, 5005, 5010, 5050, 5100)
FRACTIONS = (0, 0.5, 1)


def _rows(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def archived_outputs(root):
    """Index the two storage tables by the same keys used by the replay."""
    base = root / "baker-full"
    outputs = {}
    for path, columns in (
        ("national/newyear_storage.csv", ("swe", "overflow", "bottom", "residual")),
        ("storage/extended.csv", ("swe", "overflow_mm", "bottom_mm", "residual_mm")),
    ):
        for row in _rows(base / path):
            if path.startswith("national/"):
                stamp = row["time"]
                if len(stamp) != 10 or not stamp.startswith("20240101") or not stamp.isdigit():
                    raise ValueError(f"Invalid New Year hour: {stamp}")
                event, hour = "jan24", int(stamp[-2:]) + 1
                cell = CELLS[1:].index((int(row["y"]), int(row["x"])))
                area = float(row["area"])
            else:
                event, hour = row["case"] + "25", int(row["hour"])
                cell, area = int(row["cell"]), float(row["area_m2"])
            key = event, int(row["cap"]), float(row["fraction"]), cell, hour
            if key in outputs:
                raise ValueError(f"Duplicate storage row: {key}")
            outputs[key] = area, struct.pack(">ffff", *(float(row[k]) for k in columns))
    return outputs


def _state(dataset, y, x):
    swe = float(dataset["SNEQV"][0, y, x])
    if not math.isfinite(swe):
        raise ValueError("Invalid initial SWE")
    return [
        min(5000, swe),
        dataset["SNOWH"][0, y, x],
        *dataset["SNLIQ"][0, y, :, x].astype(float),
        dataset["SNOWT_AVG"][0, y, x],
    ]


def _commands(state, forcing, fraction):
    return (
        "1\n" + " ".join(map(str, state)) + "\n" + "".join(f"2\n{snow * fraction} {rain} {air} 100 3600\n" for snow, rain, air in forcing)
    )


def cases(root: Path):
    root = Path(root)
    model = root / "baker-rerun/model"
    area_rows = _rows(root / "baker-rerun/forcingstudy/cells.csv")
    areas = {}
    for row in area_rows:
        key = (int(row["row_y_zero_based"]), int(row["column_x_zero_based"]))
        areas.setdefault(key, float(row["area_m2"]))
    events = {}
    with nc.Dataset(root / "baker-followup/history/raw/land18.nc") as ds:
        states = [_state(ds, *cell) for cell in CELLS]
    forcing = [[] for _ in CELLS]
    for t in ("2025010619", "2025010620", "2025010621", "2025010622", "2025010623", "2025010700"):
        land = root / "baker-followup/baker_nwm/raw/land-00.nc" if t == "2025010700" else model / "cycles" / f"{t}_land_tm00.nc"
        with nc.Dataset(land) as ds, nc.Dataset(root / "baker-followup/baker_nwm/raw" / f"{t[:8]}-{t[8:]}.nc") as air:
            for i, (y, x) in enumerate(CELLS):
                forcing[i].append((float(ds["QSNOW"][0, y, x]), float(ds["QRAIN"][0, y, x]), float(air["T2D"][0, y, x])))
    events["jan25"] = (CELLS, states, forcing)
    for name, base, current, air in (
        (
            "mar25",
            root / "snow-audit/national/raw/conus/2025031423_land_tm00.nc",
            root / "snow-audit/national/raw/conus/2025031500_land_tm00.nc",
            root / "snow-audit/national/raw/conus/2025031500_forcing_tm00.nc",
        ),
        (
            "dec25",
            model / "cycles/2025121023_land_tm00.nc",
            model / "cycles/2025121100_land_tm00.nc",
            model / "cycles/2025121100_forcing_tm00.nc",
        ),
    ):
        with nc.Dataset(base) as b, nc.Dataset(current) as c, nc.Dataset(air) as f:
            states = [_state(b, *cell) for cell in CELLS]
            forcing = [[(float(c["QSNOW"][0, y, x]), float(c["QRAIN"][0, y, x]), float(f["T2D"][0, y, x]))] for y, x in CELLS]
        events[name] = (CELLS, states, forcing)
    rows = _rows(root / "baker-full/national/newyear.csv")
    grouped = {}
    for row in rows:
        grouped.setdefault((int(row["y"]), int(row["x"])), []).append(row)
    cells = sorted(grouped)
    if len(cells) != 3 or len(rows) != 72:
        raise ValueError("unexpected 2024 event coverage")
    times = [(dt.datetime(2023, 12, 31, 23) + dt.timedelta(hours=i)).strftime("%Y%m%d%H") for i in range(25)]
    first_areas = {(int(r["row_y_zero_based"]), int(r["column_x_zero_based"])): float(r["area_m2"]) for r in area_rows[:25]}
    states, forcing = [], []
    with nc.Dataset(root / "baker-full/national/event" / (times[0] + ".nc")) as b:
        states = [_state(b, *cell) for cell in cells]
    if any(s[0] != 5000 for s in states):
        raise ValueError("unexpected 2024 initial SWE")
    for cell in cells:
        seq = grouped[cell]
        if [r["time"] for r in seq] != times[1:]:
            raise ValueError(f"unexpected 2024 time sequence for {cell}")
        forcing.append([])
        y, x = cell
        for t, row in zip(times[1:], seq, strict=True):
            with nc.Dataset(root / "baker-full/national/event" / (t + ".nc")) as f:
                if f.model_output_valid_time != dt.datetime.strptime(t, "%Y%m%d%H").strftime("%Y-%m-%d_%H:00:00"):
                    raise ValueError(f"wrong valid time: {t}")
                snow, rate = float(row["snow"]), float(row["forcing"])
                if not (abs(float(f["RAINRATE"][0, y, x]) * 3600 - rate) < 1e-5 and abs(rate - snow) < 0.025):
                    raise ValueError(f"forcing mismatch: {t} {cell}")
                forcing[-1].append((snow / 3600, 0, float(f["T2D"][0, y, x])))
    events["jan24"] = (cells, states, forcing)
    for event, (cells, states, forcing) in events.items():
        for cap in CAPS:
            for fraction in FRACTIONS:
                for i, cell in enumerate(cells):
                    area = (first_areas if event == "jan24" else areas)[cell]
                    yield event, cap, fraction, i, area, _commands(states[i], forcing[i], fraction)
