"""Summarize fdcc_full.json + fdcc_scalar_scan.json: conditioned (count-consistent)
candidate match rates, std pop/sample + interval checks with stored float32
half-ulp expansion, singleton/empty encodings per era, percent_* verification,
temp threshold feasibility, fires_detected conditioned. Output json + txt."""
import json, math, statistics
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
import numpy as np
HERE=Path(__file__).parent
full=json.loads((HERE/"fdcc_full.json").read_text())["rows"]
scan=json.loads((HERE/"fdcc_scalar_scan.json").read_text())
def half_ulp_f32(x):
    if x==0: return float(np.spacing(np.float32(0.0)))/2
    return float(np.spacing(np.float32(x)))/2
def std_in_interval(stored, vlo_str, vhi_str):
    """exact: [stored-hul, stored+hul] intersects [sqrt(vlo),sqrt(vhi)]"""
    s=Fraction(float(np.float32(stored))); hul=Fraction(half_ulp_f32(stored))
    vlo=Fraction(vlo_str); vhi=Fraction(vhi_str)
    return (s+hul)**2>=vlo and (s-hul<=0 or (s-hul)**2<=vhi)
S={}
# ---- std conditioned
for q in ("temperature","area","power"):
    rows=[r for r in full if r["quantities"][q]["n_contract_present"]>1]
    cons=[r for r in rows if r["quantities"][q]["count_mismatch_stored_minus_present"]==0]
    def stats(sub):
        relpop=[r["quantities"][q]["rel_pop"] for r in sub if "rel_pop" in r["quantities"][q]]
        relsam=[r["quantities"][q]["rel_sample"] for r in sub if "rel_sample" in r["quantities"][q]]
        absd=[abs(r["quantities"][q]["stored_std_raw"]-r["quantities"][q]["pop_std_float"]) for r in sub if "rel_pop" in r["quantities"][q]]
        inout=sum(1 for r in sub if r["quantities"][q]["stored_std_class"]=="numeric" and std_in_interval(r["quantities"][q]["stored_std_raw"],r["quantities"][q]["var_outer_lo"],r["quantities"][q]["var_outer_hi"]))
        inach=sum(1 for r in sub if r["quantities"][q]["stored_std_class"]=="numeric" and std_in_interval(r["quantities"][q]["stored_std_raw"],r["quantities"][q]["var_ach_lo"],r["quantities"][q]["var_ach_hi"]))
        num=sum(1 for r in sub if r["quantities"][q]["stored_std_class"]=="numeric")
        return {"n":len(sub),"numeric":num,"stored_in_var_outer_expanded":inout,"stored_in_var_ach_expanded":inach,
                "rel_pop_median":statistics.median(relpop) if relpop else None,"rel_pop_maxabs":max(abs(x) for x in relpop) if relpop else None,
                "rel_pop_p95abs":sorted(abs(x) for x in relpop)[int(0.95*len(relpop))] if relpop else None,
                "rel_sample_median":statistics.median(relsam) if relsam else None,
                "absdiff_pop_max":max(absd) if absd else None}
    S[f"std_{q}"]={"all_n_gt1":stats(rows),"count_consistent_n_gt1":stats(cons),
                   "mismatch_files_n_gt1":len(rows)-len(cons),
                   "dn0_files":sum(1 for r in full if r["quantities"][q].get("n_dn0",0)>0),
                   "dn65530_files":sum(1 for r in full if r["quantities"][q].get("n_dn65530",0)>0)}
    # per era consistent
    for era in ("pre_DO15","boundary_pm7d","post_DO15"):
        sub=[r for r in cons if r["era"]==era]
        if sub: S[f"std_{q}"][f"consistent_{era}"]=stats(sub)
# ---- outliers conditioned
for q in ("temperature","area","power"):
    cons=[r for r in full if r["quantities"][q]["count_mismatch_stored_minus_present"]==0]
    nonempty=[r for r in cons if r["quantities"][q]["n_contract_present"]>0]
    cand={}
    for c in cons[0]["quantities"][q]["outlier_candidates"]:
        if c.endswith("contract_interval"):
            rng=c.replace("__contract_interval","")
            ok=sum(1 for r in cons if r["quantities"][q]["outlier_candidates"][c]["certain_out"]<=r["quantities"][q]["stored_outlier"]<=r["quantities"][q]["outlier_candidates"][c]["possible_out"])
            cand[c]=f"{ok}/{len(cons)}"
        else:
            m=sum(1 for r in cons if r["quantities"][q]["outlier_candidates"].get(c)==r["quantities"][q]["stored_outlier"])
            cand[c]=f"{m}/{len(cons)}"
    S[f"outliers_{q}"]={"n_count_consistent":len(cons),"n_nonempty_consistent":len(nonempty),
                        "stored_eq_stored_count_all185":sum(1 for r in full if r["quantities"][q]["stored_outlier_equals_stored_count"]),
                        "candidates":cand}
