import pandas as pd
from match import Path, download, ec, gzip, json, np, proj, requests, subset, xs, ys
from scipy.ndimage import map_coordinates


def decode(path):
    g = ec.codes_new_from_message(gzip.decompress(path.read_bytes()))
    z = ec.codes_get_values(g).reshape(3500, 7000)
    assert ec.codes_get(g, "validityDate") == 20241115
    ec.codes_release(g)
    z[z < 0] = np.nan
    return z


frames = []
for t in ["2024111519", "2024111520", "2024111521"]:
    j, i = np.mgrid[2960:3181:5, 410:751:5]
    y = j.flatten()
    x = i.flatten()
    lon, lat = proj(xs[x], ys[y], inverse=True)
    df = pd.DataFrame(dict(time=t, y=y, x=x, lat=lat, lon=lon))
    df = df[(df.lat < 49) & (df.lon > -124.4)].copy()
    rows = df.to_dict("records") + [dict(y=3133, x=573, lat=48.77436533756799, lon=-121.81805014336634, time=t)]
    f = subset(t, rows)
    d = pd.DataFrame(rows)
    meta = dict(forcing=f)
    for k, kind in [("radar", "RadarOnly_QPE_01H"), ("pass2", "MultiSensor_QPE_01H_Pass2"), ("pass1", "MultiSensor_QPE_01H_Pass1")]:
        try:
            path, meta[k] = download(t, kind)
        except requests.HTTPError as e:
            if e.response.status_code == 404:
                continue
            raise
        z = decode(path)
        d[k] = map_coordinates(z, [(54.995 - d.lat.values) * 100, (d.lon.values + 129.995) * 100], order=1)
    Path("fallback" + t + ".json").write_text(json.dumps(meta))
    frames.append(d)
    b = d.iloc[:-1].dropna()
    b = b[abs(b.radar - b.pass2) > 0.2]
    print(t, len(b), d.iloc[-1].to_dict(), flush=True)
    for k in ["radar", "pass2", "pass1"]:
        if k in b:
            print(k, abs(b.forcing - b[k]).median(), (abs(b.forcing - b[k]) <= 0.05).sum(), flush=True)
pd.concat(frames).to_csv("fallback.csv", index=False)
