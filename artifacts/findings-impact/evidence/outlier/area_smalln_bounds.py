"""Best-shot discrimination targets: Lane A files with DN-0 area pixels and small
contract n (<=12). For k=1 DN-0, stored mean+std narrow the internal value far
below [0,4030]; test whether any is proven <=4 m2 (km2-bug-A discriminator) or
>=0.004 and <=4. Reuses analyze() from area_internal_bounds.py.
Output area_smalln_bounds.json."""
import importlib.util, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("aib", HERE/"area_internal_bounds.py")
aib = importlib.util.module_from_spec(spec); spec.loader.exec_module(aib)
WITHIN = HERE.parents[2]/"next-frontiers-investigation/evidence/within/fdcc_full.json"

def main():
    d = json.loads(WITHIN.read_text())
    cands = []
    for r in d["rows"]:
        if "error" in r: continue
        q = r["quantities"]["area"]
        if q.get("n_dn0",0) >= 1 and 0 < q["n_contract_present"] <= 12:
            cands.append((q["n_contract_present"], q["n_dn0"], r))
    cands.sort(key=lambda t: (t[0], t[1]))
    print("small-n DN0 candidates:", len(cands))
    rows = []
    for n, k, r in cands[:8]:
        try:
            out = aib.analyze(r["path"])
            out["era_laneA"] = r["era"]; out["sensing"] = r["sensing"]
            rows.append(out)
            print(r["file"], "n=", n, "k=", k, "dn0sum_mean=", out.get("dn0_sum_interval_from_mean"),
                  "single_std=", out.get("dn0_single_interval_from_std"), "intersected=", out.get("dn0_single_interval_intersected"),
                  "stored_min=", out.get("stored_min"))
        except Exception as e:
            rows.append({"file": r["file"], "error": f"{type(e).__name__}: {e}"})
    (HERE/"area_smalln_bounds.json").write_text(json.dumps(rows, indent=1))
    print("wrote area_smalln_bounds.json", len(rows))

if __name__ == "__main__":
    main()
