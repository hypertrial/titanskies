#!/usr/bin/env python3
"""JWT aud inspection (aud only) + manual SigV4 S3 probes. Never prints keys/token."""
import json, urllib.request, urllib.parse, urllib.error, pathlib, base64, hashlib, hmac, datetime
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
with urllib.request.urlopen(req,timeout=60) as r: tok=json.loads(r.read().decode())["access_token"]
# decode payload aud/iss only
parts=tok.split(".")
def b64d(s): return base64.urlsafe_b64decode(s+"="*(-len(s)%4))
payload=json.loads(b64d(parts[1]))
print("jwt_aud:", payload.get("aud"), "iss:", payload.get("iss"), "scope:", payload.get("scope"))
records={"jwt_aud":payload.get("aud"),"jwt_iss":payload.get("iss"),"jwt_scope":payload.get("scope")}

AK=env.get("CDSE_S3_ACCESS_KEY",""); SK=env.get("CDSE_S3_SECRET_KEY","")
key="/eodata/Sentinel-3/SLSTR/SL_2_FRP___/2020/11/17/S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3"
def sign_get(host, path, region, method="GET"):
    now=datetime.datetime.now(datetime.timezone.utc)
    amzdate=now.strftime("%Y%m%dT%H%M%SZ"); datestamp=now.strftime("%Y%m%d")
    payload_hash=hashlib.sha256(b"").hexdigest()
    canon_headers=f"host:{host}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{amzdate}\n"
    signed="host;x-amz-content-sha256;x-amz-date"
    canon=f"{method}\n{path}\n\n{canon_headers}\n{signed}\n{payload_hash}"
    scope=f"{datestamp}/{region}/s3/aws4_request"
    sts=f"AWS4-HMAC-SHA256\n{amzdate}\n{scope}\n{hashlib.sha256(canon.encode()).hexdigest()}"
    def hm(k,m): return hmac.new(k,m.encode(),hashlib.sha256).digest()
    k=hm(("AWS4"+SK).encode(),datestamp); k=hm(k,region); k=hm(k,"s3"); k=hm(k,"aws4_request")
    sig=hmac.new(k,sts.encode(),hashlib.sha256).hexdigest()
    auth=f"AWS4-HMAC-SHA256 Credential={AK}/{scope}, SignedHeaders={signed}, Signature={sig}"
    url=f"https://{host}{path}"
    req=urllib.request.Request(url,method=method,headers={"x-amz-date":amzdate,"x-amz-content-sha256":payload_hash,"Authorization":auth,"Range":"bytes=0-1023"})
    try:
        with urllib.request.urlopen(req,timeout=60) as r:
            body=r.read(2048); return r.status,dict(r.headers),body
    except urllib.error.HTTPError as e:
        return e.code,dict(e.headers),e.read(4096)
    except Exception as e:
        return None,{},f"{type(e).__name__}: {e}".encode()

candidates=[
 ("eodata_host_path_eodata", "eodata.dataspace.copernicus.eu", key, "default"),
 ("eodata_host_path_eodata_useast", "eodata.dataspace.copernicus.eu", key, "us-east-1"),
 ("eodata_host_path_nobucket", "eodata.dataspace.copernicus.eu", key[len("/eodata"):], "default"),
 ("eodata_host_path_nobucket_useast", "eodata.dataspace.copernicus.eu", key[len("/eodata"):], "us-east-1"),
 ("s3dataspace_path_eodata", "s3.dataspace.copernicus.eu", key, "default"),
 ("eodata_virt", "eodata.eodata.dataspace.copernicus.eu", key[len("/eodata"):], "default"),
 ("eodata_host_path_eodata_eu", "eodata.dataspace.copernicus.eu", key, "eu-west-1"),
 ("eodata_host_path_eodata_e2", "eodata.dataspace.copernicus.eu", key, "eu-central-1"),
]
for label,host,path,region in candidates:
    # URL-encode path segments minimally (keep slashes)
    epath="/".join(urllib.parse.quote(p,safe="") for p in path.split("/"))
    # SigV4 canonical must use encoded path; keep as is for signing (dots fine)
    st,hd,body=sign_get(host,epath,region)
    preview=body[:600].decode("utf-8","replace") if st not in (200,206) else f"<{len(body)}B hex={body[:16].hex()}>"
    records[label]={"host":host,"path":path,"region":region,"status":st,"content_range":hd.get("Content-Range"),"content_length":hd.get("Content-Length"),"content_type":hd.get("Content-Type"),"preview":preview}
    print(label,st,hd.get("Content-Range"),preview[:300])
(OUT/"s3_probe.json").write_text(json.dumps(records,indent=2))
print("wrote")
