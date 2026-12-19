"""Volume lane quantification: attrs by era, unit-trap area integration,
era-series corruption over local 672-file cache, pandas/xarray/numpy demo.
READ-ONLY re production. Writes volume_quant.json next to this script.
Run: scripts/run_python.sh artifacts/findings-impact/evidence/volume/volume_quant.py
"""
import glob, json, math, re
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
import netCDF4, numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OUT = HERE / "volume_quant.json"
FILES = sorted(glob.glob(str(ROOT / ".cache/rrqpe-audit/files/*.nc")))

def parse(fname):
    m = re.search(r'_G(\d+)_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})', fname)
    if not m: return None
    return datetime(int(m.group(2)),1,1,tzinfo=timezone.utc)+timedelta(days=int(m.group(3))-1,hours=int(m.group(4)),minutes=int(m.group(5)),seconds=int(m.group(6)))

def scalar_raw(ds, n):
    v = ds.variables[n]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])

def cls(x):
    return "nan" if math.isnan(x) else ("fill-999" if x == -999.0 else "numeric")

def attrs_of(v):
    out = {}
    for a in v.ncattrs():
        val = v.getncattr(a)
        if isinstance(val, (np.floating, np.integer)): val = float(val)
        elif isinstance(val, np.ndarray): val = [float(z) for z in val]
        out[a] = val
    return out

# ---------- 1. Era scan (all 672) ----------
scan = []
for f in FILES:
    dt = parse(Path(f).name)
    with netCDF4.Dataset(f) as ds:
        vol = scalar_raw(ds, "total_rain_volume")
    scan.append({"file": Path(f).name, "sensing": dt.isoformat() if dt else None, "cls": cls(vol), "vol": None if math.isnan(vol) else vol})
scan.sort(key=lambda r: r["sensing"] or "")
era = {}
for k in ("numeric","fill-999","nan"):
    rows = [r for r in scan if r["cls"] == k]
    era[k] = {"n": len(rows), "first": rows[0]["sensing"] if rows else None, "last": rows[-1]["sensing"] if rows else None}
by_year = Counter(f'{r["sensing"][:4]}:{r["cls"]}' for r in scan)
by_month = Counter(f'{r["sensing"][:7]}:{r["cls"]}' for r in scan)

# duration-weighted shares at 10-min cadence over concatenated 2025-01-01..2026-10-15 record
# era boundaries from premise (DO.15 2025-05-21, flip 2026-07-09)
def days(a,b): return (b-a).total_seconds()/86400
t0 = datetime(2025,1,1,tzinfo=timezone.utc); t1 = datetime(2025,5,21,17,31,tzinfo=timezone.utc)
t2 = datetime(2026,7,9,15,50,tzinfo=timezone.utc); t3 = datetime(2026,10,16,tzinfo=timezone.utc)
span = days(t0,t3)
duration_shares = {"numeric_to_DO15": days(t0,t1)/span, "fill-999": days(t1,t2)/span, "nan_after_flip": days(t2,t3)/span}

# ---------- 2. Attrs by era (first file of each class) ----------
attr_rows = {}
for k in ("numeric","fill-999","nan"):
    r = next(r for r in scan if r["cls"] == k)
    with netCDF4.Dataset(str(ROOT/".cache/rrqpe-audit/files"/r["file"])) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        attr_rows[k] = {"file": r["file"], "sensing": r["sensing"],
            "total_rain_volume_value": r["vol"],  # None encodes stored NaN in scan
            "total_rain_volume_attrs": attrs_of(ds.variables["total_rain_volume"]),
            "accounted_rainfall_rate_attrs": attrs_of(ds.variables["accounted_rainfall_rate"]),
            "accounted_rainfall_rate_value": scalar_raw(ds,"accounted_rainfall_rate"),
            "accounted_rainfall_rate_bounds": [float(z) for z in np.asarray(ds.variables["accounted_rainfall_rate_bounds"][...]).reshape(-1)],
            "mean_rainfall_rate_attrs": attrs_of(ds.variables["mean_rainfall_rate"]),
            "minimum_rainfall_rate_attrs": attrs_of(ds.variables["minimum_rainfall_rate"]),
            "spatial_resolution_global": str(ds.getncattr("spatial_resolution")) if "spatial_resolution" in ds.ncattrs() else None}

