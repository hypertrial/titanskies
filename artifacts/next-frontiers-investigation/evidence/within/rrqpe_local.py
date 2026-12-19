"""Lane A RRQPE local: (1) scalar scan all 672 cached files: total_rain_volume
class by sensing time (era boundaries/gaps). (2) exact definition test on >=16
pre-DO15 numeric files: uncapped good&DN>=656 vs capped<100 vs positive/anyDQF.
Output rrqpe_local.json"""
import glob, json, math, re
from collections import Counter
from datetime import datetime, timezone, timedelta
from fractions import Fraction
from pathlib import Path
import netCDF4, numpy as np
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).with_name("rrqpe_local.json")
def F32(x): return Fraction(float(np.float32(float(x))))
def parse(fname):
    m=re.search(r'_G(\d+)_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})',fname)
    if not m: return None
    return datetime(int(m.group(2)),1,1,tzinfo=timezone.utc)+timedelta(days=int(m.group(3))-1,hours=int(m.group(4)),minutes=int(m.group(5)),seconds=int(m.group(6)))
def scalar(ds,n):
    v=ds.variables[n]; v.set_auto_maskandscale(False); return float(np.asarray(v[...]).reshape(-1)[0])
def volclass(x):
    if math.isnan(x): return "nan"
    if x==-999.0: return "fill-999"
    return "numeric"
files=sorted(glob.glob(str(ROOT/".cache/rrqpe-audit/files/*.nc")))
scan=[]
for f in files:
    dt=parse(Path(f).name)
    with netCDF4.Dataset(f) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        vol=scalar(ds,"total_rain_volume")
        scan.append({"file":Path(f).name,"sensing":dt.isoformat() if dt else None,"vol_class":volclass(vol),
                     "vol":(vol if not math.isnan(vol) else "nan"),
                     "spatial_resolution":str(ds.getncattr("spatial_resolution")) if "spatial_resolution" in ds.ncattrs() else None})
print("scan",len(scan),Counter(r["vol_class"] for r in scan))
# era summaries
by={}
for r in scan: by.setdefault(r["vol_class"],[]).append(r)
era={}
for k,v in by.items():
    v2=sorted(v,key=lambda r:r["sensing"] or "")
    era[k]={"n":len(v2),"first":v2[0]["sensing"],"last":v2[-1]["sensing"],"first_file":v2[0]["file"],"last_file":v2[-1]["file"]}
print(json.dumps(era,indent=1))
# gaps between consecutive sorted scan entries around transitions
srt=sorted(scan,key=lambda r:r["sensing"] or "")
trans=[]
for a,b in zip(srt,srt[1:]):
    if a["vol_class"]!=b["vol_class"]:
        trans.append({"from":a["vol_class"],"to":b["vol_class"],"last_prev":a["sensing"],"first_next":b["sensing"],"gap_hours":(parse(b["file"])-parse(a["file"])).total_seconds()/3600})
print("transitions",trans)
# definition test: >=16 pre-DO15 numeric, evenly spaced among numeric sorted
numeric=sorted([r for r in scan if r["vol_class"]=="numeric"],key=lambda r:r["sensing"])
idx=np.linspace(0,len(numeric)-1,20).astype(int)
picks=[numeric[int(i)] for i in idx]
rows=[]
for r in picks:
    f=str(ROOT/".cache/rrqpe-audit/files"/r["file"])
    with netCDF4.Dataset(f) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        dn=np.asarray(ds.variables["RRQPE"][...]).astype(np.int64)
        dqf=np.asarray(ds.variables["DQF"][...]).astype(np.int64)
        var=ds.variables["RRQPE"]; scale=F32(var.getncattr("scale_factor")); off=F32(var.getncattr("add_offset"))
        stored=F32(r["vol"])
    # DN hist per DQF-good subset
    def ssum(mask):
        h=np.bincount(dn[mask & (dn!=65535)],minlength=65536)
        tot_dn=int(sum(int(i)*int(c) for i,c in enumerate(h.tolist()) if c))
        n=int(sum(int(c) for c in h.tolist()))
        return n, Fraction(tot_dn)*scale+Fraction(n)*off
    good=(dqf==0)
    dn_rain_min=math.floor((Fraction(1)-off)/scale)+1  # 656 expected
    dn100_min=math.ceil((Fraction(100)-off)/scale)    # first DN with rate>=100
    cands={}
    specs={
      "uncapped_good_dn>=rainmin": good&(dn>=dn_rain_min),
      "capped_good_rain<=dn<100": good&(dn>=dn_rain_min)&(dn<dn100_min),
      "positive_good_dn>0": good&(dn>0),
      "uncapped_anydqf_dn>=rainmin": (dn>=dn_rain_min),
      "uncapped_good_dn>=rainmin_rate<=1_incl?dn>=655": good&(dn>=dn_rain_min-1),
    }
    for name,m in specs.items():
        n,s=ssum(m); cands[name]={"n":n,"sum_str":str(s),"sum_float":float(s),
            "diff":float(stored-s),"rel_diff":(float((stored-s)/s) if s else None),
            "quant_bound_nstep_half":str(Fraction(n)*scale/2),"diff_over_bound":(float(abs(stored-s)/(Fraction(n)*scale/2)) if n and scale else None)}
    rows.append({"file":r["file"],"sensing":r["sensing"],"stored_vol":str(stored),"scale":str(scale),"offset":str(off),
                 "dn_rain_min":dn_rain_min,"dn100_min":dn100_min,"candidates":cands})
    print(r["file"][:55], "stored",float(stored), {k:(round(v['rel_diff'],8) if v['rel_diff'] is not None else None) for k,v in cands.items()})
OUT.write_text(json.dumps({"scan_count":len(scan),"era":era,"transitions":trans,"definition_rows":rows},indent=1))
print("wrote",OUT)
