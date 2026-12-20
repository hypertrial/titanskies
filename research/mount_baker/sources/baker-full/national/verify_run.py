import pandas as pd
from match import Path, base, cf, ec, gzip, np

d = pd.read_csv("cells.csv", low_memory=False)
d = d[d.prior & d.hit.eq(True) & d.time.between(2024112606, 2024120618)]
assert d.time.nunique() == 253


def check(arg):
    t, h = arg
    p = Path("raw", f"{t}_RadarOnly_QPE_01H.gz")
    if not p.exists():
        p = base / "raw/mrms" / p.name
    g = ec.codes_new_from_message(gzip.decompress(p.read_bytes()))
    assert ec.codes_get(g, "validityDate") * 100 + ec.codes_get(g, "validityTime") // 100 == t
    a = ec.codes_get_values(g).reshape(3500, 7000)
    ec.codes_release(g)
    for r in h.itertuples():
        i = round((r.lon + 129.995) * 100)
        j = round((54.995 - r.lat) * 100)
        z = a[j - 12 : j + 13, i - 12 : i + 13].copy()
        assert z[11:14, 11:14].max() >= 5 and np.isclose(z[11:14, 11:14].max(), r.peak)
        z[9:16, 9:16] = 0
        assert z.min() >= 0 and z.max() < 1 and np.isclose(z.max(), r.ring)
    return len(h)


with cf.ThreadPoolExecutor(2) as pool:
    print("confirmed rows", sum(pool.map(check, d.groupby("time"))), "hours", d.time.nunique())
