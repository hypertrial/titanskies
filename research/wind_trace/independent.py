"""Independent bit-level check of the compressed NCEP GOES profiles.

Parse each file's DX definitions. This is intentionally a limited reader for
the relevant descriptors, not a replacement general BUFR implementation.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path

import duckdb
import numpy as np

from . import store

KEYS = "SAID CLATH CLONH PRLC WDIR WSPD YEAR MNTH DAYS HOUR MINU SECO".split()
PROFILES = {30, 31, 32, 34, 39, 99}


def tables(t: bytes, b: dict, d: dict) -> None:
    # NCEP DX layout: delayed tables A (67 bytes), B (112), D (71 + 6*n).
    pos = 1 + int(t[0]) * 67
    n = t[pos]
    pos += 1
    for _ in range(n):
        raw = t[pos : pos + 112].decode("ascii")
        b[raw[:6]] = (raw[6:14].strip(), raw[70:94].strip(), int(raw[94:98]), int(raw[98:109]), int(raw[109:112]))
        pos += 112
    n = t[pos]
    pos += 1
    for _ in range(n):
        code = t[pos : pos + 6].decode()
        count = t[pos + 70]
        pos += 71
        d[code] = [t[i : i + 6].decode() for i in range(pos, pos + 6 * count, 6)]
        pos += 6 * count
    if len(t) - pos not in (0, 1) or any(t[pos:]):
        raise ValueError("Unsupported DX layout")


def messages(path: Path) -> Iterator[tuple]:
    b: dict = {}
    d: dict = {}
    index = 0
    with path.open("rb") as f:
        while True:
            padding = 0
            start = f.read(1)
            while start == b"\0" and padding < 8:
                padding += 1
                start = f.read(1)
            if not start:
                break
            prefix = start + f.read(7)
            if len(prefix) != 8 or prefix[:4] != b"BUFR" or prefix[7] != 3:
                raise ValueError("Unsupported BUFR header")
            size = int.from_bytes(prefix[4:7])
            if size < 32:
                raise ValueError("Invalid message length")
            m = prefix + f.read(size - 8)
            if len(m) != size or m[-4:] != b"7777":
                raise ValueError("Truncated BUFR message")
            pos = 8 + int.from_bytes(m[8:11])
            if m[15] & 128:
                pos += int.from_bytes(m[pos : pos + 3])
            end = pos + int.from_bytes(m[pos : pos + 3])
            header = m[pos:end]
            n = int.from_bytes(header[4:6])
            if end + int.from_bytes(m[end : end + 3]) != size - 4:
                raise ValueError("Invalid Section 4")
            if m[16] == 11:
                # Some dumps concatenate independent dictionaries.
                if m[end + 4]:
                    b.clear()
                    d.clear()
                tables(m[end + 4 : -4], b, d)
                continue
            index += 1
            if n and m[16] == 5 and m[17] in PROFILES:
                if not header[6] & 64 or len(header) != 10 or header[7] >> 6 != 3:
                    raise ValueError("Unsupported NCEP compression or sequence")
                key = f"3{header[7] & 63:02d}{header[8]:03d}"
                yield index, m[17], n, b, d, key, m[end + 4 : -4]


class Reader:
    def __init__(self, data: bytes, n: int, b: dict, d: dict) -> None:
        self.data = data
        self.n = n
        self.b = b
        self.d = d
        self.pos = 0
        self.extra = 0

    def take(self, width: int) -> int:
        i = self.pos
        self.pos += width
        j = (self.pos + 7) // 8
        if j > len(self.data):
            raise ValueError("Truncated bit field")
        return (int.from_bytes(self.data[i // 8 : j]) >> (j * 8 - self.pos)) & ((1 << width) - 1)

    def field(self, k: str, want: bool = True) -> np.ndarray | None:
        name, units, scale, ref, bits = self.b[k]
        width = bits + self.extra
        base = self.take(width)
        inc = self.take(6)
        start = self.pos
        self.pos += self.n * inc * (8 if units.startswith("CCITT") else 1)
        if self.pos > len(self.data) * 8:
            raise ValueError("Compressed field exceeds message")
        if not want:
            return None
        if width > 32 or inc > 32 or abs(scale) > 12:
            raise ValueError(f"Unsupported width or scale for {name}")
        if inc:
            # Big-endian 64-bit sliding windows extract independent increments.
            raw = self.data[start // 8 : (self.pos + 7) // 8] + bytes(8)
            offsets = start % 8 + np.arange(self.n, dtype=np.uint64) * inc
            words = np.ndarray((len(raw) - 7,), dtype=">u8", buffer=raw, strides=(1,))
            difference = (words[offsets // 8] >> (64 - inc - offsets % 8)) & ((1 << inc) - 1)
            vals = difference.astype(float) + base
            vals[difference == (1 << inc) - 1] = np.nan
        else:
            vals = np.full(self.n, base if base != (1 << width) - 1 else np.nan, dtype=float)
        return (vals + ref) * 10.0 ** (-scale)

    def decode(self, key: str, subtype: int) -> dict:
        values: dict[str, np.ndarray] = {}
        seq = iter(self.d[key])
        for k in seq:
            if k.startswith("201"):
                self.extra = int(k[3:]) - 128 if k != "201000" else 0
            elif k == "360002":
                if self.d[k] != ["101000", "031001"]:
                    raise ValueError("Unrecognized delayed replication")
                count = self.field("031001")
                if count is None or not np.isfinite(count).all() or np.ptp(count) or count[0] > 32:
                    raise ValueError("Inconsistent compressed repetitions")
                fields = self.d[next(seq)]
                for _ in range(int(count[0])):
                    for descriptor in fields:
                        mnemonic = self.b[descriptor][0]
                        ch = self.field(descriptor, mnemonic == "CHNM")
                        if ch is not None:
                            if "CHNM" in values and not np.array_equal(values["CHNM"], ch, equal_nan=True):
                                raise ValueError("Inconsistent channel identifiers")
                            values["CHNM"] = ch
                if "CHNM" in values:
                    break
            elif k.startswith("0"):
                name = self.b[k][0]
                value = self.field(k, name in KEYS)
                if value is not None:
                    values.setdefault(name, value)
            else:
                raise ValueError(f"Unsupported descriptor {k}")
        if set(KEYS) - values.keys() or (subtype != 99 and "CHNM" not in values):
            raise ValueError("Required descriptors unavailable")
        return values


def vectors(p: Path) -> Iterator[np.ndarray]:
    for msg, sub, n, b, d, key, data in messages(p):
        # Link tolerances are valid only for these scales in the source DX.
        scales = {"CLATH": 5, "CLONH": 5, "PRLC": -1, "WDIR": 0, "WSPD": 1, "SECO": 0}
        for name, _, scale, _, _ in b.values():
            if name in scales and scale != scales[name]:
                raise ValueError(f"Unsupported resolution for {name}")
        a = Reader(data, n, b, d).decode(key, sub)
        use = np.logical_and.reduce([np.isfinite(a[k]) for k in KEYS]) & np.isin(a["SAID"], [270, 271, 272, 273])
        use &= (abs(a["CLATH"]) <= 90) & (a["CLONH"] >= -180) & (a["CLONH"] <= 360) & (a["PRLC"] > 0) & (a["PRLC"] <= 110000)
        use &= (a["WDIR"] >= 0) & (a["WDIR"] <= 360) & (a["WSPD"] >= 0) & (a["WSPD"] <= 155)
        if not use.any():
            continue
        day = np.column_stack([a[k][use] for k in KEYS[6:9]]).astype(int)
        dates, inverse = np.unique(day, axis=0, return_inverse=True)
        midnight = np.array([dt.datetime(row[0], row[1], row[2], tzinfo=dt.UTC).timestamp() for row in dates])[inverse.reshape(-1)]
        seconds = (a["HOUR"] * 3600 + a["MINU"] * 60 + a["SECO"])[use] + midnight
        band = a.get("CHNM", np.full(n, np.nan))[use]
        yield np.column_stack(
            [
                np.full(len(day), msg),
                np.flatnonzero(use) + 1,
                a["SAID"][use] - 254,
                band,
                a["CLATH"][use],
                a["CLONH"][use],
                a["PRLC"][use] / 100,
                a["WDIR"][use],
                a["WSPD"][use],
                seconds,
            ]
        )


def compare(path: Path, parquet: Path) -> int:
    """Compare every selected row in order, including both sides' multiplicity."""
    n = 0
    with duckdb.connect(config={"threads": 2, "memory_limit": "800MB"}) as db:
        rows = db.execute(
            """select message, subset, cast(substr(satellite,2) as integer),band,lat,lon,
        pressure,direction,speed,time from read_parquet(?) order by message,subset""",
            [str(parquet)],
        )
        for data in vectors(path):
            primary = np.asarray(rows.fetchmany(len(data)), dtype=float)
            if data.shape != primary.shape or not np.allclose(data, primary, rtol=0, atol=1e-7, equal_nan=True):
                raise ValueError(f"Decoder mismatch at message {int(data[0, 0])} after {n} rows")
            n += len(data)
        if rows.fetchone() or not n:
            raise ValueError("Unreconciled or empty population")
    return n


def verify_file(root: Path, job: dict) -> dict:
    path = Path(job["path"])
    table = root / "decoded" / (job["sha"] + ".parquet")
    out = root / "secondary" / (job["sha"] + ".json")
    if not table.exists():
        return {"status": "pending"}
    if store.sha(path) != job["sha"]:
        raise ValueError("Source digest mismatch")
    code = store.sha(Path(__file__))
    identity = dict(source=job["sha"], parquet=store.sha(table), reader=code)
    if out.exists():
        rec = store.load(out)
        if rec["identity"] == identity:
            return rec
    try:
        rec = dict(status="agreed", rows=compare(path, table), identity=identity)
    except (ValueError, IndexError, KeyError, OverflowError, StopIteration, duckdb.Error) as exc:
        rec = dict(status="unresolved", reason=str(exc)[:220], identity=identity)
    store.save(out, dict(value=rec, sha256=store.digest(rec)))
    return rec
