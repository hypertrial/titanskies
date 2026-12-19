#!/usr/bin/env python3
"""Lane B analysis (no network). Reads data/*.json -> data/analysis.json + reports/*.tsv."""
import json, math, pathlib, collections
from fractions import Fraction

BASE = pathlib.Path(__file__).resolve().parent.parent
DATA = BASE / "data"; REP = BASE / "reports"; REP.mkdir(exist_ok=True)

def num(x, default=None):
    if isinstance(x, list):
        return num(x[0], default) if len(x) == 1 else default
    if isinstance(x, (int, float)) and not isinstance(x, bool): return float(x)
    return default

def load(fn):
    p = DATA / fn
    return json.loads(p.read_text()) if p.exists() else []

# ---- merge deep records (dedupe by key, ok only) ----
recs = {}
for fn in ("deep_records.json", "deep2_records.json", "deep2b_records.json"):
    for x in load(fn):
        if x.get("ok") and x.get("key"): recs.setdefault(x["key"], x)
for x in load("acht_reread_records.json"):
    if x.get("ok") and x.get("key"): recs[x["key"]] = x  # overwrite: corrected TEMP envelope
bp = json.loads((DATA / "boundary_pairs.json").read_text()) if (DATA / "boundary_pairs.json").exists() else {"pairs": []}
boundary_by_product = {}
for p in bp["pairs"]:
    prod = p["product"]; boundary_by_product.setdefault(prod, {}) 
    ent = {}
    for side in ("before", "after"):
        e = p.get(side)
        if e and e.get("ok"):
            ent[side] = e
            if e["key"] not in recs:
                e2 = dict(e); e2["product"] = prod; e2["era"] = f"boundary_pair_{side}"
                recs[e["key"]] = e2
    boundary_by_product[prod] = ent
# deep6 boundary pairs from deep2/deep2b eras
for x in recs.values():
    era = x.get("era") or ""
    if era.startswith("boundary_pair_before") or era.startswith("boundary_pair_after"):
        boundary_by_product.setdefault(x["product"], {})["before" if "before" in era else "after"] = x

by_prod = collections.defaultdict(list)
for x in recs.values(): by_prod[x["product"]].append(x)
for p in by_prod: by_prod[p].sort(key=lambda z: z["key"])

def ulp32diff(a, b):
    import numpy as np
    def bits(v):
        u = np.float32(v).view(np.int32); return int(u) if u >= 0 else int(-2**31 - u)
    return abs(bits(a) - bits(b))

def f32ulp(x):
    import numpy as np
    return float(np.spacing(np.float32(x))) if np.isfinite(np.float32(x)) else 0.0

analysis = {"products": {}, "budget": {}, "boundary": {}, "census": {}, "rrqpef": None}

# ---- budget ----
led = [json.loads(l) for l in (DATA / "budget_ledger.jsonl").read_text().splitlines() if l.strip()]
analysis["budget"] = {
    "data_full_range_bytes": sum(d["bytes"] for d in led if d["kind"] in ("full", "range")),
    "listing_bytes": sum(d["bytes"] for d in led if d["kind"] == "listing"),
    "total_network_bytes": sum(d["bytes"] for d in led),
    "n_listing_requests": sum(1 for d in led if d["kind"] == "listing"),
}

