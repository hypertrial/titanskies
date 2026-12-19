"""Record in-file valid_range attrs (pixel + summary + outlier vars) for one
S3 file per satellite x era group in s3_files/. Output file_validranges.json."""
import glob, json
from pathlib import Path
import netCDF4

HERE = Path(__file__).resolve().parent
rows = []
seen = set()
for p in sorted(glob.glob(str(HERE/"s3_files"/"*.nc"))):
    name = Path(p).name
    sat = [s for s in ["G16","G17","G18","G19"] if "_"+s+"_" in name][0]
    era = "2021-24" if any(x in name for x in ["s2021","s2022","s2023","s2024240"]) else "2025+"
    key = (sat, era)
    if key in seen: continue
    seen.add(key)
    with netCDF4.Dataset(p) as ds:
        def vr(v):
            return [float(x) for x in ds.variables[v].getncattr("valid_range")] if "valid_range" in ds.variables[v].ncattrs() else None
        r = {"file": name, "sat": sat, "era_group": era}
        for v in ["Temp","Area","Power","minimum_fire_temperature","minimum_fire_area","minimum_fire_radiative_power",
                  "fire_temperature_outlier_pixel_count","fire_area_outlier_pixel_count","fire_radiative_power_outlier_pixel_count"]:
            r[v+"_valid_range"] = vr(v)
            r[v+"_units"] = str(ds.variables[v].getncattr("units")) if "units" in ds.variables[v].ncattrs() else None
        rows.append(r)
(HERE/"file_validranges.json").write_text(json.dumps(rows, indent=1))
for r in rows: print(json.dumps(r))
print("wrote file_validranges.json", len(rows))
