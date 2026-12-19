"""Raw-file forensics for the GOES-19 power-minimum investigation (tooling only).

Subcommands:
  dump FILE...        metadata + raw scalar dump (netCDF4, mask/scale off) -> JSON
  prepass DIR...      scalar-only pass over .nc files (h5py) -> JSONL on stdout
  sample FILE...      full per-file capture: prod audit summary, without-min
                      solver status, independent h5py reader, population
                      tables P0-P6 -> JSON on stdout (one object per file)
Read-only against input files. Writes nothing.
"""
from __future__ import annotations

import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

QUANTITIES = {
    "temperature": ("Temp", "temperature"),
    "area": ("Area", "area"),
    "power": ("Power", "radiative_power"),
}
STATS = ("minimum", "mean", "maximum", "standard_deviation")
FIRE_MASKS = list(range(10, 16)) + list(range(30, 36))
ELIGIBLE_MASK = {"temperature": [10, 30], "area": [10, 30], "power": [10, 13, 14, 30, 33, 34]}


def frac_str(fr: Fraction | None) -> str | None:
    if fr is None:
        return None
    return str(fr.numerator) if fr.denominator == 1 else f"{fr.numerator}/{fr.denominator}"


def frac_of(value: Any) -> Fraction:
    if isinstance(value, np.ndarray):
        value = value.reshape(-1)[0]
    return Fraction(float(value))


