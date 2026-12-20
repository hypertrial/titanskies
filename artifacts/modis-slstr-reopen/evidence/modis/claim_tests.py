#!/usr/bin/env python3
"""Frozen claim tests for MODIS reopening sample. Exact Fraction/int arithmetic where decidable.
Reads data/*.hdf (pyhdf) + download_records.json. Writes claim_results.json. Prints verdict table.
Token never used here."""
import json, pathlib, re
from fractions import Fraction
import numpy as np
from pyhdf.SD import SD

EVID=pathlib.Path(__file__).parent; DATA=EVID/"data"

def dec(v): return v.decode("utf-8","replace") if isinstance(v,bytes) else v
def pvl_additional(core):
    out={}
    for m in re.finditer(r'ADDITIONALATTRIBUTENAME.*?VALUE\s*=\s*"([^"]+)"(?:(?!\n\s*OBJECT\s+=\s+ADDITIONALATTRIBUTENAME).*?)PARAMETERVALUE.*?VALUE\s*=\s*"?([^"\n]+)"?', str(core), re.S):
        out[m.group(1).strip()]=m.group(2).strip()
    return out
def Fnum(s): return Fraction(str(s).strip())
def pct(num, den): return Fraction(100*int(num), int(den)) if den else None
def floor_frac(fr): return fr.numerator//fr.denominator
def round2_pass(fr, stored):  # nearest, 2dp envelope +-0.005
    return fr is not None and abs(fr-stored) <= Fraction(1,200)
def fs(fr): return None if fr is None else f"{fr.numerator}/{fr.denominator}={float(fr):.6f}"

DL={r["file"]:r for r in json.loads((EVID/"download_records.json").read_text())["records"] if r.get("md5")}
results=[]

