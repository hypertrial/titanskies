#!/usr/bin/env python3
"""Supplemental same-product download: P2 FRP_an.nc + FRP_bn.nc via S3 (nbFire_an=8 in manifest). Still 2 products total."""
import json, urllib.request, urllib.parse, pathlib, hashlib, hmac, datetime, sys
ROOT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies"); OUT=ROOT/"artifacts/modis-slstr-reopen/evidence/slstr"
sys.path.insert(0,str(OUT/"pylibs"))
import blake3 as b3mod
def load_env():
    d={}
    for line in (ROOT/".env").read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k,v=line.split("=",1); d[k.strip()]=v.strip().strip('"').strip("'")
    return d
env=load_env(); AK=env["CDSE_S3_ACCESS_KEY"]; SK=env["CDSE_S3_SECRET_KEY"]
def s3_get(path):
    host="eodata.dataspace.copernicus.eu"; region="default"
    now=datetime.datetime.now(datetime.timezone.utc); amzdate=now.strftime("%Y%m%dT%H%M%SZ"); datestamp=now.strftime("%Y%m%d")
    ph=hashlib.sha256(b"").hexdigest()
    headers={"host":host,"x-amz-content-sha256":ph,"x-amz-date":amzdate}
    signed=";".join(sorted(headers)); canon_h="".join(f"{k}:{headers[k]}\n" for k in sorted(headers))
    canon=f"GET\n{path}\n\n{canon_h}\n{signed}\n{ph}"; scope=f"{datestamp}/{region}/s3/aws4_request"
    sts=f"AWS4-HMAC-SHA256\n{amzdate}\n{scope}\n{hashlib.sha256(canon.encode()).hexdigest()}"
    def hm(k,m): return hmac.new(k,m.encode(),hashlib.sha256).digest()
    k=hm(("AWS4"+SK).encode(),datestamp); k=hm(k,region); k=hm(k,"s3"); k=hm(k,"aws4_request")
    sig=hmac.new(k,sts.encode(),hashlib.sha256).hexdigest()
    h=dict(headers); h["Authorization"]=f"AWS4-HMAC-SHA256 Credential={AK}/{scope}, SignedHeaders={signed}, Signature={sig}"
    req=urllib.request.Request(f"https://{host}{path}",headers=h)
    with urllib.request.urlopen(req,timeout=180) as r: return r.status,dict(r.headers),r.read()
dl=json.loads((OUT/"download_record.json").read_text())
p=dl["products"]["P2_S3B_2026recent"]; s3path=p["s3path"]
dest=pathlib.Path(OUT/p["dest_dir"])
recs=[]; total=0
expmap={c["Name"]:c["ContentLength"] for c in p["nodes_children"]}
for fname in ("FRP_an.nc","FRP_bn.nc"):
    raw=f"{s3path}/{fname}"; epath="/".join(urllib.parse.quote(s,safe="") for s in raw.split("/"))
    st,hd,body=s3_get(epath); total+=len(body); (dest/fname).write_bytes(body)
    r={"file":fname,"http_status":st,"expected_from_nodes":expmap.get(fname),"downloaded_bytes":len(body),"size_match":len(body)==expmap.get(fname),"md5":hashlib.md5(body).hexdigest(),"blake2b256":hashlib.blake2b(body,digest_size=32).hexdigest(),"blake3":b3mod.blake3(body).hexdigest(),"md5_eq_odata_product":hashlib.md5(body).hexdigest()==[c["Value"] for c in p["checksum_odata"] if c["Algorithm"]=="MD5"][0]}
    recs.append(r); print(fname,st,len(body),r["md5"])
print("extra bytes",total)
(OUT/"download_extra_record.json").write_text(json.dumps({"product":"P2_S3B_2026recent","files":recs,"bytes":total},indent=2))
print("wrote")
