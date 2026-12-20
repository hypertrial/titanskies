import pandas as pd
from criteria import checked_matches


def hourly_peaks(hits):
    """Reduce overlapping positive cells to one maximum per site and UTC hour."""
    h = hits.groupby(["site", "time"], as_index=False, sort=True)["peak"].max()
    h["dt"] = pd.to_datetime(h.time.astype(str), format="%Y%m%d%H")
    h["run"] = h.groupby("site").dt.diff().ne(pd.Timedelta(hours=1)).cumsum()
    return h


def summarize():
    from match import Path, join, json, locations, out, ts

    data = {}
    ver = {}
    total = 0
    for p in out.glob("*.json"):
        d = json.loads(p.read_text())
        assert d["time"] == p.stem
        data[p.stem] = d["cells"]
        ver[p.stem] = d["version"]
        total += sum(b - a for a, b, h in d["parts"])
    missing = set(ts) - data.keys()
    if missing:
        raise ValueError(f"Missing {len(missing)} land hours, resume screen.py")
    loc = locations({(y, x) for rows in data.values() for y, x, s, q in rows if s >= 50000})
    rows = []
    coverage = []
    pairs = dict(join(data, loc))
    for t in ts[1:]:
        c = pairs.get(t, [])
        wet = [r for r in c if r["snow"] >= 1]
        path = Path("matches", t + ".json")
        if not path.exists():
            path = path.with_suffix(".err")
        m = json.loads(path.read_text()) if path.exists() else {}
        radar = checked_matches(t, wet, m)
        for r in c:
            a = radar.get((r["y"], r["x"]), {})
            r.update(a)
            rows.append(r)
        coverage.append(
            [
                t,
                ver.get(t),
                t in pairs,
                len(c) if t in pairs else None,
                len(wet) if t in pairs else None,
                sum(bool(r.get("complete")) for r in wet),
                sum(bool(r.get("hit")) for r in wet),
                m.get("error"),
            ]
        )
    ledger = pd.DataFrame(coverage, columns="utc version paired capped wet checked isolated error".split())
    ledger.to_csv("coverage.csv", index=False)
    print(
        "land incl boundary",
        len(data),
        "GB",
        round(total / 1e9, 3),
        "pairs",
        len(pairs),
        "eligible hourly radar files",
        sum(ledger.wet > 0),
        "matched hours",
        sum(ledger.checked > 0),
        "errors",
        ledger.error.count(),
    )
    a = pd.DataFrame(rows)
    a.to_csv("cells.csv", index=False)
    if "hit" not in a:
        return
    a["wet"] = a.snow >= 1
    a["verified"] = a.complete.eq(True)
    a["positive"] = a.hit.eq(True)
    a["transfer"] = a.positive & (a.forcing >= 1) & (a.pass1 >= 1)
    a["area"] = a.site
    for label, b in [("end", a), ("both", a[a.prior])]:
        c = b.groupby("area")[["wet", "verified", "positive", "transfer"]].sum()
        c["capped"] = b.groupby("area").size()
        h = hourly_peaks(b[b.positive])
        c["positive_hours"] = h.groupby("site").size()
        c["episodes"] = h.groupby("site").run.nunique()
        c.fillna(0).astype(int).to_csv(label + ".csv")
        h.groupby(["site", "run"]).agg(first=("time", "min"), last=("time", "max"), hours=("time", "size"), peak=("peak", "max")).to_csv(
            label + "_runs.csv"
        )
        print(label)
        print(c.fillna(0).astype(int).to_string())
    print("invalid snow", len(a[(a.snow < 0) | (a.snow > 500)]))


if __name__ == "__main__":
    summarize()