def jsonable(value: Any) -> Any:
    if isinstance(value, Fraction):
        return frac_str(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dump_file(path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"file": str(path), "name": path.name, "sha256": sha256_file(path)}
    ds = netCDF4.Dataset(path)
    try:
        out["global_attributes"] = {a: jsonable(ds.getncattr(a)) for a in ds.ncattrs()}
        variables: dict[str, Any] = {}
        for name, var in ds.variables.items():
            var.set_auto_maskandscale(False)
            attrs = {a: jsonable(var.getncattr(a)) for a in var.ncattrs()}
            entry: dict[str, Any] = {
                "dtype": str(var.dtype),
                "shape": list(var.shape),
                "attributes": attrs,
            }
            if var.size and len(var.shape) <= 1:
                try:
                    arr = np.asarray(var[...]).reshape(-1)
                    entry["values"] = [jsonable(v) for v in arr.tolist()]
                    entry["float32_bits"] = [int(np.float32(v).view(np.int32)) for v in arr.tolist()] if np.dtype(var.dtype).kind == "f" else None
                except (ValueError, TypeError, IndexError):
                    entry["values"] = None
            variables[name] = entry
        out["variables"] = variables
        out["dimensions"] = {k: len(v) for k, v in ds.dimensions.items()}
    finally:
        ds.close()
    return out


def scalar_prepass_file(path: Path) -> dict[str, Any]:
    row: dict[str, Any] = {"name": path.name}
    with h5py.File(path, "r") as f:
        for qname, (var, suffix) in QUANTITIES.items():
            q: dict[str, Any] = {}
            for stat in ("minimum", "mean", "maximum", "standard_deviation"):
                key = f"{stat}_fire_{suffix}"
                if key in f:
                    q[stat] = float(np.asarray(f[key][()]).reshape(-1)[0])
            count_key = f"total_number_of_pixels_with_fire_{suffix}"
            if count_key in f:
                q["count"] = float(np.asarray(f[count_key][()]).reshape(-1)[0])
            q["count_cell_methods"] = f[count_key].attrs.get("cell_methods", "") if count_key in f else None
            if isinstance(q["count_cell_methods"], bytes):
                q["count_cell_methods"] = q["count_cell_methods"].decode("utf-8", "replace")
            row[qname] = q
    return row


def decoded_present(raw: np.ndarray, attrs: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, Fraction, Fraction, Fraction | None]:
    """Return (decoded float64 array, present mask, scale, offset, fill-as-Fraction-or-None).

    Present mimics decoder._classify: packed vars check the raw int against
    valid_range; float vars check the decoded value. Fill compares exact.
    """
    scale = frac_of(attrs["scale_factor"]) if "scale_factor" in attrs else Fraction(1)
    offset = frac_of(attrs["add_offset"]) if "add_offset" in attrs else Fraction(0)
    fill = frac_of(attrs["_FillValue"]) if "_FillValue" in attrs else None
    valid = attrs.get("valid_range")
    lo = frac_of(valid[0]) if valid is not None and len(np.asarray(valid).reshape(-1)) >= 2 else None
    hi = frac_of(valid[1]) if valid is not None and len(np.asarray(valid).reshape(-1)) >= 2 else None
    if "scale_factor" in attrs:  # packed integer storage
        raw_i = raw.astype(np.int64)
        decoded = raw_i.astype(np.float64) * float(scale) + float(offset)
        present = np.ones(raw.shape, dtype=bool)
        if fill is not None:
            present &= raw_i != int(fill)
        raw_frac_lo = lo
        raw_frac_hi = hi
        if raw_frac_lo is not None:
            present &= raw_i >= int(raw_frac_lo)
        if raw_frac_hi is not None:
            present &= raw_i <= int(raw_frac_hi)
        return decoded, present, scale, offset, fill
    decoded = raw.astype(np.float64)
    present = np.isfinite(decoded)
    if fill is not None:
        present &= decoded != float(fill)
    if lo is not None:
        present &= decoded >= float(lo)
    if hi is not None:
        present &= decoded <= float(hi)
    return decoded, present, scale, offset, fill


def pop_stats(name: str, decoded_f: np.ndarray, sel: np.ndarray, raw: np.ndarray,
              mask_arr: np.ndarray, dqf_arr: np.ndarray, scale: Fraction, offset: Fraction,
              packed: bool) -> dict[str, Any]:
    n = int(sel.sum())
    if n == 0:
        return {"population": name, "n": 0, "n_zero": 0, "minimum": None, "maximum": None, "mean_float": None}
    vals = decoded_f[sel]
    idx = int(np.argmin(vals))
    rows, cols = np.where(sel)
    r, c = int(rows[idx]), int(cols[idx])
    raw_min = raw[r, c]
    if packed:
        min_exact = Fraction(int(raw_min)) * scale + offset
    else:
        min_exact = frac_of(raw_min)
    entry: dict[str, Any] = {
        "population": name,
        "n": n,
        "n_zero": int((vals == 0.0).sum()),
        "minimum": frac_str(min_exact),
        "minimum_float": float(vals[idx]),
        "maximum_float": float(vals.max()),
        "mean_float": float(vals.mean()),
        "argmin": {"row": r, "col": c, "mask": int(mask_arr[r, c]), "dqf": int(dqf_arr[r, c]),
                   "raw": jsonable(raw_min), "decoded_float": float(vals[idx])},
    }
    if n <= 50000:
        if packed:
            raws = raw[sel].astype(np.int64).reshape(-1)
            total = sum((Fraction(int(x)) * scale + offset for x in raws), Fraction(0))
        else:
            total = sum((frac_of(x) for x in raw[sel].reshape(-1)), Fraction(0))
        entry["mean_exact"] = frac_str(total / n)
        entry["maximum_exact"] = frac_str(Fraction(int(raw[sel].max())) * scale + offset) if packed else frac_str(frac_of(raw[sel].max()))
    return entry


def populations(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {}
    with h5py.File(path, "r") as f:
        mask_arr = np.asarray(f["Mask"][()])
        dqf_arr = np.asarray(f["DQF"][()])
        fire = np.isin(mask_arr, FIRE_MASKS)
        dqf0 = dqf_arr == 0
        result["grid_shape"] = list(mask_arr.shape)
        result["mask_counts"] = {str(int(k)): int(v) for k, v in zip(*np.unique(mask_arr, return_counts=True))}
        result["dqf_counts"] = {str(int(k)): int(v) for k, v in zip(*np.unique(dqf_arr, return_counts=True))}
        per_q: dict[str, Any] = {}
        for qname, (var, suffix) in QUANTITIES.items():
            ds = f[var]
            raw = np.asarray(ds[()])
            attrs = {k: ds.attrs[k] for k in ds.attrs}
            packed = "scale_factor" in attrs
            decoded_f, present, scale, offset, fill = decoded_present(raw, attrs)
            elig = np.isin(mask_arr, ELIGIBLE_MASK[qname])
            saturated = np.isin(mask_arr, sorted(set(ELIGIBLE_MASK[qname]) | {11, 31}))
            pops = {
                "P0_ours": elig & dqf0 & present,
                "P1_firemask_dqf0": fire & dqf0 & present,
                "P2_firemask_anydqf": fire & present,
                "P3_plus_saturated": saturated & dqf0 & present,
                "P4_wholegrid_present": present,
                "P6_eligmask_anydqf": elig & present,
            }
            q_entry: dict[str, Any] = {
                "variable_meta": {
                    "dtype": str(ds.dtype),
                    "scale_factor": frac_str(scale) if "scale_factor" in attrs else None,
                    "add_offset": frac_str(offset) if "add_offset" in attrs else None,
                    "fill": frac_str(fill),
                    "valid_range": [jsonable(x) for x in np.asarray(attrs.get("valid_range", [])).reshape(-1).tolist()] if "valid_range" in attrs else None,
                    "units": jsonable(attrs.get("units", "")),
                    "cell_methods": jsonable(attrs.get("cell_methods", "")),
                },
                "populations": {pname: pop_stats(pname, decoded_f, sel, raw, mask_arr, dqf_arr, scale, offset, packed)
                                for pname, sel in pops.items()},
            }
            # P5: fill/invalid-as-zero over the whole grid (incoherent-population control).
            fill_as_zero_vals = np.where(present, decoded_f, 0.0)
            q_entry["populations"]["P5_fill_as_zero_wholegrid"] = {
                "population": "P5_fill_as_zero_wholegrid",
                "n": int(mask_arr.size),
                "n_fill_as_zero": int((~present).sum()),
                "n_zero": int((fill_as_zero_vals == 0.0).sum()),
                "minimum": "0",
                "minimum_float": 0.0,
                "maximum_float": float(fill_as_zero_vals.max()) if fill_as_zero_vals.size else None,
                "mean_float": float(fill_as_zero_vals.mean()) if fill_as_zero_vals.size else None,
            }
            if qname == "power":
                cross: dict[str, int] = {}
                zero_present = present & (decoded_f == 0.0)
                for mk in np.unique(mask_arr):
                    for dk in np.unique(dqf_arr):
                        cross[f"mask{int(mk)}_dqf{int(dk)}"] = int((zero_present & (mask_arr == mk) & (dqf_arr == dk)).sum())
                q_entry["power_zero_present_by_mask_dqf"] = {k: v for k, v in cross.items() if v}
                q_entry["power_present_anywhere_n"] = int(present.sum())
                q_entry["power_present_zero_n"] = int(zero_present.sum())
            per_q[qname] = q_entry
        result["quantities"] = per_q
    return result


def prod_capture(path: Path) -> dict[str, Any]:
    from ingest.fire.pipeline import audit_path, build_scan_summary
    from ingest.fire.policies import load_contract
    from ingest.fire.verification import check_observation_consistency

    contract = load_contract()
    outcome = audit_path(path, source_url=path.resolve().as_uri(), contract=contract, git_revision="investigation")
    summary = build_scan_summary(outcome, contract)
    without_min = check_observation_consistency(outcome.observation, contract, check_stats=("mean", "maximum"))
    summary["withoutMinimum"] = {
        name: {"status": r.status, "reduction": r.reduction, "checkedStats": list(r.checked_stats)}
        for name, r in without_min.items()
    }
    # standard_deviation reported scalars (not in contract) + exact recomputed std for P0.
    obs = outcome.observation
    std_entry: dict[str, Any] = {}
    for qname, (_, suffix) in QUANTITIES.items():
        vals = [v.decoded for v in obs.eligible_values(qname, contract.policy.quantities[qname].eligible_mask,
                                                        contract.policy.quantities[qname].eligible_dqf)
                if v.decoded is not None]
        entry: dict[str, Any] = {}
        if vals:
            mean = sum(vals, Fraction(0)) / len(vals)
            var = sum(((v - mean) ** 2 for v in vals), Fraction(0)) / len(vals)
            entry["recomputed_variance_exact"] = frac_str(var)
            entry["recomputed_std_float"] = float(var) ** 0.5 if var >= 0 else None
        with h5py.File(path, "r") as f:
            key = f"standard_deviation_fire_{suffix}"
            if key in f:
                entry["reported_std_raw_float"] = float(np.asarray(f[key][()]).reshape(-1)[0])
                entry["reported_std_attrs"] = {k: jsonable(f[key].attrs[k]) for k in f[key].attrs}
        std_entry[qname] = entry
    summary["standardDeviation"] = std_entry
    return summary


def independent_capture(path: Path) -> dict[str, Any]:
    from research.independent import inspect

    res = inspect(path)
    return jsonable(res)


def sample_file(path: Path) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "file": str(path),
        "name": path.name,
        "sha256": sha256_file(path),
        "size": path.stat().st_size,
    }
    entry["prod"] = prod_capture(path)
    entry["independent"] = independent_capture(path)
    entry["populations"] = populations(path)
    # Cross-reader agreement checks (P0 min/count scalars only; full tables in populations).
    checks: dict[str, Any] = {}
    indep = entry["independent"]["quantities"]
    for qname in QUANTITIES:
        prod_q = entry["prod"]["quantities"][qname]
        ind_q = indep[qname]
        checks[qname] = {
            "prod_recomputed_count": prod_q["recomputed"]["count"],
            "indep_count": ind_q["count"],
            "counts_agree": prod_q["recomputed"]["count"] == ind_q["count"],
            "prod_recomputed_minimum": prod_q["recomputed"]["minimum"],
            "indep_minimum": frac_str(ind_q["minimum"]) if ind_q.get("minimum") is not None else None,
            "prod_reported_count": prod_q["reported"]["count"],
            "indep_reported_count": ind_q["reported_count"],
            "reported_counts_agree": prod_q["reported"]["count"] == ind_q["reported_count"],
        }
    entry["reader_agreement"] = checks
    return entry


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    paths = [Path(p) for p in sys.argv[2:]]
    if cmd == "dump":
        for p in paths:
            print(json.dumps(dump_file(p), indent=1, default=str))
    elif cmd == "prepass":
        files: list[Path] = []
        for p in paths:
            files.extend(sorted(p.glob("*.nc")) if p.is_dir() else [p])
        for p in files:
            try:
                print(json.dumps(scalar_prepass_file(p)))
            except Exception as exc:  # noqa: BLE001
                print(json.dumps({"name": p.name, "error": str(exc)}))
            sys.stdout.flush()
    elif cmd == "sample":
        for p in paths:
            print(json.dumps(sample_file(p), indent=1, default=str))
            sys.stdout.flush()
    else:
        print(f"unknown subcommand {cmd}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
