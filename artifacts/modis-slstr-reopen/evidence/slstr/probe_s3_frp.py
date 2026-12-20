#!/usr/bin/env python3
import json, urllib.request, urllib.parse, urllib.error, pathlib, hashlib, hmac, datetime
ROOT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies"); OUT=ROOT/"artifacts/modis-slstr-reopen/evidence/slstr"
def load_env():
    d={}
    for line in (ROOT/".env").read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k,v=line.split("=",1); d[k.strip()]=v.strip().strip('"').strip("'")
    return d
env=load_env()
# token for alternate-host probe
data=urllib.parse.urlencode({"grant_type":"client_credentials","client_id":env["CDSE_CLIENT_ID"],"client_secret":env["CDSE_CLIENT_SECRET"]}).encode()
req=urllib.request.Request("https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",data=data,headers={"Content-Type":"application/x-www-form-urlencoded"},method="POST")
with urllib.request.urlopen(req,timeout=60) as r: token=json.loads(r.read().decode())["access_token"]
old="0a9798ab-9366-4fa3-80e7-eaae981d7dcf"
records={}
for host in ("download.dataspace.copernicus.eu","data.dataspace.copernicus.eu"):
    url=f"https://{host}/odata/v1/Products({old})/$value"
    req=urllib.request.Request(url,headers={"Authorization":f"Bearer {token}","Range":"bytes=0-1023"})
    try:
        with urllib.request.urlopen(req,timeout=45) as r: body=r.read(2048); st=r.status; hd=dict(r.headers)
    except urllib.error.HTTPError as e: body=e.read(2048); st=e.code; hd=dict(e.headers)
    except Exception as e: body=str(e).encode(); st=None; hd={}
    records[f"host_{host}"]={"url":url,"status":st,"content_range":hd.get("Content-Range"),"preview":body[:300].decode("utf-8","replace") if st not in (200,206) else body[:16].hex()}
    print(host,st,records[f"host_{host}"]["preview"][:200])

AK=env["CDSE_S3_ACCESS_KEY"]; SK=env["CDSE_S3_SECRET_KEY"]
def s3_get(path, region="default", extra_headers=None, method="GET"):
    host="eodata.dataspace.copernicus.eu"
    now=datetime.datetime.now(datetime.timezone.utc); amzdate=now.strftime("%Y%m%dT%H%M%SZ"); datestamp=now.strftime("%Y%m%d")
    ph=hashlib.sha256(b"").hexdigest()
    headers={"host":host,"x-amz-content-sha256":ph,"x-amz-date":amzdate}
    if extra_headers: headers.update(extra_headers)
    signed=";".join(sorted(headers.keys()))
    canon_h="".join(f"{k}:{headers[k]}\n" for k in sorted(headers.keys()))
    canon=f"{method}\n{path}\n\n{canon_h}\n{signed}\n{ph}"
    scope=f"{datestamp}/{region}/s3/aws4_request"
    sts=f"AWS4-HMAC-SHA256\n{amzdate}\n{scope}\n{hashlib.sha256(canon.encode()).hexdigest()}"
    def hm(k,m): return hmac.new(k,m.encode(),hashlib.sha256).digest()
    k=hm(("AWS4"+SK).encode(),datestamp); k=hm(k,region); k=hm(k,"s3"); k=hm(k,"aws4_request")
    sig=hmac.new(k,sts.encode(),hashlib.sha256).hexdigest()
    auth=f"AWS4-HMAC-SHA256 Credential={AK}/{scope}, SignedHeaders={signed}, Signature={sig}"
    h=dict(headers); h["Authorization"]=auth
    if extra_headers:
        for k2 in extra_headers: h[k2]=extra_headers[k2]
    req=urllib.request.Request(f"https://{host}{path}",method=method,headers=h)
    try:
        with urllib.request.urlopen(req,timeout=90) as r:
            return r.status,dict(r.headers),r.read()
    except urllib.error.HTTPError as e:
        return e.code,dict(e.headers),e.read(8192)
    except Exception as e:
        return None,{},f"{type(e).__name__}: {e}".encode()

sen3="S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3"
prefix=f"/eodata/Sentinel-3/SLSTR/SL_2_FRP___/2020/11/17/{sen3}"
for fname in ("FRP_in.nc","xfdumanifest.xml"):
    path="/".join(urllib.parse.quote(p,safe="") for p in f"{prefix}/{fname}".split("/"))
    st,hd,body=s3_get(path,extra_headers={"Range":"bytes=0-1023"})
    # NOTE Range not in signed headers - server may ignore; body may be full file. Only keep 1KB preview in records/probe.
    records[f"s3_{fname}"]={"path":f"{prefix}/{fname}","status":st,"content_range":hd.get("Content-Range"),"content_length_hdr":hd.get("Content-Length"),"etag_present":bool(hd.get("ETag")),"accept_ranges":hd.get("Accept-Ranges"),"bytes_read":len(body),"prefix_hex":body[:16].hex(),"preview":body[:300].decode("utf-8","replace") if st not in (200,206) else ""}
    print(fname,st,hd.get("Content-Range"),hd.get("Content-Length"),len(body),body[:16].hex())
(OUT/"s3_frp_probe.json").write_text(json.dumps(records,indent=2))
print("wrote (probe bodies discarded, not saved)")
