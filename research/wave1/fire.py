"""Lossless physical exchange and exact per-pixel interpretation for the 13-week Fire draft."""

import json
import re
from copy import deepcopy
from fractions import Fraction as Q
from pathlib import Path

import netCDF4
import numpy as np

from research.fire_capacity import blocks
from research.fire_capacity.frame import digest, file_digest, scan_time, validate_week

FIELDS = {
    "power": ("Power", "radiative_power"),
    "temperature": ("Temp", "temperature"),
    "area": ("Area", "area"),
}
MAX32 = Q((2**24 - 1) * 2**104)


def exact(x):
    if isinstance(x, (int, np.integer)):
        return Q(int(x))
    return Q(*x.as_integer_ratio())


def limits(m):
    if "valid_range" in m:
        if "valid_min" in m or "valid_max" in m:
            raise ValueError("ambiguous bounds")
        a, b = m["valid_range"]
    else:
        a, b = m.get("valid_min"), m.get("valid_max")
    if any(v is not None and (np.ndim(v) or not np.isfinite(v)) for v in (a, b)) or (a is not None and b is not None and a > b):
        raise ValueError("invalid bounds")
    return a, b


def classify(v, m):
    if not np.isfinite(v):
        return "nonfinite"
    for a in ("_FillValue", "missing_value"):
        if a in m and v in np.atleast_1d(m[a]):
            return "fill"
    a, b = limits(m)
    if (a is not None and v < a) or (b is not None and v > b):
        return "range"
    return "usable"


def spacing(value):
    # Input is an exact IEEE binary32 value. frexp exponent via integer bit lengths.
    x = abs(value)
    if not x:
        return Q(1, 2**150)
    e = x.numerator.bit_length() - x.denominator.bit_length()
    if x < Q(2) ** e:
        e -= 1
    return Q(2) ** max(e - 24, -150)


def select(arrays, attrs, scalars, sm, q, guide=False):
    label, suffix = FIELDS[q]
    m = attrs[label]
    packed = q != "power"
    for field in ("Mask", "DQF", label):
        meta = attrs[field]
        if (
            str(meta.get("_Unsigned", "false")).lower() != "false"
            or (field != label or not packed)
            and {"scale_factor", "add_offset"} & meta.keys()
        ):
            raise ValueError("unsupported packing")
    if None in limits(m):
        raise ValueError("missing pixel bounds")
    scale = exact(m["scale_factor"]) if packed else Q(1)
    offset = exact(m.get("add_offset", 0))
    if scale <= 0 or (not packed and ("scale_factor" in m or offset)):
        raise ValueError("unsupported packing")
    a, b = (75, 50000) if guide and not packed else limits(m)
    mask = arrays["Mask"]
    dqf = arrays["DQF"]
    # Complete reason raster. 0 usable, 1 mask, 2 DQF, 3 fill, 4 nonfinite, 5 range, 6 guide.
    reasons = np.ones(mask.shape, dtype="u1")
    good = np.isin(mask, [10, 30] if packed else [10, 13, 14, 30, 33, 34])
    for flag, valid in [("Mask", good), ("DQF", dqf == 0)]:
        if flag == "DQF":
            reasons[good] = 2
        for x in np.unique(arrays[flag][good]):
            if classify(x, attrs[flag]) != "usable":
                valid[arrays[flag] == x] = False
        good &= valid
    pixels = []
    for y, x in zip(*np.nonzero(good), strict=False):
        v = arrays[label][y, x]
        state = classify(v, m)
        if state != "usable":
            reasons[y, x] = {"fill": 3, "nonfinite": 4, "range": 5}[state]
            continue
        raw = exact(v)
        if guide and not packed and not (75 <= raw <= 50000):
            reasons[y, x] = 6
            continue
        point = raw * scale + offset
        h = scale / 2 if packed else spacing(point)
        lo = point - h
        hi = point + h
        if raw == a and (packed or point != 0):
            lo = Q(0)
        if raw == b:
            hi = MAX32
        code = int(v) if packed else int(v.view(np.uint32))
        pixels.append((int(y), int(x), code, point, lo, hi))
        reasons[y, x] = 0

    def scalar(prefix):
        name = prefix + "_fire_" + suffix
        if name in sm and ({"scale_factor", "add_offset"} & sm[name].keys() or str(sm[name].get("_Unsigned", "false")).lower() != "false"):
            raise ValueError("unexpected scalar packing")
        value = scalars.get(name)
        if value is None or classify(value, sm[name]) != "usable":
            return None
        value = exact(value)
        if prefix.startswith("total"):
            return int(value) if value.denominator == 1 and value >= 0 else None
        if guide and not packed and not 75 <= value <= 50000:
            return None
        return value

    return dict(
        selected=int(good.sum()),
        pixels=pixels,
        count=scalar("total_number_of_pixels_with"),
        stats={p: scalar(p) for p in ("minimum", "maximum", "mean")},
    ), reasons


