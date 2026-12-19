"""RRQPE total_rain_volume -999 -> NaN pinpoint in 2026 doy166-191 gap.
S3 listing (noaa-goes19) + full-file scalar probe per sampled slot (1.5MB each,
budget-tracked). Binary search day -> hour -> slot. Stop: first flip + confirming pair.
Output rrqpe_s3_boundary.json ; temp downloads deleted after scalar read."""
import json, math, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
import netCDF4, numpy as np
BUCKET="https://noaa-goes19.s3.amazonaws.com"
OUT=Path(__file__).with_name("rrqpe_s3_boundary.json")
TMP=Path(__file__).with_name("rrqpe_s3_tmp.nc")
UA={"User-Agent":"laneA-investigation"}
NS={"s":"http://s3.amazonaws.com/doc/2006-03-01/"}
probes=[]; total_bytes=0
def lst(prefix, maxkeys=1000):
    q=urllib.parse.urlencode({"list-type":"2","prefix":prefix,"max-keys":str(maxkeys)})
    req=urllib.request.Request(f"{BUCKET}/?{q}",headers=UA)
    with urllib.request.urlopen(req,timeout=120) as r: root=ET.fromstring(r.read())
    return [c.findtext("s:Key",namespaces=NS) for c in root.findall(".//s:Contents",NS)]
def volclass(x):
    if math.isnan(x): return "nan"
    if x==-999.0: return "fill-999"
    return "numeric"
def probe(key):
    global total_bytes
    url=f"{BUCKET}/{urllib.parse.quote(key)}"
    req=urllib.request.Request(url,headers=UA)
    with urllib.request.urlopen(req,timeout=300) as r:
        data=r.read()
    total_bytes+=len(data)
    TMP.write_bytes(data)
    try:
        with netCDF4.Dataset(str(TMP)) as ds:
            for v in ds.variables.values(): v.set_auto_maskandscale(False)
            vv=ds.variables["total_rain_volume"]; vv.set_auto_maskandscale(False)
            vol=float(np.asarray(vv[...]).reshape(-1)[0])
            # also record other scalar classes for era-marker reliability
            extra={}
            for n in ("minimum_rainfall_rate","mean_rainfall_rate","standard_deviation_rainfall_rate"):
                if n in ds.variables:
                    x=float(np.asarray(ds.variables[n][...]).reshape(-1)[0])
                    extra[n]=("nan" if math.isnan(x) else x)
            sr=str(ds.getncattr("spatial_resolution")) if "spatial_resolution" in ds.ncattrs() else None
    finally:
        TMP.unlink(missing_ok=True)
    rec={"key":key,"vol_class":volclass(vol),"vol":(vol if not math.isnan(vol) else "nan"),"extra_scalars":extra,"spatial_resolution":sr,"bytes":len(data)}
    probes.append(rec); print(rec["key"].split("/")[-1][:60], rec["vol_class"], flush=True)
    return rec
def day_keys(doy,hour=0):
    return lst(f"ABI-L2-RRQPEF/2026/{doy:03d}/{hour:02d}/")
def first_slot(doy):
    for h in range(24):
        ks=day_keys(doy,h)
        if ks: return ks[0]
    return None
# known brackets from local scan: doy166 last slot -999 (2026-06-15 18:30 sampled; stream continues), doy191 03:00 nan
lo,hi=166,191  # lo day has -999 somewhere (last local), hi day has nan at 03:00
# probe first slot of hi day to confirm nan-at-start?
# binary search day where first slot flips
# invariant: day lo contains -999 at its start-ish; we probe first slots.
# First verify day166 first slot and day191 first slot
r166=probe(first_slot(166)); r191=probe(first_slot(191))
assert r166["vol_class"]=="fill-999" and r191["vol_class"]=="nan", (r166,r191)
a,b=166,191
while b-a>1:
    m=(a+b)//2; r=probe(first_slot(m))
    if r["vol_class"]=="fill-999": a=m
    else: b=m
print("transition day: last -999 day",a,"first nan day",b)
# within day a: find last -999 slot (binary search by hour then slot)
keys_a=[]
for h in range(24): keys_a+=day_keys(a,h)
# keys sorted by listing order per hour; slot order = key sensing time lexical
keys_a=sorted(keys_a)
# binary search index
lo_i,hi_i=0,len(keys_a)-1  # invariant keys_a[lo_i] -999 (probe), find first nan in day a if any; else transition next day start
ra=probe(keys_a[0]); 
# check last slot of day a
rlast=probe(keys_a[-1])
if rlast["vol_class"]=="fill-999":
    trans_day=b
    keys_b=[]
    for h in range(24): keys_b+=day_keys(b,h)
    keys_b=sorted(keys_b)
    lo_i,hi_i=0,len(keys_b)-1
    rfirst=probe(keys_b[0])
    # binary search first nan in day b
    # invariant: index lo_i-1 is -999 or none; use standard lower_bound probes
    lo_b,hi_b=0,len(keys_b)-1
    # find first nan
    left,right=0,len(keys_b)-1
    found=None
    while left<=right:
        mid=(left+right)//2; r=probe(keys_b[mid])
        if r["vol_class"]=="nan": found=mid; right=mid-1
        else: left=mid+1
    first_nan_idx=found
    last_fill_idx=first_nan_idx-1
    print("day",b,"first nan idx",first_nan_idx, keys_b[first_nan_idx] if found is not None else None)
    # confirming pair: probe neighbours if not already adjacent probed
    if last_fill_idx>=0: probe(keys_b[last_fill_idx] if probes[-1]["key"]!=keys_b[last_fill_idx] else keys_b[last_fill_idx])
    if first_nan_idx+1<len(keys_b): probe(keys_b[first_nan_idx+1])
    result={"transition_day":b,"first_nan_key":keys_b[first_nan_idx],"last_fill_key":keys_b[last_fill_idx] if last_fill_idx>=0 else keys_a[-1]}
else:
    left,right=0,len(keys_a)-1; found=None
    while left<=right:
        mid=(left+right)//2; r=probe(keys_a[mid])
        if r["vol_class"]=="nan": found=mid; right=mid-1
        else: left=mid+1
    result={"transition_day":a,"first_nan_key":keys_a[found],"last_fill_key":keys_a[found-1]}
    if found+1<len(keys_a): probe(keys_a[found+1])
    if found-2>=0: probe(keys_a[found-2])
OUT.write_text(json.dumps({"probes":probes,"result":result,"total_download_bytes":total_bytes},indent=1))
print("RESULT",result,"bytes",total_bytes,"nprobes",len(probes))