# population discrimination power PUG contract vs allfire/anydqf
disc={}
for q in ("power","area","temperature"):
    rng={"power":"PUG","area":"km2bug_m2","temperature":"fileVR_min"}[q]
    cons=[r for r in full if r["quantities"][q]["count_mismatch_stored_minus_present"]==0]
    disc[q]={"files_where_allfire_differs_from_contract":sum(1 for r in cons if r["quantities"][q]["outlier_candidates"][f"{rng}__allfire_dq0_point"]!=r["quantities"][q]["outlier_candidates"][f"{rng}__contract_point"]),
             "files_where_anydqf_differs":sum(1 for r in cons if r["quantities"][q]["outlier_candidates"][f"{rng}__contract_anydqf_point"]!=r["quantities"][q]["outlier_candidates"][f"{rng}__contract_point"]),
             "popsize_contract_vs_allfire_diff_files":sum(1 for r in cons if r["quantities"][q]["pop_sizes"]["contract"]!=r["quantities"][q]["pop_sizes"]["allfire_dq0"])}
S["outlier_population_discrimination"]=disc
# ---- temp threshold feasibility
vals_all=[]
for r in full:
    v=r["quantities"]["temperature"].get("contract_values_str") or []
    vals_all+= [float(Fraction(x)) for x in v]
S["temp_values"]={"global_min":min(vals_all),"global_max":max(vals_all),"n_values":len(vals_all),
                 "feasible_lo_le":min(vals_all),"feasible_hi_ge":max(vals_all)}
grid={}
for lo in (0,200,300,400,500,600):
    for hi in (1200,1500,2000,4000,10000):
        m=sum(1 for r in full if r["quantities"]["temperature"]["count_mismatch_stored_minus_present"]==0 and
              sum(1 for x in (r["quantities"]["temperature"].get("contract_values_str") or []) if float(Fraction(x))<lo or float(Fraction(x))>hi)==r["quantities"]["temperature"]["stored_outlier"])
        grid[f"[{lo},{hi}]"]=m
S["temp_threshold_grid_matches_consistent175"]=grid
# ---- fires
cons_fires=[r for r in full if all(r["quantities"][q]["count_mismatch_stored_minus_present"]==0 for q in ("temperature","area","power"))]
S["fires"]={"n_all":len(full),
 "dq0_matches_all":sum(1 for r in full if r["fires_candidates"]["dq0_fireclasses"]==r["stored_fires_detected"]),
 "any_matches_all":sum(1 for r in full if r["fires_candidates"]["anydqf_fireclasses"]==r["stored_fires_detected"]),
 "n_perq_count_consistent":len(cons_fires),
 "dq0_matches_consistent":sum(1 for r in cons_fires if r["fires_candidates"]["dq0_fireclasses"]==r["stored_fires_detected"]),
 "any_matches_consistent":sum(1 for r in cons_fires if r["fires_candidates"]["anydqf_fireclasses"]==r["stored_fires_detected"]),
 "discriminator_files":[{"file":r["file"],"stored":r["stored_fires_detected"],"cands":r["fires_candidates"],"breakdown":r["fire_dqf_gt0_breakdown"]} for r in full if r["fires_candidates"]["fire_dqf_gt0"]>0],
 "mismatch_consistent_files":[{"file":r["file"],"stored":r["stored_fires_detected"],"cands":r["fires_candidates"]} for r in cons_fires if r["fires_candidates"]["dq0_fireclasses"]!=r["stored_fires_detected"]],
 "m4_files_in_sample":sum(1 for r in full if "-M4_" in r["file"])}