def unpack_word(token):
    """Reinterpret a mandatory decimal uint32 token. A fill word remains a raw observation."""
    if not isinstance(token, str) or not re.fullmatch(r"0|[1-9][0-9]{0,9}", token) or int(token) > 0xFFFFFFFF:
        raise ValueError("invalid binary32 word")
    return np.frombuffer(int(token).to_bytes(4, "little"), dtype="<f4")[0]


def transport(path, expected_name):
    start, _ = scan_time(expected_name)
    rows = blocks.read_scan(path, raw_words=True)
    with netCDF4.Dataset(path) as ds:
        if tuple(len(ds.dimensions[k]) for k in ("y", "x")) != blocks.SHAPE or any(ds[k].dimensions != ("y", "x") for k in blocks.DTYPES):
            raise ValueError("invalid grid dimensions")
    pub = rows["published"][0]
    if pub.pop("dataset_name") != expected_name or pub.pop("platform_id") != "G19":
        raise ValueError("wrong source identity")
    pub["date"] = start.date().isoformat()
    return rows


def interpret(rows, q, guide=False):
    """Restore the full scan, then apply one named quantity's count and summary interpretation."""
    arrays = blocks.restore(rows)
    m = {z["layer"]: json.loads(z["attrs"]) for z in rows["plane"]}
    (pub,) = rows["published"]
    sm = json.loads(pub["metadata"])
    vals = {}
    for prefix in ("minimum", "maximum", "mean", "total_number_of_pixels_with"):
        name = prefix + "_fire_" + FIELDS[q][1]
        token = pub[name]
        if name.startswith("minimum"):
            vals[name] = unpack_word(token)
        elif name.startswith("total"):
            if not re.fullmatch(r"0|-?[1-9][0-9]{0,9}", token) or not -(2**31) <= int(token) < 2**31:
                raise ValueError("invalid count token")
            vals[name] = int(token)
        else:
            if not re.fullmatch("[a-f0-9]{8}", token):
                raise ValueError("invalid statistic token")
            vals[name] = np.frombuffer(bytes.fromhex(token), "<f4")[0]
    return select(arrays, m, vals, sm, q, guide)


def read(path, guide=False):
    rows = transport(path, Path(path).name)
    return dict(mode=Path(path).name.split("-")[-1][:2], **{q: interpret(rows, q, guide)[0] for q in FIELDS})


class Reader:
    def __init__(self, week, pin):
        week = deepcopy(week)
        if digest(week) != pin:
            raise ValueError("changed week")
        self.pin = pin
        self.byhash = {s["sha256"]: s for s in week["slots"] if s["sha256"]}
        validate_week(week)
        self.slots = week["slots"]

    def _check_pin(self, contract):
        if contract["extensions"].get("x_week") != self.pin:
            raise ValueError("week differs from contract")

    def expected_units(self, contract):
        self._check_pin(contract)
        return ((q, s["utc"]) for s in self.slots for q in FIELDS)

    def decode(self, raw_path, contract):
        self._check_pin(contract)
        h = file_digest(Path(raw_path))
        s = self.byhash[h]
        tables = transport(raw_path, Path(s["key"]).name)
        if file_digest(Path(raw_path)) != h:
            raise ValueError("source changed during extraction")
        for t, rs in tables.items():
            for row in rs:
                ref = "0" if t == "published" else row["layer"] if t == "plane" else ":".join(row[n] for n in ("layer", "y", "x"))
                yield dict(unit_ref=s["utc"], table=t, ref=ref, values=row)
