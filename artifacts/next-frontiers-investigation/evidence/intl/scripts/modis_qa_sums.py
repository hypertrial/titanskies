import json, urllib.request, urllib.parse
from collections import Counter
from pathlib import Path
OUT=Path(__file__).resolve().parents[1]
UA={"User-Agent":"TitanSkies-LaneC-CMRSums/1.0"}
def granules(sn,prov,n=25):
    u="https://cmr.earthdata.nasa.gov/search/granules.umm_json?"+urllib.parse.urlencode({"short_name":sn,"provider":prov,"page_size":n})
    with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=60) as r: d=json.loads(r.read())
    rows=[]
    for i in d.get("items",[]):
        umm=i.get("umm",{}); attrs={a.get("Name"): (a.get("Values") or [None])[0] for a in (umm.get("AdditionalAttributes") or [])}
        rows.append({"ur":(umm.get("DataGranule") or {}).get("GranuleUR"),"attrs":attrs,
                     "checksum":(umm.get("DataGranule") or {}).get("ArchiveAndDistributionInformation")})
    return u,d.get("hits"),rows
out={}
for sn,prov in [("MOD14","LPCLOUD"),("MYD14","LPCLOUD"),("MOD35_L2","LAADS"),("MYD35_L2","LAADS")]:
    u,h,rows=granules(sn,prov)
    rec={"url":u,"hits":h,"n_sampled":len(rows),"rows":rows}
    if "14" in sn and "A1" not in sn:
        s1=Counter(); s2=Counter(); fp=[]
        for r in rows:
            a=r["attrs"]
            def iv(k):
                try: return int(a[k])
                except Exception: return None
            g,o,c,oth,fpix=iv("QAPERCENTGOODQUALITY"),iv("QAPERCENTOTHERQUALITY"),iv("QAPERCENTNOTPRODUCEDCLOUD"),iv("QAPERCENTNOTPRODUCEDOTHER"),iv("FIREPIXELS")
            if None not in (g,o): s1[g+o]+=1
            if None not in (c,oth): s2[c+oth]+=1
            if fpix is not None: fp.append(fpix)
        rec["good_plus_other_hist"]=dict(s1); rec["notprod_cloud_plus_other_hist"]=dict(s2)
        rec["firepixels_present"]=len(fp); rec["firepixels_range"]=[min(fp),max(fp)] if fp else None
        rec["n_rows_with_firepixels_attr"]=sum(1 for r in rows if "FIREPIXELS" in r["attrs"])
    else:
        s=Counter(); sums=[]
        for r in rows:
            a=r["attrs"]
            def fv(k):
                try: return float(a[k])
                except Exception: return None
            cl,cc,sr=fv("ClearPct250m"),fv("CloudCoverPct250m"),fv("SuccessfulRetrievalPct")
            if None not in (cl,cc): sums.append(round(cl+cc,2))
            if None not in (cl,cc,sr): s[round(cl+cc-sr,2)]+=1
        rec["clear_plus_cloud_minus_successful_hist"]=dict(s); rec["clear_plus_cloud_values_sample"]=sums[:25]
    out[sn]=rec; print(sn,"hits",h,"sampled",len(rows), {k:v for k,v in rec.items() if k not in ("rows","url")})
(OUT/"modis"/"qa_sums.json").write_text(json.dumps(out,indent=1))
