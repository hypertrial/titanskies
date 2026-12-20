from pathlib import Path
import sys, subprocess
import numpy as np, pandas as pd, netCDF4 as nc

root = Path(__file__).resolve().parents[2]
model = root / "baker-rerun/model"
out = Path(__file__).resolve().parent
sys.path.insert(0, str(model))
import os

os.chdir(model)
from prepare import land, cells

state = land("2025010618")
forcing = []
for t in ["2025010619", "2025010620", "2025010621", "2025010622", "2025010623", "2025010700"]:
    s = land(t)
    with nc.Dataset("../../baker-followup/baker_nwm/raw/" + t[:8] + "-" + t[8:] + ".nc") as a:
        forcing.append([[r["snow"], r["rain"], float(a["T2D"][0, y, x])] for r, (y, x) in zip(s, cells)])
forcing = np.array(forcing)
rows = []
for cap in [5000, 5100]:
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
    for frac in [0, 1]:
        for i, r in enumerate(state):
            swe = min(5000, r["swe"])
            text = "1\n" + " ".join(map(str, [swe, r["depth"], *r["liq"], r["temp"]])) + "\n"
            for snow, rain, air in forcing[:, i, :]:
                text += f"2\n{snow * frac} {rain} {air} 100 3600\n"
            a = np.loadtxt(subprocess.check_output([str(out / f"paired_{cap}")], input=text.encode()).decode().splitlines())
            for k, v in enumerate(a):
                rows.append([cap, frac, i, k + 1, swe, *forcing[k, i], *v])
df = pd.DataFrame(
    rows,
    columns=[
        "cap",
        "fraction",
        "cell",
        "hour",
        "initial_swe",
        "snow_rate",
        "rain_rate",
        "air_K",
        "swe",
        "overflow_mm",
        "bottom_mm",
        "balance_residual_mm",
    ],
)
df.to_csv(out / "paired.csv", index=False)
print(df.groupby(["cap", "fraction"])[["overflow_mm", "bottom_mm"]].sum())
print("max abs residual mm", df.balance_residual_mm.abs().max())