# ---- per product deep claims ----
env_rows, pct_rows, claim_rows = [], [], []
for prod in sorted(by_prod):
    files = by_prod[prod]
    P = {"n_files": len(files), "keys": [x["key"] for x in files],
         "eras": collections.Counter(x.get("era", "?") for x in files),
         "methods": collections.Counter(x.get("method", "?") for x in files),
         "sha256_present": sum(1 for x in files if x.get("sha256")),
         "spatial_resolution_values": sorted(set(str(x.get("spatial_resolution")) for x in files))}
    # percent tests aggregate
    agg = {}
    pct_file_failures = []
    for x in files:
        for t in x.get("percent_tests") or []:
            for test in t.get("tests", []):
                for dn in ("total_grid_points", "produced_nonfill"):
                    c = test["candidates"].get(dn)
                    if not c: continue
                    a = agg.setdefault(dn, {"n": 0, "exact0": 0, "le2ulp": 0, "worst_ulp": 0, "worst_absdiff": 0.0, "worst_key": None, "factor100_le2": 0, "factor100_nonzero_n": 0, "factor100_nonzero_le2": 0})
                    a["n"] += 1
                    a["exact0"] += c["ulp32_vs_stored"] == 0
                    a["le2ulp"] += c["ulp32_vs_stored"] <= 2
                    a["factor100_le2"] += c.get("frac100_ulp32", 10**18) <= 2
                    if test.get("stored"):
                        a["factor100_nonzero_n"] += 1; a["factor100_nonzero_le2"] += c.get("frac100_ulp32", 10**18) <= 2
                    if abs(c["diff_vs_stored"]) > a["worst_absdiff"]:
                        a["worst_absdiff"] = abs(c["diff_vs_stored"]); a["worst_key"] = x["key"]
                    a["worst_ulp"] = max(a["worst_ulp"], c["ulp32_vs_stored"])
    # pinned denominator = higher le2ulp rate
    pinned = None
    if agg:
        rates = {dn: (a["le2ulp"] / a["n"] if a["n"] else 0) for dn, a in agg.items()}
        pinned = max(rates, key=rates.get)
        if rates.get("total_grid_points") == rates.get("produced_nonfill"):
            pinned = "indistinguishable_in_samples(total==produced)"
        P["percent_agg"] = agg; P["percent_pinned_denominator"] = pinned
        for dn, a in agg.items():
            pct_rows.append([prod, dn, a["n"], a["exact0"], a["le2ulp"], a["worst_ulp"], a["worst_absdiff"], a["factor100_le2"], a["worst_key"]])
        # anomalous files under pinned denominator (if pinned is a real candidate)
        if pinned in agg:
            for x in files:
                bad = []
                for t in x.get("percent_tests") or []:
                    for test in t.get("tests", []):
                        c = test["candidates"].get(pinned, {})
                        if c.get("ulp32_vs_stored", 0) > 2: bad.append((t["dataset"], test["meaning"], test["stored"], test["count"], c.get("diff_vs_stored")))
                if bad: pct_file_failures.append({"key": x["key"], "n_bad": len(bad), "examples": bad[:3]})
            P["percent_anomalous_files"] = pct_file_failures
    # envelope (good_only primary)
    env_agg = {}
    empty_files = []
    for x in files:
        for e in x.get("envelope") or []:
            if "populations" not in e: continue
            grid = e["grid"]; scale = e.get("scale_factor") or 1.0
            for pop in ("good_only", "produced_valid_any_dqf", "good_or_next", "dqf_nonfill_valid"):
                pe = e["populations"].get(pop)
                if not pe or pe.get("n", 0) == 0: continue
                for stat, tol_steps in (("min", 1.0), ("max", 1.0), ("mean", 0.5), ("std", 0.5)):
                    d = pe.get("diffs_vs_stored", {}).get(stat)
                    if not d: continue
                    stored = num(d["stored"]); tol = tol_steps * abs(scale) + 10 * f32ulp(stored)
                    key = (grid, pop, stat)
                    a = env_agg.setdefault(key, {"n": 0, "pass": 0, "worst_diff_steps": 0.0, "worst_key": None, "worst_diff_abs": 0.0})
                    a["n"] += 1; a["pass"] += abs(d["diff"]) <= tol
                    steps = abs(d["diff"]) / abs(scale) if scale else abs(d["diff"])
                    if steps > a["worst_diff_steps"]:
                        a["worst_diff_steps"] = steps; a["worst_diff_abs"] = abs(d["diff"]); a["worst_key"] = x["key"]
            # empty-population sentinel capture (good_only n==0)
            pe = e["populations"].get("good_only")
            if pe is not None and pe.get("n", 0) == 0:
                empty_files.append({"key": x["key"], "era": x.get("era")})
    if env_agg:
        P["envelope"] = {f"{g}|{pop}|{s}": v for (g, pop, s), v in sorted(env_agg.items())}
        for (g, pop, s), v in sorted(env_agg.items()):
            env_rows.append([prod, g, pop, s, v["n"], v["pass"], round(v["worst_diff_steps"], 4), v["worst_diff_abs"], v["worst_key"]])
    P["envelope_empty_good_files"] = empty_files
    # count claims
    counts = {}
    if prod == "ACM":
        fmap = {"number_of_clear_pixels": "0", "number_of_probably_clear_pixels": "1", "number_of_probably_cloudy_pixels": "2", "number_of_cloudy_pixels": "3"}
        res = {k: {"n": 0, "exact": 0} for k in fmap}
        pcts = {}
        for x in files:
            h = x.get("ACM_histogram") or {}
            for sk, hv in fmap.items():
                sv = num((x.get("scalars") or {}).get(sk))
                if sv is None: continue
                res[sk]["n"] += 1; res[sk]["exact"] += (int(h.get(hv, -1)) == int(sv))
            total = num((x.get("scalars") or {}).get("total_number_of_cloud_mask_points"))
            for sk, hv in fmap.items():
                psk = sk.replace("number_of_", "percent_")
                sv = num((x.get("scalars") or {}).get(psk))
                if sv is None or not total: continue
                frac = int(h.get(hv, 0)) / total
                a = pcts.setdefault(psk, {"n": 0, "le2ulp": 0, "worst_ulp": 0})
                a["n"] += 1; a["le2ulp"] += ulp32diff(frac, sv) <= 2; a["worst_ulp"] = max(a["worst_ulp"], ulp32diff(frac, sv))
        counts = {"ACM_histogram_vs_scalars": res, "ACM_percent_scalars_vs_Fraction_count/total_scalar": pcts}
    if prod in ("ACHA", "ACHA2KM", "ACHT", "ACHP2KM", "CTP"):
        cm = {}
        for pop in ("good_only", "produced_valid_any_dqf"):
            n = ex = 0; diffs = []
            for x in files:
                cp = num((x.get("scalars") or {}).get("cloud_pixels"))
                env = [e for e in (x.get("envelope") or []) if "populations" in e]
                if cp is None or not env: continue
                pn = env[0]["populations"].get(pop, {}).get("n")
                if pn is None: continue
                n += 1; ex += (int(pn) == int(cp)); diffs.append(int(cp) - int(pn))
            cm[pop] = {"n": n, "exact": ex, "cloud_minus_pop_min": min(diffs) if diffs else None, "cloud_minus_pop_max": max(diffs) if diffs else None}
        counts["cloud_pixels"] = cm
        counts["outlier_pixels_values"] = sorted(set(num((x.get("scalars") or {}).get("outlier_pixels")) for x in files if num((x.get("scalars") or {}).get("outlier_pixels")) is not None))
    if prod in ("TPW", "DSI", "LVMP", "LVTP"):
        ta = {"n_env_files": 0, "exact_good_only": 0}
        for x in files:
            tv = num((x.get("scalars") or {}).get("total_attempted_retrievals"))
            env = [e for e in (x.get("envelope") or []) if "populations" in e]
            if tv is None or not env: continue
            gn = env[0]["populations"].get("good_only", {}).get("n")
            if gn is None: continue
            ta["n_env_files"] += 1; ta["exact_good_only"] += (int(gn) == int(tv))
        # LV: DQF_Overall good count via percent_tests histograms (boundary files) + implied from attrs
        lv_hist = {"n": 0, "exact": 0}
        for x in files:
            tv = num((x.get("scalars") or {}).get("total_attempted_retrievals"))
            for t in x.get("percent_tests") or []:
                if t.get("dataset") == "DQF_Overall" and t.get("histogram") is not None and tv is not None:
                    gc = t["histogram"].get("0") or t["histogram"].get(0)
                    if gc is not None:
                        lv_hist["n"] += 1; lv_hist["exact"] += (int(gc) == int(tv))
        counts["total_attempted_retrievals_vs"] = {**ta, "DQF_Overall_good_hist": lv_hist}
    if counts: P["count_claims"] = counts
    analysis["products"][prod] = P

