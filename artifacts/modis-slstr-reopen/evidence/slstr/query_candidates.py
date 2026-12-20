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
def get(url):
    req=urllib.request.Request(url,headers={"Accept":"application/json","Authorization":f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req,timeout=90) as r: return r.status,json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        b=e.read().decode("utf-8","replace")[:2000]
        try: return e.code,json.loads(b)
        except Exception: return e.code,{"raw":b}
records={}
base="https://catalogue.dataspace.copernicus.eu/odata/v1/Products?"
for sat in ("S3A","S3B"):
    for suffix,extra in [("namedesc",{"$orderby":"Name desc"}),("PlainNewestSkip",{})]:
        pass
    url=base+urllib.parse.urlencode({"$filter":f"contains(Name,'SL_2_FRP') and contains(Name,'{sat}')","$top":"50","$orderby":"Name desc","$select":"Name,Id,ContentLength,S3Path,ContentDate"})
    st,j=get(url); records[f"{sat}_namedesc50"]={"url":url,"status":st,"body":j}
    vals=j.get("value",[]) if isinstance(j,dict) else []
    print(sat,"namedesc",st,"n",len(vals))
    for v in vals[:3]: print(" newest",v.get("Name"),v.get("ContentLength"))
    if vals:
        sizes=sorted(vals,key=lambda x:x.get("ContentLength") or 10**18)
        for v in sizes[:3]: print(" smallest-in-page",v.get("Name"),v.get("ContentLength"))
    # also probe orderby ContentDate (may 400)
    url2=base+urllib.parse.urlencode({"$filter":f"contains(Name,'SL_2_FRP') and contains(Name,'{sat}')","$top":"5","$orderby":"ContentDate desc","$select":"Name,Id,ContentLength,ContentDate"})
    st2,j2=get(url2); records[f"{sat}_contentdate5"]={"url":url2,"status":st2,"body":j2}
    print(sat,"contentdate",st2, str(j2)[:400])
# Nodes children for old product (16 children detailed)
old="0a9798ab-9366-4fa3-80e7-eaae981d7dcf"; sen3="S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3"
url=f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({old})/Nodes({sen3})/Nodes"
st,j=get(url); records["old_nodes_children"]={"url":url,"status":st,"body":j}
print("old children",st)
res=j.get("result",[]) if isinstance(j,dict) else []
for c in res: print(" ",c.get("Name"),c.get("ContentLength"), "keys",sorted(c.keys()))
(OUT/"odata_candidates2.json").write_text(json.dumps(records,indent=2))
print("wrote odata_candidates2.json")
