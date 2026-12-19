"""Percent_* attrs corrected analysis: denominator = #(Mask not in {40,-99}),
numerators Mask class pairs / DQF values. Era split pre/post DO15 cutoff:
pre writer rounds attrs to 1e-7 absolute grid (%.7f), post full float32.
Output percent_summary.json. Reads fdcc_full.json only."""
import json, numpy as np
from collections import Counter
from pathlib import Path
HERE=Path(__file__).parent
d=json.loads((HERE/"fdcc_full.json").read_text())["rows"]
MASKMAP={"percent_good_fire_pixel_or_temporally_filtered_good_fire_pixel":(10,30),"percent_saturated_fire_pixel_or_temporally_filtered_saturated_fire_pixel":(11,31),"percent_cloud_contaminated_fire_pixel_or_temporally_filtered_cloud_contaminated_fire_pixel":(12,32),"percent_high_probability_fire_pixel_or_temporally_filtered_high_probability_fire_pixel":(13,33),"percent_medium_probability_fire_pixel_or_temporally_filtered_medium_probability_fire_pixel":(14,34),"percent_low_probability_fire_pixel_or_temporally_filtered_low_probability_fire_pixel":(15,35)}
DQFMAP={"percent_good_quality_fire_pixel_qf":0,"percent_good_quality_fire_free_land_pixel_qf":1,"percent_invalid_due_to_opaque_cloud_pixel_qf":2,"percent_invalid_due_to_surface_type_or_sunglint_or_LZA_threshold_exceeded_or_off_earth_or_missing_input_data_qf":3,"percent_invalid_due_to_bad_input_data_qf":4,"percent_invalid_due_to_algorithm_failure_qf":5}
def hul(x): return float(np.spacing(np.float32(x)))/2 if x else 0.0
res={}
for era in ("pre_DO15","boundary_pm7d","post_DO15"):
    sub=[r for r in d if r["era"]==era]
    for kind in ("mask","dqf"):
        n=0; within_hul=0; within_grid=0; within_either=0; worst_hul=0; worst_grid=0; fails=[]
        for r in sub:
            den=r["produced_mask_ne40_nefill"]
            attrs=r["mask_percent_attrs"] if kind=="mask" else r["dqf_percent_attrs"]
            mp=MASKMAP if kind=="mask" else DQFMAP
            for a,stored in attrs.items():
                if a not in mp: continue
                num=sum(r["mask_hist"].get(str(c),0) for c in mp[a]) if kind=="mask" else r["dqf_hist"].get(str(mp[a]),0)
                frac=num/den
                n+=1; dh=abs(stored-frac)/hul(stored) if hul(stored)>0 else (0 if stored==frac else 1e9)
                dg=abs(stored-frac)/5e-8
                worst_hul=max(worst_hul,dh); worst_grid=max(worst_grid,dg)
                if dh<=1: within_hul+=1
                if dg<=1: within_grid+=1
                if dh<=1 or dg<=1: within_either+=1
                elif len(fails)<5: fails.append({"file":r["file"][:60],"attr":a[:40],"stored":stored,"frac":frac,"num":num,"den":den})
        res[f"{era}_{kind}"]={"n_files":len(sub),"n_attr_checks":n,"within_half_ulp":within_hul,"within_1e-7_grid_half":within_grid,"within_either":within_either,"worst_half_ulps":worst_hul,"worst_grid_halfunits":worst_grid,"sample_fails":fails}
print(json.dumps(res,indent=1))
(HERE/"percent_summary.json").write_text(json.dumps(res,indent=1))
