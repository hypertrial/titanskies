from pathlib import Path
import sys, os, subprocess
import numpy as np, pandas as pd, netCDF4 as nc

root = Path(__file__).resolve().parents[2]
model = root / "baker-rerun/model"
out = Path(__file__).resolve().parent
sys.path.insert(0, str(model))
os.chdir(model)
from prepare import land, cells

areas = (
    pd.read_csv("../forcingstudy/cells.csv")
    .drop_duplicates(["row_y_zero_based", "column_x_zero_based"])
    .set_index(["row_y_zero_based", "column_x_zero_based"])
    .loc[cells]
    .area_m2.values
)
cases = {}
s = land("2025010618")
fs = []
for t in ["2025010619", "2025010620", "2025010621", "2025010622", "2025010623", "2025010700"]:
    z = land(t)
    with nc.Dataset("../../baker-followup/baker_nwm/raw/" + t[:8] + "-" + t[8:] + ".nc") as f:
        fs.append([[r["snow"], r["rain"], float(f["T2D"][0, y, x])] for r, (y, x) in zip(z, cells)])
cases["jan"] = (s, fs)
for case, base, current, forcing in [
    (
        "mar",
        root / "snow-audit/national/raw/conus/2025031423_land_tm00.nc",
        root / "snow-audit/national/raw/conus/2025031500_land_tm00.nc",
        root / "snow-audit/national/raw/conus/2025031500_forcing_tm00.nc",
    ),
    (
        "dec",
        model / "cycles/2025121023_land_tm00.nc",
        model / "cycles/2025121100_land_tm00.nc",
        model / "cycles/2025121100_forcing_tm00.nc",
    ),
]:
    with nc.Dataset(base) as b, nc.Dataset(current) as c, nc.Dataset(forcing) as f:
        states = [
            dict(
                swe=float(b["SNEQV"][0, y, x]),
                depth=float(b["SNOWH"][0, y, x]),
                liq=list(b["SNLIQ"][0, y, :, x].astype(float)),
                temp=float(b["SNOWT_AVG"][0, y, x]),
            )
            for y, x in cells
        ]
        fl = [[[float(c["QSNOW"][0, y, x]), float(c["QRAIN"][0, y, x]), float(f["T2D"][0, y, x])] for y, x in cells]]
    cases[case] = (states, fl)
rows = []
for cap in [5000, 5005, 5010, 5050, 5100]:
    src = (model / "experiment.f90").read_text().replace("p%swe_limit=5000.", f"p%swe_limit={cap}.")
    f = out / f"experiment_{cap}.f90"
    f.write_text(src)
    fc = os.environ.get("FC", "gfortran")
    subprocess.run([str(fc), "-ffree-line-length-none", "-O2", "-I", str(model), "-c", str(f), "-o", str(out / f"exp_{cap}.o")], check=True)
    subprocess.run(
        ([os.environ.get("CC", "clang")] if os.environ.get("FC_LIB_DIR") else [fc])
        + [str(model / "driver.o"), str(model / "groundwater.o"), str(model / "physics.o"), str(out / f"exp_{cap}.o")]
        + (
            ["-L" + os.environ["FC_LIB_DIR"], "-Wl,-rpath," + os.environ["FC_LIB_DIR"], "-lgfortran"]
            if os.environ.get("FC_LIB_DIR")
            else []
        )
        + ["-o", str(out / f"paired_{cap}")],
        check=True,
    )
    for case, (states, forcing) in cases.items():
        for frac in [0, 0.5, 1]:
            for i, r in enumerate(states):
                start = min(5000, r["swe"])
                text = "1\n" + " ".join(map(str, [start, r["depth"], *r["liq"], r["temp"]])) + "\n"
                for fl in forcing:
                    snow, rain, air = fl[i]
                    text += f"2\n{snow * frac} {rain} {air} 100 3600\n"
                vals = np.loadtxt(subprocess.check_output([str(out / f"paired_{cap}")], input=text.encode()).decode().splitlines(), ndmin=2)
                for h, v in enumerate(vals, 1):
                    rows.append([case, cap, frac, i, h, areas[i], start, *v])
d = pd.DataFrame(rows, columns="case cap fraction cell hour area_m2 initial_swe swe overflow_mm bottom_mm residual_mm".split())
d.to_csv(out / "extended.csv", index=False)
d["overflow_m3"] = d.overflow_mm * d.area_m2 / 1000
print(d.groupby(["case", "cap", "fraction"]).overflow_m3.sum().round(1).to_string())
print("max residual", d.residual_mm.abs().max())