# ---------- 3. Unit trap: one numeric file, area-integrated vs stored ----------
# Spherical-earth fixed-grid ray intersection (stated approximation).
# Validation: north-edge-centre lat and equator-edge-centre lon vs file extent attrs.
Re_km = 6378.137; H_km = 35786.023; D_km = Re_km + H_km
def latlon_sph(xang, yang, lon0_deg):
    lon0 = math.radians(lon0_deg)
    ex, ey = math.cos(lon0), math.sin(lon0)
    # mode0 rotation composition (signs irrelevant to area magnitude)
    ux = -np.cos(xang)*np.cos(yang)*ex - np.sin(xang)*np.cos(yang)*math.sin(lon0)
    uy = -np.cos(xang)*np.cos(yang)*ey + np.sin(xang)*np.cos(yang)*math.cos(lon0)
    uz = np.cos(xang)*np.sin(yang)
    Sx, Sy = D_km*ex, D_km*ey
    b = Sx*ux + Sy*uy
    c = Sx*Sx + Sy*Sy - Re_km*Re_km
    disc = np.maximum(b*b - c, 0.0)
    t = -b - np.sqrt(disc)
    Px, Py, Pz = Sx + t*ux, Sy + t*uy, t*uz
    lat = np.rad2deg(np.arcsin(np.clip(Pz/Re_km, -1, 1)))
    lon = np.rad2deg(np.arctan2(Py, Px))
    return lat, lon

