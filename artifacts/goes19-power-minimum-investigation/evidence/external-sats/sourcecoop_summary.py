"""Read-only tabulation of GOES-18 FDCC per-scan summary series from Source.coop Icechunk/Zarr.
Writes JSON summary to stdout-adjacent file given as argv[1]. No pixel data read (1-D vars only).
Libraries zarr/icechunk/xarray installed into repo .venv via `uv pip install` (recorded in output).
"""
import icechunk, xarray as xr, json, sys, hashlib
from pathlib import Path
import numpy as np

COLLECTION_URL = "https://data.source.coop/mmidzik/goes-fdc/goes-18-fdcc/collection.json"
STORE_URL = "https://data.source.coop/mmidzik/goes-fdc/goes-18-fdcc/icechunk"
NOAA = "https://noaa-goes18.s3.amazonaws.com/"

def stats_for(ds, qname, suffix, count_name):
    mn = np.asarray(ds[f"minimum_fire_{suffix}"].values)
    mean = np.asarray(ds[f"mean_fire_{suffix}"].values)
    mx = np.asarray(ds[f"maximum_fire_{suffix}"].values)
    std = np.asarray(ds[f"standard_deviation_fire_{suffix}"].values)
    cnt = np.asarray(ds[count_name].values, dtype=float)
    times = np.asarray(ds["time"].values)
    # finite mask
    def fin(a): return np.isfinite(a)
    nonempty = fin(cnt) & (cnt > 0)
    nz = fin(mn) & (mn != 0.0)
    nz_nonempty = nz & nonempty
    idx = np.where(nz_nonempty)[0]
    examples = []
    for i in idx[:20]:
        examples.append({"index": int(i), "time": str(times[i]), "minimum": float(mn[i]),
                         "mean": float(mean[i]), "maximum": float(mx[i]), "std": float(std[i]), "count": float(cnt[i])})
    # distinct minimum values among nonempty (float32 exact repr)
    uniq, cnts = np.unique(mn[nonempty & fin(mn)], return_counts=True) if (nonempty & fin(mn)).any() else (np.array([]), np.array([]))
    top = sorted(zip([float(x) for x in uniq], [int(c) for c in cnts]), key=lambda t: -t[1])[:10]
    var_attrs = {}
    for stat in ("minimum","mean","maximum","standard_deviation"):
        v = ds[f"{stat}_fire_{suffix}"]
        var_attrs[stat] = {"dtype": str(v.dtype), "attrs": {k: (v.attrs[k].tolist() if hasattr(v.attrs[k], "tolist") else v.attrs[k]) for k in v.attrs if k != "cell_methods"},
                           "cell_methods": v.attrs.get("cell_methods","")}
    neg_idx = np.where(fin(mn) & (mn < 0))[0]
    neg_examples = [{"index": int(i), "time": str(times[i]), "minimum": float(mn[i]),
                     "mean": float(mean[i]), "maximum": float(mx[i]), "count": float(cnt[i])} for i in neg_idx[:20]]
    return {
        "quantity": qname, "suffix": suffix, "count_var": count_name,
        "n_minimum_negative_finite": int(len(neg_idx)), "negative_minimum_examples": neg_examples,
        "n_scans": int(len(mn)),
        "n_finite_minimum": int(fin(mn).sum()), "n_nan_minimum": int((~fin(mn)).sum()),
        "n_minimum_eq_0": int((fin(mn) & (mn == 0.0)).sum()),
        "n_minimum_nonzero_finite": int(nz.sum()),
        "n_nonempty_count_gt0": int(nonempty.sum()),
        "n_nonempty_and_min_eq_0": int((nonempty & fin(mn) & (mn == 0.0)).sum()),
        "n_nonempty_and_min_nonzero": int(nz_nonempty.sum()),
        "n_empty_count_eq0": int((fin(cnt) & (cnt == 0)).sum()),
        "minimum_value_overall_finite": float(np.nanmin(mn)) if fin(mn).any() else None,
        "maximum_of_minimum_series": float(np.nanmax(mn)) if fin(mn).any() else None,
        "most_common_minima_among_nonempty": [{"value": v, "n": c} for v, c in top],
        "nonzero_minimum_examples_nonempty": examples,
        "var_attrs": var_attrs,
    }

def main():
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sourcecoop-summary.json")
    config = icechunk.RepositoryConfig.default()
    config.set_virtual_chunk_container(icechunk.VirtualChunkContainer(NOAA, icechunk.http_store()))
    creds = icechunk.containers_credentials({NOAA: icechunk.Credentials.HttpAccess()})
    repo = icechunk.Repository.open(icechunk.http_storage(STORE_URL), config=config, authorize_virtual_chunk_access=creds)
    sess = repo.readonly_session(branch="main")
    ds = xr.open_zarr(sess.store, consolidated=False, decode_coords="all")
    times = np.asarray(ds["time"].values)
    coll = json.loads(Path(__file__).with_name("sourcecoop-collection.json").read_text()) if Path(__file__).with_name("sourcecoop-collection.json").exists() else {}
    quant = [
        ("temperature", "temperature", "total_number_of_pixels_with_fire_temperature"),
        ("area", "area", "total_number_of_pixels_with_fire_area"),
        ("power", "radiative_power", "total_number_of_pixels_with_fire_radiative_power"),
    ]
    result = {
        "source_collection_url": COLLECTION_URL, "store_url": STORE_URL, "noaa_virtual_prefix": NOAA,
        "collection_id": coll.get("id"), "collection_title": coll.get("title"),
        "collection_temporal_extent": coll.get("extent", {}).get("temporal"),
        "n_time_steps": int(len(times)),
        "time_first": str(times[0]) if len(times) else None, "time_last": str(times[-1]) if len(times) else None,
        "dimensions": {k: int(v) for k, v in ds.sizes.items()},
        "quantities": [stats_for(ds, q, s, c) for q, s, c in quant],
        "libs": {},
        "notes": "1-D per-scan summary vars only; no pixel (time,y,x) reads. mask_and_scale default (summary vars are float32, no scale_factor in attrs). Branch main.",
    }
    try:
        import zarr, xarray
        result["libs"] = {"zarr": zarr.__version__, "xarray": xarray.__version__, "icechunk": getattr(icechunk, "__version__", "unknown"),
                          "install": "uv pip install --python .venv/bin/python 'zarr>=3' icechunk xarray  (repo .venv only)"}
    except Exception as e:
        result["libs"] = {"error": str(e)}
    out_path.write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k != "quantities"}, indent=1))
    for q in result["quantities"]:
        print(q["quantity"], "n=", q["n_scans"], "nonempty=", q["n_nonempty_count_gt0"],
              "min==0&nonempty=", q["n_nonempty_and_min_eq_0"], "min!=0&nonempty=", q["n_nonempty_and_min_nonzero"],
              "min==0_all=", q["n_minimum_eq_0"], "nan_min=", q["n_nan_minimum"], "top=", q["most_common_minima_among_nonempty"][:3])
    print("wrote", out_path, out_path.stat().st_size)

if __name__ == "__main__":
    main()
