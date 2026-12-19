import json, urllib.request, urllib.parse
from pathlib import Path
OUT=Path(__file__).resolve().parents[1]
UA={"User-Agent":"TitanSkies-LaneC-L8ref/1.0"}
def req(url,method="GET",data=None,headers=None):
    r=urllib.request.Request(url,method=method,data=data,headers={**UA,**(headers or {})})
    with urllib.request.urlopen(r,timeout=90) as resp: return resp.status, dict(resp.headers), resp.read()
body=json.dumps({"collections":["landsat-c2-l2"],"datetime":"2024-07-01T00:00:00Z/2024-07-31T00:00:00Z","limit":50}).encode()
st,hd,b=req("https://planetarycomputer.microsoft.com/api/stac/v1/search",method="POST",data=body,headers={"Content-Type":"application/json"})
feats=[f for f in json.loads(b)["features"] if str(f.get("properties",{}).get("platform","")).startswith("landsat-8") and f["id"].startswith("LC08_L2SP")]
f=feats[0]; print("L8 scene",f["id"])
href=f["assets"]["mtl.txt"]["href"]
u="https://planetarycomputer.microsoft.com/api/sas/v1/sign?"+urllib.parse.urlencode({"href":href})
st,hd,b=req(u); signed=json.loads(b)["href"]
st,hd,b=req(signed)
def parse(text):
    d={}
    for line in text.splitlines():
        line=line.strip()
        if "=" in line and not line.startswith(("GROUP","END")):
            k,v=line.split("=",1); d[k.strip()]=v.strip().strip('"')
    return d
l8=parse(b.decode("utf-8","replace"))
(OUT/"landsat9"/f"{f['id']}_MTL.txt").write_bytes(b)
rec={"l8_item_id":f["id"],"l8_mtl_keys":sorted(l8.keys()),"fields":{k:l8.get(k) for k in ("LANDSAT_PRODUCT_ID","SPACECRAFT_ID","SENSOR_ID","CLOUD_COVER","PROCESSING_LEVEL")}}
# diff vs each L9 MTL saved
for p in sorted((OUT/"landsat9").glob("LC09_*_MTL.txt")):
    l9=parse(p.read_text())
    rec[p.name]={"only_in_L9":sorted(set(l9)-set(l8)),"only_in_L8":sorted(set(l8)-set(l9)),
                 "spacecraft":l9.get("SPACECRAFT_ID"),"sensor":l9.get("SENSOR_ID")}
    print(p.name,"onlyL9",rec[p.name]["only_in_L9"],"onlyL8",rec[p.name]["only_in_L8"])
(OUT/"landsat9"/"landsat8_ref_diff.json").write_text(json.dumps(rec,indent=1))
print({k:rec["fields"][k] for k in rec["fields"]})
