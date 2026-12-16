"""Check for interior rows made entirely of declared fill in a count anomaly."""

from __future__ import annotations

from pathlib import Path

import h5py
import netCDF4
import numpy as np

from research.protocol import sha

from . import replay_rows, store, study


def intervals(occupied: list[bool]) -> list[list[int]]:
    """Zero-based half-open intervals excluding the empty margins of a disk."""
    starts = [i for i, occupied_here in enumerate(occupied) if occupied_here]
    return [[a + 1, b] for a, b in zip(starts, starts[1:], strict=False) if b > a + 1]


def inspect(path: Path) -> dict:
    result = {}
    with netCDF4.Dataset(path) as first, h5py.File(path) as second:
        first.set_auto_maskandscale(False)
        for name in ("RRQPE", "DQF"):
            variable = first[name]
            fill = variable.getncattr("_FillValue")
            hdf = second[name]
            other = np.asarray(hdf.attrs["_FillValue"]).item()
            counts = []
            check = []
            for start in range(0, variable.shape[0], 192):
                counts.extend(np.count_nonzero(variable[start : start + 192] != fill, axis=1).tolist())
            for start in range(0, hdf.shape[0], 128):
                block = hdf[start : start + 128]
                check.extend((block.shape[1] - np.sum(block == other, axis=1)).tolist())
            if counts != check or fill != other:
                raise ValueError("Independent footprint checks disagree")
            result[name] = dict(nonfill=sum(counts), interior_missing_rows=intervals([n > 0 for n in counts]))
    return result


def windows(rows: list[dict]) -> set[tuple]:
    from datetime import datetime

    return {
        (x["sat"], (datetime.fromisoformat(x["slot"]) + i * study.STEP).isoformat())
        for x in rows
        if x["product"] == study.L and x["agreement"] and not x["reconciled"]
        for i in (-1, 0, 1)
    }


def audit(root: Path, rows: list[dict]) -> list[dict]:
    selected = windows(rows)
    with store.db(root) as c:
        retained = {url: store.checked(root, root / path) for url, path in c.execute("select url,path from assets where resident")}
    results = []
    for x in rows:
        if (x["sat"], x["slot"]) not in selected:
            continue
        p = retained.get(x["url"]) or study.original(root, x["sha"])
        data = dict(url=x["url"], sat=x["sat"], product=x["product"], start=x["start"], sha=x["sha"])
        if p.is_file():
            if sha(p) != x["sha"]:
                raise ValueError("Changed footprint input")
            data.update(inspect(p))
        results.append(data)
    return results


def excluded_rates(root: Path, rows: list[dict]) -> list[dict]:
    results = []
    for x in rows:
        if x["product"] != study.E or not x["agreement"] or x["reconciled"]:
            continue
        with store.db(root) as c:
            source = c.execute("select path from assets where url=? and resident=1", (x["url"],)).fetchone()
        if not source:
            continue
        path = store.checked(root, root / source[0])
        if sha(path) != x["sha"]:
            raise ValueError("Unexpected Enterprise bytes")
        primary = []
        with netCDF4.Dataset(path) as nc:
            v, q = nc["RRQPE"], nc["DQF"]
            q.set_auto_maskandscale(False)
            for start in range(0, v.shape[0], 128):
                v.set_auto_maskandscale(True)
                invalid = np.ma.getmaskarray(v[start : start + 128])
                flags = q[start : start + 128]
                invalid &= (flags != q._FillValue) & (flags % 2 == 0)
                if not invalid.any():
                    continue
                v.set_auto_maskandscale(False)
                data = v[start : start + 128]
                for i, j in zip(*np.nonzero(invalid), strict=True):
                    primary.append([int(i) + start, int(j), int(data[i, j]), int(flags[i, j])])
            fields = dict(
                scale=float(v.scale_factor),
                offset=float(v.add_offset),
                valid_range=v.valid_range.tolist(),
                fill=int(v._FillValue),
                quality=str(q.long_name),
            )
        if primary != replay_rows.invalid_rates(path):
            raise ValueError("Enterprise pixel exclusion disagreement")
        results.append(
            dict(
                start=x["start"], sat=x["sat"], sha=x["sha"], pixels=primary, columns=["row", "column", "packed_code", "quality"], **fields
            )
        )
    return results
