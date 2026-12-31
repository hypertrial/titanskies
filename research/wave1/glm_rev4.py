"""Wave 1 GLM research reader, revision 4. Preserve the version 2 wire format."""

import base64
import csv
import hashlib
import io
import json
import re
from datetime import datetime
from pathlib import Path

import netCDF4 as nc
import numpy as np

NAMES = (
    "event_id",
    "event_parent_group_id",
    "group_id",
    "group_parent_flash_id",
    "flash_id",
)
LENGTHS = ("number_of_events", "number_of_groups", "number_of_flashes")
COUNTS = ("event_count", "group_count", "flash_count")
WIDTHS = (4, 4, 4, 2, 2)
AXES = (0, 0, 1, 1, 2)


def require(cond, why):
    if not cond:
        raise ValueError(why)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def wire(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def attr(v):
    if isinstance(v, str):
        return v
    a = np.asarray(v)
    if a.dtype.kind not in "iuf":
        return a.tolist()
    t = a.dtype.newbyteorder("<")
    return dict(dtype=t.str, shape=list(a.shape), hex=a.astype(t).tobytes().hex())


def metadata(v):
    return {k: attr(v.getncattr(k)) for k in sorted(v.ncattrs())}


def extract(path):
    data = Path(path).read_bytes()
    with nc.Dataset("unit", memory=data) as ds:
        ds.set_auto_maskandscale(False)
        dims = [len(ds.dimensions[k]) for k in LENGTHS]
        attrs = {}
        counts = []
        arrays = []
        missing = []
        for k in COUNTS:
            v = ds[k]
            attrs[k] = metadata(v)
            # Raw reads bypass netCDF4's automatic unsigned interpretation. Check
            # the declaration independently of the signed storage dtype.
            unsigned = attrs[k].get("_Unsigned", "false")
            require(
                v.dimensions == () and v.dtype == np.dtype("i4") and isinstance(unsigned, str) and unsigned.lower() == "false",
                f"{k} must be a signed int32 scalar with _Unsigned absent or false",
            )
            require(
                int(v.getncattr("_FillValue")) == -1 and np.array_equal(v.valid_range, [1, 630000]),
                "count metadata drift",
            )
            require(not {"scale_factor", "add_offset"} & set(v.ncattrs()), "packed count")
            if "missing_value" in v.ncattrs():
                require(np.all(np.asarray(v.missing_value) == -1), "unknown count code")
            counts.append(int(v[()]))
        for k, b, j in zip(NAMES, WIDTHS, AXES, strict=False):
            v = ds[k]
            attrs[k] = metadata(v)
            require(
                v.dimensions == (LENGTHS[j],) and v.shape == (dims[j],),
                "invalid vector axis",
            )
            require(
                v.dtype.kind == "i" and v.dtype.itemsize == b and str(getattr(v, "_Unsigned", "")).lower() == "true",
                "unsupported storage",
            )
            require(not {"scale_factor", "add_offset"} & set(v.ncattrs()), "packed id")
            raw = v[:].astype("<i" + str(b))
            codes = []
            for name in ("_FillValue", "missing_value"):
                if name in v.ncattrs():
                    values = np.asarray(v.getncattr(name))
                    require(values.dtype == v.dtype and values.ndim <= 1 and values.size, "invalid vector missing code")
                    codes.extend(int(x) for x in values.flat)
            # get_fill_value distinguishes enabled default fill from NC_NOFILL.
            fill = v.get_fill_value()
            if fill is not None:
                codes.append(int(fill))
            missing.append(np.flatnonzero(np.isin(raw, codes)).tolist())
            arrays.append(raw.view("<u" + str(b)).tolist())
        prov = {
            k: attr(ds.getncattr(k))
            for k in sorted(ds.ncattrs())
            if k in ("production_site", "lut_filenames", "dataset_name", "platform_ID") or "lut" in k.lower()
        }
        for k, v in ds.variables.items():
            if "lut" in k.lower() or "lut_filenames" in v.ncattrs():
                prov["variable." + k] = metadata(v)
    return (
        dict(counts=counts, dims=dims, arrays=arrays, missing=missing),
        attrs,
        prov,
        data,
    )


def read(path):
    return extract(path)[0]


def segment(name, offset, b, n, blob):
    return dict(
        field=name,
        offset=str(offset),
        count=str(n),
        bits=str(8 * b),
        payload=base64.b64encode(blob).decode() if blob else "empty",
        sha256=digest(blob),
    )


def source_binding(row, data):
    """Check the separately pinned manifest before comparing invariant rows."""
    sha = digest(data)
    require(row["sha256"] == row["expected_sha256"] == sha, "source digest")
    supplier = row.get("supplier_md5", "")
    return dict(
        source=row["source_key"],
        sha256=sha,
        supplier=supplier,
        supplier_match=bool(supplier and hashlib.md5(data, usedforsecurity=False).hexdigest() == supplier),
    )


class Reader:
    def __init__(self, manifest, pin):
        raw = Path(manifest).read_bytes()
        require(digest(raw) == pin, "manifest drift")
        self.rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
        self.index = {r["sha256"]: r for r in self.rows}
        require(
            len(self.index) == len(self.rows) == len({r["file"] for r in self.rows}),
            "duplicate unit",
        )
        for r in self.rows:
            require(
                re.fullmatch("[a-f0-9]{64}", r["sha256"])
                and r["expected_sha256"] == r["sha256"]
                and Path(r["source_key"]).name == r["file"]
                and re.fullmatch(r"OR_GLM-L2-LCFA_G19_s[0-9]{14}_e[0-9]{14}_c[0-9]{14}\.nc", r["file"]),
                "manifest binding",
            )

    def expected_units(self, contract):
        return (("closure", r["file"]) for r in self.rows)

    def decode(self, raw_path, contract):
        h = digest(Path(raw_path).read_bytes())
        r = self.index[h]
        result, attrs, prov, data = extract(raw_path)
        require(digest(data) == h, "changed source")
        u = r["file"]
        stamp = u.split("_s")[1][:14]
        when = datetime.strptime(stamp, "%Y%j%H%M%S%f")
        require(when.strftime("%Y%j%H%M%S%f")[:14] == stamp, "invalid GLM timestamp")
        day = when.date().isoformat()
        require(prov.get("platform_ID", "G19") == "G19", "platform identity")
        if "dataset_name" in prov:
            require(prov["dataset_name"] == u, "file identity")
        binding = contract["extensions"]["x_bindings_by_unit"][u]
        require(binding == source_binding(r, data), "unverified source binding")
        header = dict(
            attrs=attrs,
            provenance={k: v for k, v in prov.items() if k in ("production_site", "platform_ID", "lut_filenames")},
            order=NAMES,
            dims=result["dims"],
            missing=result["missing"],
        )

        def row(t, ref, values):
            return dict(unit_ref=u, table=t, ref=ref, values=values)

        yield row(
            "counts",
            "0",
            dict(date=day, **dict(zip(COUNTS, map(str, result["counts"]), strict=False))),
        )
        blob = wire(header)
        yield row("vectors", "file_header:0", segment("file_header", 0, 1, len(blob), blob))
        for k, b, items in zip(NAMES, WIDTHS, result["arrays"], strict=False):
            for i in range(0, max(1, len(items)), 1000):
                part = items[i : i + 1000]
                yield row(
                    "vectors",
                    f"{k}:{i}",
                    segment(
                        k,
                        i,
                        b,
                        len(part),
                        np.asarray(part, dtype="<u" + str(b)).tobytes(),
                    ),
                )