for p in sorted(DATA.glob("*.hdf")):
    name=p.name; dl=DL[name]; short=dl["short_name"]
    sd=SD(str(p)); ga={k:dec(v) for k,v in sd.attributes().items()}
    add=pvl_additional(ga.get("CoreMetadata.0",""))
    rec={"file":name,"short_name":short,"role":dl["role"],"url":dl["url"],"http_status":dl["http_status"],
         "etag_verbatim":dl["etag"],"size_bytes":dl["size_bytes"],"sha256":dl["sha256"],"md5":dl["md5"],
         "cmr_md5":dl["cmr_md5"],"cmr_attrs":dl["cmr_attrs"],"infile_additional_attrs":add}
    # provenance
    etag_hex=(dl["etag"] or "").strip('"')
    rec["provenance"]={"etag_form": ("multipart_suffix" if re.search(r"-\d+$", etag_hex) else ("single_32hex" if re.fullmatch(r"[0-9a-f]{32}", etag_hex) else "other")),
                      "etag_hex_part": etag_hex.split("-")[0],
                      "etag_hexpart_eq_md5": etag_hex.split("-")[0]==dl["md5"],
                      "file_md5_eq_cmr_md5": (dl["md5"]==dl["cmr_md5"] if dl["cmr_md5"] else None)}
    if short in ("MOD14","MYD14"):
        fm=sd.select("fire mask").get(); N=int(fm.size)
        counts={int(k):int(v) for k,v in zip(*np.unique(fm,return_counts=True))}
        c789=sum(counts.get(c,0) for c in (7,8,9)); c89=sum(counts.get(c,0) for c in (8,9))
        try: fplen=int(len(sd.select("FP_line").get()))
        except Exception: fplen=None
        storedF=int(add["FIREPIXELS"]); cmrF=dl["cmr_attrs"].get("FIREPIXELS")
        tests={}
        tests["FIREPIXELS_eq_count789"]={"stored_infile":storedF,"cmr":cmrF,"count789":c789,"count89":c89,"count9":counts.get(9,0),"fp_line_len":fplen,"infile_FirePix_attr":int(ga.get("FirePix")),"pass_exact": storedF==c789}
        def npc(num):
            fr=pct(num,N); st=int(add["QAPERCENTNOTPRODUCEDCLOUD"])
            return {"stored":st,"exact_pct":fs(fr),"floor":floor_frac(fr),"floor_pass":floor_frac(fr)==st}
        tests["NOTPRODUCEDCLOUD_class4_over_grid"]={"candidate":npc(counts.get(4,0)),"class4_count":counts.get(4,0)}
        npo={}
        for label,classes in [("classes012",[0,1,2]),("classes0126",[0,1,2,6])]:
            num=sum(counts.get(c,0) for c in classes); fr=pct(num,N); st=int(add["QAPERCENTNOTPRODUCEDOTHER"])
            npo[label]={"num":num,"exact_pct":fs(fr),"floor":floor_frac(fr),"stored":st,"floor_pass":floor_frac(fr)==st}
        uw=int(ga.get("UnknownWaterPix",0)); fr=pct(uw,N)
        npo["archive_UnknownWaterPix_over_grid"]={"num":uw,"exact_pct":fs(fr),"floor":floor_frac(fr),"stored":int(add["QAPERCENTNOTPRODUCEDOTHER"]),"floor_pass":floor_frac(fr)==int(add["QAPERCENTNOTPRODUCEDOTHER"])}
        tests["NOTPRODUCEDOTHER_candidates"]=npo
        tests["GOOD_OTHER_stored"]={"GOOD":int(add["QAPERCENTGOODQUALITY"]),"OTHER":int(add["QAPERCENTOTHERQUALITY"]),
            "note":"all sampled granules 100/0; no OTHER>0 case; split definition undecidable from sample",
            "produced_excl_cloud_missing": int(N-counts.get(4,0)-sum(counts.get(c,0) for c in (0,1,2))),
            "class6_count":counts.get(6,0)}
        tests["CMR_eq_infile"]={"FIREPIXELS": (cmrF is not None and int(cmrF)==storedF) if cmrF is not None else None,
                               "QA_CLOUD": (dl["cmr_attrs"].get("QAPERCENTNOTPRODUCEDCLOUD")==add["QAPERCENTNOTPRODUCEDCLOUD"]) if "QAPERCENTNOTPRODUCEDCLOUD" in dl["cmr_attrs"] else None}
        rec["shape"]=list(fm.shape); rec["firemask_counts"]=counts; rec["tests"]=tests
    else:
        cm=sd.select("Cloud_Mask").get().astype(np.uint8); b0=cm[0]
        det=(b0&1)==1; day=((b0>>3)&1)==1; qual=(b0>>1)&3; N1=int(b0.size)
        det_n=int(det.sum()); detday_n=int((det&day).sum())
        bits=np.stack([((cm[i]>>b)&1)==1 for i in (4,5) for b in range(8)])
        sub_det=bits[:,det] if det_n else bits[:, :0]
        def cand(num,den,stored_key):
            fr=pct(num,den); st=Fnum(add[stored_key])
            return {"num":int(num),"den":int(den),"exact_pct":fs(fr),"stored":str(st),"residual_pp":(float(fr-st) if fr is not None else None),"within_0.005pp":round2_pass(fr,st)}
        tests={}
        tests["SuccessfulRetrievalPct_det_over_grid"]=cand(det_n,N1,"SuccessfulRetrievalPct")
        tests["DayProcessedPct_detday_over_det"]=cand(detday_n,det_n,"DayProcessedPct")
        tests["NightProcessedPct"]=cand(det_n-detday_n,det_n,"NightProcessedPct")
        clear_stored=Fnum(add["ClearPct250m"])
        tests["ClearPct250m_candidates"]={
          "qual_ge2_detparents_over_det_sub": cand(int(((qual>=2)&det).sum()*16), det_n*16, "ClearPct250m"),
          "subbit1_over_det_sub": cand(int(sub_det.sum()) if det_n else 0, det_n*16, "ClearPct250m"),
          "subbit0_over_det_sub": cand(int((~sub_det).sum()) if det_n else 0, det_n*16, "ClearPct250m"),
          "qual_ge2_and_subbit1_over_det_sub": cand(int((bits[:,det&(qual>=2)]).sum()) if det_n else 0, det_n*16, "ClearPct250m"),
          "qual_ge2_over_all_sub": cand(int(((qual>=2)&det).sum()*16), N1*16, "ClearPct250m"),
          "qual_ge2_detdayparents_over_detday_sub": cand(int(((qual>=2)&det&day).sum()*16), detday_n*16, "ClearPct250m"),
        }
        tests["CloudCoverPct250m_candidate_qual_le1_over_det_sub"]=cand(int(((qual<=1)&det).sum()*16), det_n*16, "CloudCoverPct250m")
        tests["splits_VH_H_U_L"]={k:add.get(k) for k in ("VeryHighConfidentClearPct","HighConfidentClearPct","UncertainConfidentClearPct","LowConfidentClearPct")}
        tests["splits_sum"]=str(sum(Fnum(add[k]) for k in ("VeryHighConfidentClearPct","HighConfidentClearPct","UncertainConfidentClearPct","LowConfidentClearPct")))
        tests["qual_hist_among_det_pct"]={str(q):fs(pct(int(((qual==q)&det).sum()),det_n)) for q in range(4)}
        tests["Clear_plus_Cloud_stored"]=str(Fnum(add["ClearPct250m"])+Fnum(add["CloudCoverPct250m"]))
        try:
            sz=sd.select("Solar_Zenith").get().astype(float); szv=sz[sz>-1000]
            sza_min=float(szv.min()/100.0) if szv.size else None
        except Exception: sza_min=None
        tests["solar_zenith_min_deg_scaled01"]=sza_min
        tests["CMR_eq_infile"]={k:(dl["cmr_attrs"].get(k) is not None and Fnum(dl["cmr_attrs"][k])==Fnum(add[k])) for k in ("ClearPct250m","CloudCoverPct250m","SuccessfulRetrievalPct")}
        rec["shape_lines_cols"]=list(b0.shape); rec["N1_grid"]=N1; rec["det_count"]=det_n; rec["detday_count"]=detday_n
        rec["tests"]=tests
    sd.end(); results.append(rec)
    print(name, "done")

