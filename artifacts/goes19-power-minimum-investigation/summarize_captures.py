"""Summarize sample/systematic capture JSONL files (tooling only)."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path


def main() -> int:
    path = Path(sys.argv[1])
    recs = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    print(f"captures={len(recs)} errors={sum(1 for r in recs if r.get('error'))}")
    disagreements = []
    for r in recs:
        if not r.get("capture"):
            continue
        for q, v in r["capture"]["reader_agreement"].items():
            if not (v["counts_agree"] and v["reported_counts_agree"] and v["prod_recomputed_minimum"] == v["indep_minimum"]):
                disagreements.append((r["name"], q, v))
    print(f"reader_disagreements={len(disagreements)}")
    for d in disagreements[:5]:
        print("  ", d)

    print("\nper-file (power focus):")
    for r in recs:
        c = r.get("capture")
        if not c:
            print(r.get("stratum"), r.get("name"), "ERROR", r.get("error"))
            continue
        pq = c["prod"]["quantities"]["power"]
        pops = c["populations"]["quantities"]["power"]["populations"]
        wm = c["prod"]["withoutMinimum"]["power"]
        print(
            f"{r['stratum']:<28} {r['name'][:52]:<52} repCnt={pq['reported']['count']} recCnt={pq['recomputed']['count']} "
            f"repMin={pq['reported']['minimum']} recMinF={pops['P0_ours'].get('minimum_float')} "
            f"valMin={pq['validation']['minimum']} verif={pq['verification']}/{pq['verificationReduction']} "
            f"woMin={wm['status']}/{wm['reduction']} P4minF={pops['P4_wholegrid_present'].get('minimum_float')} "
            f"P4n={pops['P4_wholegrid_present']['n']}"
        )

    print("\nwithout-min power status x reduction:")
    print(Counter(
        (r["capture"]["prod"]["withoutMinimum"]["power"]["status"], r["capture"]["prod"]["withoutMinimum"]["power"]["reduction"])
        for r in recs if r.get("capture")
    ))
    print("without-min temperature status x reduction:")
    print(Counter(
        (r["capture"]["prod"]["withoutMinimum"]["temperature"]["status"], r["capture"]["prod"]["withoutMinimum"]["temperature"]["reduction"])
        for r in recs if r.get("capture")
    ))
    print("without-min area status x reduction:")
    print(Counter(
        (r["capture"]["prod"]["withoutMinimum"]["area"]["status"], r["capture"]["prod"]["withoutMinimum"]["area"]["reduction"])
        for r in recs if r.get("capture")
    ))
    print("full verification power x reduction:")
    print(Counter(
        (r["capture"]["prod"]["quantities"]["power"]["verification"], r["capture"]["prod"]["quantities"]["power"]["verificationReduction"])
        for r in recs if r.get("capture")
    ))

    print("\nvalidation statuses per quantity/stat:")
    for q in ("temperature", "area", "power"):
        for stat in ("count", "minimum", "mean", "maximum"):
            print(f"  {q}.{stat}:", dict(Counter(
                r["capture"]["prod"]["quantities"][q]["validation"][stat] for r in recs if r.get("capture")
            )))

    print("\nreported-vs-recomputed count agreement per quantity:")
    for q in ("temperature", "area", "power"):
        pairs = Counter()
        for r in recs:
            if not r.get("capture"):
                continue
            qq = r["capture"]["prod"]["quantities"][q]
            if qq["recomputed"]["count"] is not None or qq["reported"]["count"] is not None:
                pairs[(qq["reported"]["count"], qq["recomputed"]["count"])] += 1
        agree = sum(v for (a, b), v in pairs.items() if a == b)
        disagree = {k: v for k, v in pairs.items() if k[0] != k[1]}
        print(f"  {q}: agree={agree} disagree={disagree}")

    print("\nsaturated/other fire mask presence in sample grids:")
    found = 0
    for r in recs:
        if not r.get("capture"):
            continue
        mc = r["capture"]["populations"]["mask_counts"]
        sat = {k: v for k, v in mc.items() if k in ("11", "31", "12", "32", "15", "35", "13", "33", "14", "34")}
        if sat:
            found += 1
            print("  ", r["name"][:52], sat)
    print(f"  files with any 11/12/13/14/15/31/32/33/34/35 mask pixels: {found}")

    print("\nstandard deviation checks (reported raw vs recomputed std float):")
    for q in ("temperature", "area", "power"):
        rows = []
        for r in recs:
            if not r.get("capture"):
                continue
            sd = r["capture"]["prod"]["standardDeviation"].get(q, {})
            if "reported_std_raw_float" in sd:
                rows.append((sd["reported_std_raw_float"], sd.get("recomputed_std_float")))
        fill = sum(1 for a, _ in rows if a == -999.0)
        exact = sum(1 for a, b in rows if b is not None and a is not None and abs(a - b) < 1e-9)
        near = sum(1 for a, b in rows if b is not None and a is not None and abs(a - b) <= max(1e-4, 0.01 * max(1.0, abs(b))))
        print(f"  {q}: n={len(rows)} reported==-999: {fill}; exact-match: {exact}; near(within tol): {near}")
        for a, b in rows[:3]:
            print(f"    reported={a} recomputed_std={b}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