# serialize Counters
def default(o):
    if isinstance(o, collections.Counter): return dict(o)
    return str(o)
(DATA / "analysis.json").write_text(json.dumps(analysis, indent=1, default=default))

def write_tsv(name, header, rows):
    with (REP / name).open("w") as f:
        f.write("\t".join(header) + "\n")
        for r in rows: f.write("\t".join(str(v) for v in r) + "\n")

write_tsv("percent_denominators.tsv", ["product", "denominator", "n", "exact0ulp", "le2ulp", "worst_ulp", "worst_absdiff", "factor100_le2", "worst_key"], pct_rows)
write_tsv("envelope_stats.tsv", ["product", "grid", "population", "stat", "n", "pass_tol", "worst_diff_steps", "worst_diff_abs", "worst_key"], env_rows)

# ---- boundary analysis ----
def containers_of(entry):
    # container text lives in dataset ATTRS (dummy int32 datasets)
    out = {}
    for d in entry.get("datasets", []):
        if "container" in d["name"]:
            out[d["name"]] = {k: v for k, v in (d.get("attrs") or {}).items() if k != "long_name"}
    return out

def dyn_summary(containers):
    dyn = containers.get("algorithm_dynamic_input_data_container") or {}
    nulls = sum(1 for v in dyn.values() if v == "null")
    return {"n_keys": len(dyn), "null_count": nulls, "keys": sorted(dyn.keys())}

