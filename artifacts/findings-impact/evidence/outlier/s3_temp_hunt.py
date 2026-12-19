"""Temperature-outlier nonzero hunt via public S3 (anonymous ListObjectsV2 +
whole-file GET of small FDCC CONUS files). Strata span G19 current/pre-DO.15,
G18 current/pre, G16 2021-2023, peak-fire season hours. Budget: abort downloads
at >38MB total Content-Length. Per file: outlier scalars + contract decoded
temp max / counts outside [600,1200] (high-dynamic-range check) + area/power
scalars. Files saved under s3_files/ for power_confirm reuse.
Output s3_temp_hunt.json."""
import json, math, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
import netCDF4, numpy as np

HERE = Path(__file__).resolve().parent
DL = HERE/"s3_files"; DL.mkdir(exist_ok=True)
BUDGET = 38_000_000
STRATA = [
    ("G19_current_2026peak", "noaa-goes19", "ABI-L2-FDCC/2026/250/19/"),
    ("G19_current_2026dec",  "noaa-goes19", "ABI-L2-FDCC/2026/353/18/"),
    ("G19_pre_2024peak",     "noaa-goes19", "ABI-L2-FDCC/2024/240/19/"),
    ("G19_pre_2025mar",      "noaa-goes19", "ABI-L2-FDCC/2025/060/19/"),
    ("G19_pre_2025may20",    "noaa-goes19", "ABI-L2-FDCC/2025/140/18/"),
    ("G18_current_2026peak", "noaa-goes18", "ABI-L2-FDCC/2026/250/19/"),
    ("G18_pre_2024peak",     "noaa-goes18", "ABI-L2-FDCC/2024/240/19/"),
    ("G18_pre_2025apr",      "noaa-goes18", "ABI-L2-FDCC/2025/100/19/"),
    ("G16_2022peak",         "noaa-goes16", "ABI-L2-FDCC/2022/240/19/"),
    ("G16_2021peak",         "noaa-goes16", "ABI-L2-FDCC/2021/200/19/"),
    ("G16_2023apr",          "noaa-goes16", "ABI-L2-FDCC/2023/100/21/"),
    ("G19_post_2025peak",    "noaa-goes19", "ABI-L2-FDCC/2025/240/19/"),
    ("G18_post_2025peak",    "noaa-goes18", "ABI-L2-FDCC/2025/240/19/"),
    ("G17_2023peak",         "noaa-goes17", "ABI-L2-FDCC/2023/240/19/"),
    ("G17_2022peak",         "noaa-goes17", "ABI-L2-FDCC/2022/200/19/"),
]
NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"

def list_keys(bucket, prefix):
    keys, tok = [], None
    while True:
        q = {"list-type": "2", "prefix": prefix}
        if tok: q["continuation-token"] = tok
        url = f"https://{bucket}.s3.amazonaws.com/?" + urllib.parse.urlencode(q)
        with urllib.request.urlopen(url, timeout=60) as r:
            root = ET.fromstring(r.read())
        for c in root.findall(f"{NS}Contents"):
            k = c.findtext(f"{NS}Key"); s = int(c.findtext(f"{NS}Size") or 0)
            if k.endswith(".nc"): keys.append((k, s))
        if root.findtext(f"{NS}IsTruncated") == "true":
            tok = root.findtext(f"{NS}NextContinuationToken")
        else:
            break
    return sorted(keys)

def scalar(ds, n):
    v = ds.variables[n]; v.set_auto_maskandscale(False)
    return float(np.asarray(v[...]).reshape(-1)[0])