unit_rows = []
numeric_files = [r for r in scan if r["cls"] == "numeric"]
picks = [numeric_files[0], numeric_files[len(numeric_files)//2], numeric_files[-1]]
for r in picks:
    f = str(ROOT/".cache/rrqpe-audit/files"/r["file"])
    with netCDF4.Dataset(f) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        dn = np.asarray(ds.variables["RRQPE"][...])
        dqf = np.asarray(ds.variables["DQF"][...])
        scale = float(ds.variables["RRQPE"].getncattr("scale_factor"))
        xb = [float(z) for z in np.asarray(ds.variables["x_image_bounds"][...]).reshape(-1)]
        yb = [float(z) for z in np.asarray(ds.variables["y_image_bounds"][...]).reshape(-1)]
        lon0 = float(ds.variables["goes_imager_projection"].getncattr("longitude_of_projection_origin"))
        ext = ds.variables["geospatial_lat_lon_extent"]
        extent = {a: float(ext.getncattr(a)) for a in ext.ncattrs() if a.startswith("geospatial_") and ("latitude" in a or "longitude" in a)}
    ny, nx = dn.shape
    stepx = abs(xb[1]-xb[0])/nx; stepy = abs(yb[1]-yb[0])/ny
    xcent = xb[0] + (np.arange(nx)+0.5)*stepx if xb[1] > xb[0] else xb[0] - (np.arange(nx)+0.5)*stepx
    # y row 0 = northmost per y_image_bounds [max,min] in files
    ycent = yb[0] - (np.arange(ny)+0.5)*stepy if yb[0] > yb[1] else yb[0] + (np.arange(ny)+0.5)*stepy
    # validation points
    latN, lonN = latlon_sph(np.array([0.0]), np.array([ycent[0]]), lon0)
    latE, lonE = latlon_sph(np.array([xcent[-1]]), np.array([0.0]), lon0)
    validation = {"north_edge_centre_lat_computed": float(latN[0]), "file_northbound_lat": extent.get("geospatial_northbound_latitude"),
                  "equator_east_edge_lon_computed": float(lonE[0]), "file_eastbound_lon": extent.get("geospatial_eastbound_longitude"),
                  "lon0": lon0, "step_rad": float(stepx)}
    mask = (dqf == 0) & (dn >= 656) & (dn != 65535)
    rows_i, cols_j = np.nonzero(mask)
    rates = dn[mask].astype(np.float64) * scale
    xang = xcent[cols_j]; yang = ycent[rows_i]
    # pixel area via centre finite differences (corners at +-step/2)
    def ll(dx, dy):
        return latlon_sph(xang+dx, yang+dy, lon0)
    lat_c, lon_c = ll(0.0, 0.0)
    lat_xp, lon_xp = ll(stepx/2, 0.0); lat_xm, lon_xm = ll(-stepx/2, 0.0)
    lat_yp, lon_yp = ll(0.0, stepy/2); lat_ym, lon_ym = ll(0.0, -stepy/2)
    dlat_dx = np.deg2rad(lat_xp-lat_xm); dlon_dx = np.deg2rad(lon_xp-lon_xm)
    dlat_dy = np.deg2rad(lat_yp-lat_ym); dlon_dy = np.deg2rad(lon_yp-lon_ym)
    coslat = np.cos(np.deg2rad(lat_c))
    det = np.abs((dlon_dx*coslat)*dlat_dy - (dlon_dy*coslat)*dlat_dx)
    area_km2 = Re_km*Re_km*det
    stored = float(r["vol"])
    sum_rates = float(rates.sum())
    integrated = float(np.sum(rates*area_km2))          # mm/h * km2  == 1000 m3/h per unit
    integrated_nominal4 = float(np.sum(rates*4.0))
    unit_rows.append({"file": r["file"], "sensing": r["sensing"], "stored_total_rain_volume": stored,
        "recomputed_sum_rates_DQF0_DN>=656": sum_rates, "rel_diff_stored_vs_recomputed": abs(stored-sum_rates)/sum_rates,
        "n_rain_pixels": int(mask.sum()), "mean_rate_mm_h": float(rates.mean()),
        "pixel_area_km2_rain_weighted_mean": float(np.sum(rates*area_km2)/np.sum(rates)),
        "pixel_area_km2_min_max_rain": [float(area_km2.min()), float(area_km2.max())],
        "pixel_area_km2_median_rain": float(np.median(area_km2)),
        "area_integrated_mm_km2_h": integrated, "area_integrated_nominal4km2_mm_km2_h": integrated_nominal4,
        "ratio_integrated_to_stored": integrated/stored,
        "ratio_nominal4_to_stored": integrated_nominal4/stored,
        "true_volume_m3_h": integrated*1000.0,
        "stored_read_as_m3_h_overstatement_factor_vs_nominal": (integrated_nominal4*1000.0)/stored,
        "validation": validation})

# ---------- 4. Synthetic era demo: pandas / xarray / numpy behaviours ----------
import pandas as pd, xarray as xr
# synthetic: 6 numeric ~2e6, 6 fill -999, 6 NaN (as stored raw floats)
syn_raw = [2.0e6, 2.1e6, 1.9e6, 2.0e6, 2.2e6, 1.8e6] + [-999.0]*6 + [float("nan")]*6
syn_masked = [v if not (v == -999.0) else float("nan") for v in syn_raw]  # xarray decode_cf with _FillValue=-999
s = pd.Series(syn_raw); sm = pd.Series(syn_masked)
da_raw = xr.DataArray(syn_raw); da_masked = xr.DataArray(syn_masked)
def fnum(v):
    try: return float(v)
    except Exception: return None
demo = {
 "synthetic_n": len(syn_raw),
 "pandas_raw_-999_as_number": {"sum": fnum(s.sum()), "mean": fnum(s.mean()), "count": int(s.count())},
 "pandas_xarray_masked_-999_to_NaN": {"sum": fnum(sm.sum()), "mean": fnum(sm.mean()), "count": int(sm.count())},
 "numpy_raw": {"sum": fnum(np.sum(syn_raw)), "mean": fnum(np.mean(syn_raw))},
 "numpy_masked": {"sum": fnum(np.nansum(syn_masked)), "mean": fnum(np.nanmean(syn_masked))},
 "numpy_no_skipna_masked": {"sum": fnum(np.sum(syn_masked)), "mean": fnum(np.mean(syn_masked))},
 "xarray_raw_skipna_default": {"sum": fnum(da_raw.sum()), "mean": fnum(da_raw.mean())},
 "xarray_masked_skipna_default": {"sum": fnum(da_masked.sum()), "mean": fnum(da_masked.mean())},
 "xarray_masked_skipna_false": {"sum": fnum(da_masked.sum(skipna=False)), "mean": fnum(da_masked.mean(skipna=False))},
}
# expected numeric-only truth
num = syn_raw[:6]
demo["numeric_only_truth"] = {"sum": sum(num), "mean": sum(num)/len(num)}
demo["fill_effect_raw_sum_offset"] = demo["pandas_raw_-999_as_number"]["sum"] - sum(num)  # -5994 + (NaN skipped by pandas)
demo["fill_effect_note"] = "pandas sum/mean skip NaN by default, so NaN era drops out silently; -999 enters arithmetic when unmasked."

# ---------- 5. Real local-sample naive series stats ----------
vals_raw = [r["vol"] if r["vol"] is not None else float("nan") for r in scan]
vals_masked = [float("nan") if (v is None or v == -999.0) else v for v in vals_raw]
real = pd.Series(vals_raw, index=[r["sensing"] for r in scan])
real_m = pd.Series(vals_masked, index=[r["sensing"] for r in scan])
real_stats = {
 "n_total_local672": len(scan),
 "class_counts": dict(era),
 "pct_by_cache_count": {k: era[k]["n"]/len(scan) for k in era},
 "duration_weighted_pct_2025-01-01_to_2026-10-15_at_10min": duration_shares,
 "by_year_class": {k: v for k, v in sorted(by_year.items())},
 "naive_raw_pandas_sum_mean_count": {"sum": fnum(real.sum()), "mean": fnum(real.mean()), "count": int(real.count())},
 "naive_masked_pandas_sum_mean_count": {"sum": fnum(real_m.sum()), "mean": fnum(real_m.mean()), "count": int(real_m.count())},
 "numeric_only_mean": float(np.mean([r["vol"] for r in scan if r["cls"]=="numeric"])),
}
# 2025 calendar naive effect: raw mean over 2025 cached files vs numeric-only mean
v2025 = [r for r in scan if r["sensing"].startswith("2025")]
raw2025 = pd.Series([r["vol"] if r["vol"] is not None else float("nan") for r in v2025])
real_stats["calendar2025_cache"] = {"n": len(v2025), "classes": dict(Counter(r["cls"] for r in v2025)),
    "raw_pandas_mean_incl_-999": fnum(raw2025.mean()), "numeric_only_mean": float(np.mean([r["vol"] for r in v2025 if r["cls"]=="numeric"]))}

# ---------- 6. xarray decode behaviour on real era files ----------
xarray_check = {}
for k in ("numeric","fill-999","nan"):
    f = str(ROOT/".cache/rrqpe-audit/files"/attr_rows[k]["file"])
    with xr.open_dataset(f, decode_cf=True) as ds:
        v_cf = float(ds["total_rain_volume"].values)
    with xr.open_dataset(f, decode_cf=False) as ds:
        v_raw = float(ds["total_rain_volume"].values)
    xarray_check[k] = {"file": attr_rows[k]["file"],
        "xarray_decode_cf_True": None if math.isnan(v_cf) else v_cf,
        "xarray_decode_cf_False_raw": None if math.isnan(v_raw) else v_raw}

result = {"era_scan_672": era, "by_year": dict(sorted(by_year.items())), "by_month": dict(sorted(by_month.items())),
          "attrs_by_era": attr_rows, "unit_trap": unit_rows, "synthetic_demo": demo, "real_local_series": real_stats,
          "xarray_decode_check": xarray_check}
OUT.write_text(json.dumps(result, indent=1, default=str))
print(json.dumps({"era": era, "duration_shares": duration_shares}, indent=1))
for u in unit_rows:
    print(u["file"][:60], "stored", u["stored_total_rain_volume"], "integrated/stored", round(u["ratio_integrated_to_stored"],3),
          "rainwtd area", round(u["pixel_area_km2_rain_weighted_mean"],3), "validation", u["validation"])
print(json.dumps(demo, indent=1))
print("wrote", OUT)
