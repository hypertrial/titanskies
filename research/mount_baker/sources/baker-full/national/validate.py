import pandas as pd
from match import ec, gzip, np


def verify():
    d = pd.read_csv("cells.csv")
    jan = d[(d.time // 100 == 20240101) & (d.site == "Baker") & d.prior].copy()
    for t in jan.time.unique():
        with gzip.open(f"raw/{t}_RadarOnly_QPE_01H.gz") as f:
            g = ec.codes_new_from_message(f.read())
        a = ec.codes_get_values(g).reshape(3500, 7000)
        ec.codes_release(g)
        for r in jan[jan.time == t].itertuples():
            i = round((r.lon + 129.995) * 100)
            j = round((54.995 - r.lat) * 100)
            z = a[j - 12 : j + 13, i - 12 : i + 13].copy()
            assert np.isclose(z[11:14, 11:14].max(), r.peak)
            z[9:16, 9:16] = -1
            assert np.isclose(z.max(), r.ring)
    assert jan.time.nunique() == 24 and jan.hit.all()
    print(jan.groupby(["y", "x"])[["radar", "pass1", "forcing", "snow"]].sum())
    print("peak", jan.peak.min(), jan.peak.max(), "ring", jan.ring.max(), "max difference", abs(jan.pass1 - jan.forcing).max())
    print("matched rows", len(jan))
    print("coverage", pd.read_csv("coverage.csv").shape)
    jan.to_csv("newyear.csv", index=False)


if __name__ == "__main__":
    verify()
