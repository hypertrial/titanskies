from pathlib import Path
import netCDF4 as nc, numpy as np, pandas as pd, json

ids = [24256031, 23956206, 24256025, 23956410]
sites = {12210500: 23955948, 12194000: 24270512, 12208000: 23956170, 12207200: 23956248, 12213100: 23955772}
paths = {i: [f["properties"]["nhdplus_comid"] for f in json.load(open(f"paths/{i}_flowlines.txt"))["features"]] for i in ids}
allids = sorted(set(sum(paths.values(), []) + list(sites.values())))


def read():
    out = [pd.read_csv("flows.csv")] if Path("flows.csv").exists() else []
    idx = {}
    done = set(out[0].file) if out else set()
    for p in sorted(Path("cycles").glob("*_channel_rt_*.nc")):
        if p.name in done:
            continue
        with nc.Dataset(p) as s:
            version = s.NWM_version_number
            if version not in idx:
                a = s["feature_id"][:]
                ix = np.flatnonzero(np.isin(a, allids))
                idx[version] = ix
            ix = idx[version]
            q = pd.DataFrame(
                {
                    k: np.ma.filled(s[k][:][ix].astype(float), np.nan)
                    for k in ["feature_id", "streamflow", "qBucket", "qBtmVertRunoff", "qSfcLatRunoff", "velocity", "nudge"]
                    if k in s.variables
                }
            )
            q["valid"] = s.model_output_valid_time
            q["init"] = s.model_initialization_time
            q["version"] = version
            q["file"] = p.name
            out.append(q)
    a = pd.concat(out)
    a.to_csv("flows.csv", index=False)
    print(
        a[a.file.str.contains("tm00") & a.feature_id.isin(ids)]
        .pivot(index="valid", columns="feature_id", values="qBtmVertRunoff")
        .round()
        .head(28)
    )
    print(
        a[(a.feature_id == 24256025) & (a.file.str.startswith("20250107"))][["file", "streamflow", "qBucket", "qBtmVertRunoff"]]
        .round(5)
        .head(22)
    )


if __name__ == "__main__":
    read()
