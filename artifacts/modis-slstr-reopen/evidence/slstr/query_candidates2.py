#!/usr/bin/env python3
import json, urllib.request, urllib.parse, urllib.error, pathlib
ROOT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies"); OUT=ROOT/"artifacts/modis-slstr-reopen/evidence/slstr"
def load_env():
    d={}
    for line in (ROOT/".env").read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k,v=line.split("=",1); d[k.strip()]=v.strip().strip('"').strip("'")
    return d
env=load_env()
data=urllib.parse.urlencode({"grant_type":"client_credentials","client_id":env["CDSE_CLIENT_ID"],"client_secret":env["CDSE_CLIENT_SECRET"]}).encode()
req=urllib.request.Request("https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",data=data,headers={"Content-Type":"application/x-www-form-urlencoded"},method="POST")
with urllib.request.urlopen(req,timeout=60) as r: token=json.loads(r.read())["access_token"]
print("token_present True")
def get(url):
    req=urllib.request.Request(url,headers={"Accept":"application/json","Authorization":f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req,timeout=45) as r: return r.status,json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        b=e.read().decode("utf-8","replace")[:2000]
        try: return e.code,json.loads(b)
        except Exception: return e.code,{"raw":b}
    except Exception as e:
        return None,{"error":f"{type(e).__name__}: {e}"}
records={}
base="https://catalogue.dataspace.copernicus.eu/odata/v1/Products?"
queries={
 "s3a_2026": "contains(Name,'S3A_SL_2_FRP____2026')",
 "s3b_2026": "contains(Name,'S3B_SL_2_FRP____2026')",
 "s3a_2025": "contains(Name,'S3A_SL_2_FRP____2025')",
 "s3b_2025": "contains(Name,'S3B_SL_2_FRP____2025')",
 "s3a_plain": "contains(Name,'SL_2_FRP') and contains(Name,'S3A')",
 "s3b_plain": "contains(Name,'SL_2_FRP') and contains(Name,'S3B')",
}
for label,filt in queries.items():
    url=base+urllib.parse.urlencode({"$filter":filt,"$top":"10","$select":"Name,Id,ContentLength,S3Path,ContentDate"})
    st,j=get(url); records[label]={"url":url,"status":st,"body":j}
    vals=j.get("value",[]) if isinstance(j,dict) else []
    print(label,st,"n",len(vals))
    for v in vals[:10]: print(" ",v.get("Name"),v.get("ContentLength"),v.get("Id"))
    if not vals: print("  body",str(j)[:500])
old="0a9798ab-9366-4fa3-80e7-eaae981d7dcf"; sen3="S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3"
url=f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({old})/Nodes({sen3})/Nodes"
st,j=get(url); records["old_nodes_children"]={"url":url,"status":st,"body":j}
print("old children",st)
for c in (j.get("result",[]) if isinstance(j,dict) else []):
    print(" ",c.get("Name"),c.get("ContentLength"),sorted(c.keys()))
    for k,v in c.items():
        if isinstance(v,(str,dict)): print("   ",k,str(v)[:300])
(OUT/"odata_candidates3.json").write_text(json.dumps(records,indent=2))
print("wrote")