def scalar_diff(a, b):
    ka = set((a.get("scalars") or {}).keys()); kb = set((b.get("scalars") or {}).keys())
    changed, only_a, only_b = [], sorted(ka - kb), sorted(kb - ka)
    for k in sorted(ka & kb):
        va, vb = num(a["scalars"][k]), num(b["scalars"][k])
        if va is not None and vb is not None:
            if va != vb: changed.append([k, va, vb])
        elif a["scalars"][k] != b["scalars"][k]:
            changed.append([k, str(a["scalars"][k])[:80], str(b["scalars"][k])[:80]])
    return changed, only_a, only_b

bnd_rows = []
for prod in sorted(boundary_by_product):
    pair = boundary_by_product[prod]
    if "before" not in pair or "after" not in pair:
        analysis["boundary"][prod] = {"incomplete": True}; continue
    B, A = pair["before"], pair["after"]
    changed, oa, ob = scalar_diff(B, A)
    cb, ca = containers_of(B), containers_of(A)
    cont_diff = {k: (cb.get(k) != ca.get(k)) for k in set(cb) | set(ca)}
    names_b = set(d["name"] for d in B.get("datasets", [])); names_a = set(d["name"] for d in A.get("datasets", []))
    mins = []
    for side, E in (("before", B), ("after", A)):
        for e in E.get("envelope") or []:
            if "populations" not in e: continue
            pe = e["populations"].get("good_only", {})
            d = (pe.get("diffs_vs_stored") or {}).get("min")
            if d: mins.append({"side": side, "grid": e["grid"], "stored_min": num(d["stored"]), "recomp_min_good": pe.get("min"), "diff_steps": abs(d["diff"])/abs(e["scale_factor"]) if e.get("scale_factor") else None, "n_good": pe.get("n")})
    dyn_b, dyn_a = dyn_summary(cb), dyn_summary(ca)
    version_b = {k: (cb.get(k) or {}) for k in ("algorithm_product_version_container", "processing_parm_version_container")}
    version_a = {k: (ca.get(k) or {}) for k in ("algorithm_product_version_container", "processing_parm_version_container")}
    entry = {"before_key": B["key"], "before_sha256": B.get("sha256"), "before_etag": B.get("etag") or B.get("etag_listing"),
             "after_key": A["key"], "after_sha256": A.get("sha256"), "after_etag": A.get("etag") or A.get("etag_listing"),
             "before_s_time": B.get("s_time"), "after_s_time": A.get("s_time"),
             "spatial_resolution_before": B.get("spatial_resolution") or (B.get("globals") or {}).get("spatial_resolution"),
             "spatial_resolution_after": A.get("spatial_resolution") or (A.get("globals") or {}).get("spatial_resolution"),
             "dyn_before": dyn_b, "dyn_after": dyn_a,
             "dyn_keys_only_before": sorted(set(dyn_b["keys"]) - set(dyn_a["keys"])), "dyn_keys_only_after": sorted(set(dyn_a["keys"]) - set(dyn_b["keys"])),
             "version_containers_before": version_b, "version_containers_after": version_a,
             "version_containers_equal": version_b == version_a,
             "containers_differ": cont_diff, "dataset_names_only_before": sorted(names_b - names_a), "dataset_names_only_after": sorted(names_a - names_b),
             "scalars_changed_n": len(changed), "scalars_changed": changed[:40], "minima": mins}
    analysis["boundary"][prod] = entry
    bnd_rows.append([prod, entry["spatial_resolution_before"], entry["spatial_resolution_after"],
                     entry["dyn_before"].get("null_count"), entry["dyn_after"].get("null_count"),
                     entry["scalars_changed_n"], ",".join(entry["dataset_names_only_before"]), ",".join(entry["dataset_names_only_after"]),
                     B["key"], A["key"]])
write_tsv("boundary_pairs.tsv", ["product", "sr_before", "sr_after", "dyn_nulls_before", "dyn_nulls_after", "n_scalars_changed", "datasets_only_before", "datasets_only_after", "before_key", "after_key"], bnd_rows)
(DATA / "analysis.json").write_text(json.dumps(analysis, indent=1, default=default))

