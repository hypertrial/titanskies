import netCDF4 as nc
from screen import Path, hashlib, json, np, out, requests


def check(t):
    a = json.loads((out / (t + ".json")).read_text())
    p = Path("fullchecks") / (t + ".nc")
    if not p.exists():
        r = requests.get(a["url"], timeout=150)
        r.raise_for_status()
        assert r.headers["ETag"] == a["etag"] and hashlib.md5(r.content).hexdigest() == a["etag"].strip('"')
        p.write_bytes(r.content)
    with nc.Dataset(p) as n:
        v = n["SNEQV"]
        v.set_auto_maskandscale(False)
        x = v[0]
        assert hashlib.sha256(x.tobytes()).hexdigest() == a["sw_hash"]
        y, i = np.where((x >= 49000) & (x != v._FillValue))
        q = n["QSNOW"]
        q.set_auto_maskandscale(False)
        assert np.array([y, i, x[y, i], q[0][y, i]]).T.tolist() == a["cells"]
        print(t, len(y), n["QSNOW"].units, n["QSNOW"].long_name, flush=True)


Path("fullchecks").mkdir(exist_ok=True)
for t in ["2024010107", "2024041012", "2024072608", "2024111520", "2025021604", "2025072101", "2025102200", "2025121805"]:
    check(t)
