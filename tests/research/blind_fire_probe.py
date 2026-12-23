#!/usr/bin/env python3
"""Independently compare daily boundary scans' valid fire power minima."""

import hashlib
import json
import re
from pathlib import Path

import netCDF4
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
PATTERNS = ("titanskies/.cache/fire/fresh/may-*/files/*.nc", "titanskies-data/goes19/week-*/files/*.nc")
CODES = (10, 13, 14, 30, 33, 34)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def valid(v, a):
    lo, hi = v.valid_range
    return np.isfinite(a) & (a >= lo) & (a <= hi) & (a != v._FillValue)


def scan(path):
    with netCDF4.Dataset(path) as ds:
        ds.set_auto_maskandscale(False)
        p, m, q = (ds.variables[k] for k in ("Power", "Mask", "DQF"))
        assert p.shape == m.shape == q.shape and len(p.shape) == 2
        assert all("scale_factor" not in v.ncattrs() and "add_offset" not in v.ncattrs() for v in (p, m, q))
        low, count = None, 0
        for y in range(0, p.shape[0], 256):
            sl = np.s_[y : y + 256, :]
            a, b, c = p[sl], m[sl], q[sl]
            eligible = valid(p, a) & valid(m, b) & valid(q, c) & np.isin(b, CODES) & (c == 0)
            count += int(eligible.sum())
            if eligible.any():
                value = float(a[eligible].min())
                low = value if low is None else min(low, value)
        s = ds.variables["minimum_fire_radiative_power"]
        raw = np.asarray(s[...]).item()
        scalar = float(raw) if bool(valid(s, raw)) else None
        return {
            "input": str(path.relative_to(ROOT)),
            "input_sha256": digest(path),
            "eligible_count": count,
            "pixel_minimum_mw": low,
            "scalar_minimum_mw": scalar,
            "equal": None if low is None or scalar is None else low == scalar,
        }


def main():
    groups = {}
    for pattern in PATTERNS:
        for path in ROOT.glob(pattern):
            match = re.search(r"_s(\d{7})(\d{7})_", path.name)
            if not match:
                raise ValueError(f"Unexpected filename: {path}")
            groups.setdefault(match.group(1), []).append((match.group(2), path))
    selected = []
    for day, entries in sorted(groups.items()):
        entries.sort(key=lambda x: (x[0], str(x[1])))
        selected.extend([(day, "first", entries[0][1]), (day, "last", entries[-1][1])])
    records = []
    for day, boundary, path in selected:
        record = {"day": day, "boundary": boundary, **scan(path)}
        records.append(record)
        print(day, boundary, record["eligible_count"], record["equal"], flush=True)
    payload = {"method": "raw float minimum; DQF=0; Mask=10,13,14,30,33,34; variable valid ranges and fill values", "records": records}
    data = (json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    out = ROOT / "titanskies-data/verified/blind"
    out.mkdir(parents=True, exist_ok=True)
    (out / "daily-boundary.json").write_bytes(data)
    (out / "daily-boundary.sha256").write_text(hashlib.sha256(data).hexdigest() + "  daily-boundary.json\n")


if __name__ == "__main__":
    main()