# ---- percent attrs
MASKMAP={"percent_good_fire_pixel_or_temporally_filtered_good_fire_pixel":(10,30),
"percent_saturated_fire_pixel_or_temporally_filtered_saturated_fire_pixel":(11,31),
"percent_cloud_contaminated_fire_pixel_or_temporally_filtered_cloud_contaminated_fire_pixel":(12,32),
"percent_high_probability_fire_pixel_or_temporally_filtered_high_probability_fire_pixel":(13,33),
"percent_medium_probability_fire_pixel_or_temporally_filtered_medium_probability_fire_pixel":(14,34),
"percent_low_probability_fire_pixel_or_temporally_filtered_low_probability_fire_pixel":(15,35)}
DQFMAP={"percent_good_quality_fire_pixel_qf":0,"percent_good_quality_fire_free_land_pixel_qf":1,
"percent_invalid_due_to_opaque_cloud_pixel_qf":2,
"percent_invalid_due_to_surface_type_or_sunglint_or_LZA_threshold_exceeded_or_off_earth_or_missing_input_data_qf":3,
"percent_invalid_due_to_bad_input_data_qf":4,"percent_invalid_due_to_algorithm_failure_qf":5}
pct={}
for denom_name,denomf in [("produced_mask_ne40",lambda r:r["produced_mask_ne40"]),("total_grid",lambda r:r["grid"]),("produced_ne40_nefill",lambda r:r["produced_mask_ne40_nefill"])]:
    for kind in ("mask","dqf"):
        maxrel=0; maxulp=0; nattr=0; exact_within_half_ulp=0
        for r in full:
            den=denomf(r)
            attrs=r["mask_percent_attrs"] if kind=="mask" else r["dqf_percent_attrs"]
            mp=MASKMAP if kind=="mask" else DQFMAP
            for a,stored in attrs.items():
                if a not in mp: continue
                num=sum(r["mask_hist"].get(str(c),0) for c in mp[a]) if kind=="mask" else r["dqf_hist"].get(str(mp[a]),0)
                frac=num/den if den else 0
                nattr+=1
                if frac>0 or stored>0: maxrel=max(maxrel,abs(stored-frac)/max(frac,stored,1e-30))
                hul=half_ulp_f32(stored)
                if hul>0: maxulp=max(maxulp,abs(stored-frac)/hul)
                if abs(stored-frac)<=hul: exact_within_half_ulp+=1
        pct[f"{kind}__{denom_name}"]={"n_attr_checks":nattr,"max_rel_diff":maxrel,"max_diff_in_stored_half_ulps":maxulp,"within_half_ulp":f"{exact_within_half_ulp}/{nattr}"}
S["percent_attrs"]=pct
# ---- singleton/empty encodings: scalar scan by era x count stratum
enc={}
for q in ("temperature","area","power"):
    enc[q]={}
    for era in ("pre_DO15","boundary_pm7d","post_DO15","unknown"):
        for strat,label in [(0,"count0"),(1,"count1")]:
            c=Counter(r[q+"_std_class"] for r in scan if "error" not in r and r.get("era")==era and r[q+"_count"]==strat)
            if c: enc[q][f"{era}_{label}"]=dict(c)
        c=Counter(r[q+"_std_class"] for r in scan if "error" not in r and r.get("era")==era and r[q+"_count"]>1)
        if c: enc[q][f"{era}_count_gt1"]=dict(c)
S["std_encodings_scalar_scan_n3300"]=enc
S["scalar_scan"]={"n":len(scan),"temp_outlier_nonzero_files":[r["file"] for r in scan if "error" not in r and r["temperature_outlier"]!=0][:20],
 "temp_outlier_nonzero_n":sum(1 for r in scan if "error" not in r and r["temperature_outlier"]!=0),
 "area_outlier_eq_count_n":sum(1 for r in scan if "error" not in r and r["area_outlier"]==r["area_count"]),
 "power_outlier_dist_sample":Counter(r["power_outlier"] for r in scan if "error" not in r).most_common(5)}
# singleton examples per era
S["singleton_examples"]={}
for q in ("temperature","area","power"):
    lst=[]
    for era in ("pre_DO15","boundary_pm7d","post_DO15"):
        ex=[{"file":r["file"],"count":r[q+"_count"],"std":r[q+"_std"],"class":r[q+"_std_class"]} for r in scan if "error" not in r and r.get("era")==era and r[q+"_count"]==1][:3]
        lst.append({era:ex})
    S["singleton_examples"][q]=lst
(HERE/"fdcc_summary.json").write_text(json.dumps(S,indent=1))
(HERE/"fdcc_summary.txt").write_text(json.dumps(S,indent=1))
print(json.dumps({k:S[k] for k in S if k.startswith("std_")},indent=1))
print(json.dumps(S["fires"],indent=1)[:3000])
print(json.dumps(S["percent_attrs"],indent=1))
print(json.dumps(S["std_encodings_scalar_scan_n3300"],indent=1))
print(S["temp_values"], S["scalar_scan"]["temp_outlier_nonzero_n"], S["scalar_scan"]["area_outlier_eq_count_n"])
