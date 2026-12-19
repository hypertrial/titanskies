import json, urllib.request, urllib.parse
from pathlib import Path
OUT=Path(__file__).resolve().parents[1]
UA={"User-Agent":"TitanSkies-LaneC-SLSTR/1.0"}
def get(u):
    req=urllib.request.Request(u,headers=UA)
    try:
        with urllib.request.urlopen(req,timeout=60) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
out={}
# full product entity (no $select) - checksum property if present
pid="0a9798ab-9366-4fa3-80e7-eaae981d7dcf"
u=f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({pid})"
st,b=get(u); out["product_full"]={"url":u,"status":st,"keys":list(json.loads(b).keys()) if st==200 else None,"body":json.loads(b) if st==200 else b[:500].decode('utf-8','replace')}
print("full product",st, out["product_full"].get("keys"))
if st==200: print(" checksum-ish:", {k:v for k,v in out["product_full"]["body"].items() if 'heck' in k or 'MD5' in str(type(v))})
# S5P comparison full product (scout verified checksum there)
u="https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter=contains(Name,'S5P_OFFL_L2__NO2')&$top=1"
st,b=get(u); d=json.loads(b) if st==200 else {}
out["s5p_full_first"]={"url":u,"status":st,"keys":list(d.get('value',[{}])[0].keys()) if d.get('value') else None,"checksum": d.get('value',[{}])[0].get('Checksum') if d.get('value') else None}
print("s5p",st,out["s5p_full_first"])
# Nodes traversal depth 1 (children of .SEN3)
name="S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3"
enc=urllib.parse.quote(name)
u=f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({pid})/Nodes({enc})/Nodes"
st,b=get(u); out["sen3_children"]={"url":u,"status":st,"body":json.loads(b) if st==200 else b[:600].decode('utf-8','replace')}
print("sen3 children",st)
if st==200:
    res=out["sen3_children"]["body"].get("result",[])
    print(" children:", [(c.get('Name'), c.get('ContentLength'), c.get('ChildrenNumber')) for c in res])
(OUT/"slstr"/"followup.json").write_text(json.dumps(out,indent=1))