def analyze(path):
    with netCDF4.Dataset(path) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        r = {}
        for q, vn in [("temperature","fire_temperature_outlier_pixel_count"),("area","fire_area_outlier_pixel_count"),("power","fire_radiative_power_outlier_pixel_count")]:
            r[q+"_outlier"] = int(scalar(ds, vn))
        for q, vn in [("temperature","total_number_of_pixels_with_fire_temperature"),("area","total_number_of_pixels_with_fire_area"),("power","total_number_of_pixels_with_fire_radiative_power")]:
            r[q+"_count"] = int(scalar(ds, vn))
        r["temp_max_stored"] = scalar(ds, "maximum_fire_temperature")
        r["temp_min_stored"] = scalar(ds, "minimum_fire_temperature")
        r["area_min_stored"] = scalar(ds, "minimum_fire_area")
        # contract decoded temps
        mask = np.asarray(ds.variables["Mask"][...]).astype(int)
        dqf = np.asarray(ds.variables["DQF"][...]).astype(int)
        sel = np.isin(mask, [10,30]) & (dqf==0)
        dn = np.asarray(ds.variables["Temp"][...]).astype(int)[sel]
        dn = dn[(dn>=0)&(dn<=65530)]
        if len(dn):
            sc = float(np.float32(ds.variables["Temp"].getncattr("scale_factor"))); off = float(np.float32(ds.variables["Temp"].getncattr("add_offset")))
            dec = dn.astype(np.float64)*sc+off
            r["temp_contract_n"] = int(len(dec)); r["temp_contract_max_decoded"] = float(dec.max()); r["temp_contract_min_decoded"] = float(dec.min())
            r["temp_contract_n_below600"] = int(np.count_nonzero(dec<600)); r["temp_contract_n_above1200"] = int(np.count_nonzero(dec>1200))
        else:
            r["temp_contract_n"] = 0
        return r

def main():
    total_bytes = 0
    rows, attempts = [], []
    for label, bucket, prefix in STRATA:
        try:
            keys = list_keys(bucket, prefix)
        except Exception as e:
            attempts.append({"stratum": label, "prefix": prefix, "error": f"{type(e).__name__}: {e}"})
            print("LIST FAIL", label, e, flush=True); continue
        attempts.append({"stratum": label, "prefix": prefix, "n_keys": len(keys)})
        if not keys: continue
        picks = [keys[i] for i in sorted({0, len(keys)//2, len(keys)-1})]
        for key, size in picks:
            if total_bytes + size > BUDGET:
                attempts.append({"stratum": label, "skip_budget": key}); continue
            url = f"https://{bucket}.s3.amazonaws.com/" + urllib.parse.quote(key)
            dest = DL/Path(key).name
            try:
                if dest.exists() and dest.stat().st_size == size:
                    data = dest.read_bytes(); fetched = 0  # reuse prior run, no new bytes
                else:
                    with urllib.request.urlopen(url, timeout=120) as r:
                        data = r.read()
                    fetched = len(data); total_bytes += fetched
                    dest.write_bytes(data)
                row = {"stratum": label, "bucket": bucket, "key": key, "size": size, "bytes_fetched": fetched, "path": str(dest)}
                try:
                    row.update(analyze(str(dest)))
                except Exception as e:
                    row["analyze_error"] = f"{type(e).__name__}: {e}"
                rows.append(row)
                print(label, Path(key).name, "tout=", row.get("temperature_outlier"), "tmaxdec=", row.get("temp_contract_max_decoded"), "n>1200=", row.get("temp_contract_n_above1200"), "bytes_total=", total_bytes, flush=True)
            except Exception as e:
                attempts.append({"stratum": label, "download_error": key, "error": f"{type(e).__name__}: {e}"})
                print("DL FAIL", label, key, e, flush=True)
    out = {"downloaded_bytes_total": total_bytes, "budget": BUDGET, "attempts": attempts, "rows": rows,
           "temp_outlier_nonzero": [r["key"] for r in rows if r.get("temperature_outlier") not in (0, None)],
           "n_files": len(rows)}
    (HERE/"s3_temp_hunt.json").write_text(json.dumps(out, indent=1))
    print("DONE files=", len(rows), "bytes=", total_bytes, "temp_nonzero=", out["temp_outlier_nonzero"])

if __name__ == "__main__":
    main()