# ---- census ----
cen = load("census_records.json")
cen_rows = []
for x in cen:
    if not x.get("ok"): 
        analysis["census"][x.get("product", "?")] = {"ok": False, "error": x.get("error")}; continue
    grids = [(d["name"], d["shape"]) for d in x.get("datasets", []) if d["shape"]]
    qa_pct = []
    for t in x.get("percent_tests") or []:
        for test in t.get("tests", []):
            qa_pct.append((t["dataset"], test["meaning"], test["candidates"].get("total_grid_points", {}).get("ulp32_vs_stored"), test["candidates"].get("produced_nonfill", {}).get("ulp32_vs_stored")))
    entry = {"key": x["key"], "size": x.get("size"), "etag": x.get("etag"), "method": x.get("method"),
             "spatial_resolution": x.get("spatial_resolution"), "n_datasets": len(x.get("datasets", [])),
             "grids": grids, "scalar_names": sorted((x.get("scalars") or {}).keys()),
             "percent_tests_summary": qa_pct[:40], "n_percent_tests": len(qa_pct),
             "dyn": x.get("dynamic_container_info")}
    analysis["census"][x["product"]] = entry
    cen_rows.append([x["product"], x["key"], x.get("size"), x.get("method"), x.get("spatial_resolution"), len(entry["scalar_names"]), entry["n_percent_tests"]])
write_tsv("census.tsv", ["product", "key", "size", "method", "spatial_resolution", "n_scalars", "n_percent_tests_done"], cen_rows)

# ---- rrqpef ----
rr = json.loads((DATA / "rrqpef_listing.json").read_text()) if (DATA / "rrqpef_listing.json").exists() else None
analysis["rrqpef"] = rr
(DATA / "analysis.json").write_text(json.dumps(analysis, indent=1, default=default))

# ---- stdout summary ----
print("BUDGET", analysis["budget"])
for prod in sorted(analysis["products"]):
    P = analysis["products"][prod]
    print(f"\n{prod}: n={P['n_files']} sha={P['sha256_present']} sr={P['spatial_resolution_values']} pinned={P.get('percent_pinned_denominator')}")
    for dn, a in (P.get("percent_agg") or {}).items():
        print(f"  pct {dn}: n={a['n']} exact0={a['exact0']} le2={a['le2ulp']} worst_ulp={a['worst_ulp']} worst_abs={a['worst_absdiff']:.3g} f100_nonzero_le2={a['factor100_nonzero_le2']}/{a['factor100_nonzero_n']}")
    for k, v in P.get("count_claims", {}).items(): print("  counts", k, v)
    if P.get("percent_anomalous_files"): print("  pct anomalous files:", [(f['key'][-45:], f['n_bad']) for f in P["percent_anomalous_files"]])
    if P.get("envelope_empty_good_files"): print("  empty-good files:", len(P["envelope_empty_good_files"]))
print("\nBOUNDARY")
for prod in sorted(analysis["boundary"]):
    b = analysis["boundary"][prod]
    if b.get("incomplete"): print(prod, "INCOMPLETE"); continue
    print(prod, "| sr:", b["spatial_resolution_before"], "->", b["spatial_resolution_after"],
          "| dyn_nulls:", b["dyn_before"].get("null_count"), "->", b["dyn_after"].get("null_count"),
          "| dyn_keys_only_a:", b["dyn_keys_only_after"], "| version_equal:", b["version_containers_equal"],
          "| scalars_changed:", b["scalars_changed_n"], "| ds_only_b:", b["dataset_names_only_before"], "ds_only_a:", b["dataset_names_only_after"])
    for m in b["minima"]: print("   min", m["side"], m["grid"], "stored", m["stored_min"], "recomp_good", m["recomp_min_good"], "diff_steps", round(m["diff_steps"], 3) if m["diff_steps"] is not None else None, "n_good", m["n_good"])
print("\nCENSUS")
for prod in sorted(analysis["census"]):
    c = analysis["census"][prod]
    if not c.get("key"): print(prod, "MISSING", c); continue
    print(prod, c["method"], "scalars", len(c["scalar_names"]), "pct_tests", c["n_percent_tests"], "grids", [g[0] for g in c["grids"]][:6])
if rr:
    print("\nRRQPEF Dec total files:", sum(v["count"] for v in rr["dec2026_by_day"].values()), "context:", rr.get("context_days"))