out={"library_probe":{"pyhdf":"0.11.7 installed into repo .venv via `uv pip install --python .venv/bin/python pyhdf` (venv only; pyproject/uv.lock untouched); reads all 12/12 files","netCDF4":"reads 11/12 (HDF error on MOD14.A2026001.1700)","rasterio/GDAL-3.12.2":"fails: not recognized as supported format (no HDF4 driver in wheel)"},"files":results}
(EVID/"claim_results.json").write_text(json.dumps(out,indent=1))
print("wrote claim_results.json")

# summary prints
for r in results:
    t=r["tests"]
    if r["short_name"] in ("MOD14","MYD14"):
        print(r["file"][:30], "FIRE789pass",t["FIREPIXELS_eq_count789"]["pass_exact"],"NPCfloorpass",t["NOTPRODUCEDCLOUD_class4_over_grid"]["candidate"]["floor_pass"],"NPO012pass",t["NOTPRODUCEDOTHER_candidates"]["classes012"]["floor_pass"],"GOOD",t["GOOD_OTHER_stored"]["GOOD"])
    else:
        print(r["file"][:30], "SuccPass",t["SuccessfulRetrievalPct_det_over_grid"]["within_0.005pp"],"DayPass",t["DayProcessedPct_detday_over_det"]["within_0.005pp"],"ClearQualResid",t["ClearPct250m_candidates"]["qual_ge2_detparents_over_det_sub"]["residual_pp"],"provMD5",r["provenance"]["file_md5_eq_cmr_md5"],r["provenance"]["etag_form"])
