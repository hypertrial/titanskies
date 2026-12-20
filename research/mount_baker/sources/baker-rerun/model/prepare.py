from pathlib import Path
import netCDF4 as nc
import numpy as np
import subprocess

cells = [(3132, 573), (3133, 572), (3133, 573), (3134, 573)]


def commands(s):
    return np.loadtxt(subprocess.check_output(["./paired"], input=s.encode()).decode().strip().splitlines(), ndmin=2)


def land(t):
    key = {"2025010618": "../../baker-followup/history/raw/land18.nc", "2025010700": "../../baker-followup/baker_nwm/raw/land-00.nc"}.get(
        t, "cycles/" + t + "_land_tm00.nc"
    )
    with nc.Dataset(key) as s:
        return [
            dict(
                swe=float(s["SNEQV"][0, y, x]),
                depth=float(s["SNOWH"][0, y, x]),
                liq=list(s["SNLIQ"][0, y, :, x].astype(float)),
                temp=float(s["SNOWT_AVG"][0, y, x]),
                snow=float(s["QSNOW"][0, y, x]),
                rain=float(s["QRAIN"][0, y, x]),
            )
            for y, x in cells
        ]


def snow(state, forcing, frac=1, deficit=0, rho=100):
    text = ""
    for i, r in enumerate(state):
        text += "1\n" + " ".join(map(str, [min(5000, r["swe"]) - deficit, r["depth"], *r["liq"], r["temp"]])) + "\n"
        for snow, rain, air in forcing[:, i, :]:
            text += f"2\n{snow * frac} {rain} {air} {rho} 3600\n"
    return commands(text).reshape(4, -1, 4).transpose(1, 0, 2)


if __name__ == "__main__":
    state = land("2025010618")
    forcing = []
    for f in sorted(Path("../../baker-followup/baker_nwm/raw").glob("2025*.nc")):
        with nc.Dataset(f) as s:
            forcing.append([[float(s["RAINRATE"][0, y, x]), 0, float(s["T2D"][0, y, x])] for y, x in cells])
    forcing = np.array(forcing)
    print(forcing[:, :, 2])
    for d in [0, 10, 50, 100]:
        for frac in [1, 0.5, 0]:
            a = snow(state, forcing, frac, d)
            print(d, frac, a[:, :, 1].sum(), a[:, :, 2].sum(), abs(a[:, :, 3]).max(), a[-1, :, 0])
