#!/usr/bin/env python3
"""Download FRP constituents for 2 SLSTR products via CDSE S3 (path-style).
Mint OIDC only to probe $value (audience failure documented). Never prints secrets/token."""
import json, urllib.request, urllib.parse, urllib.error, pathlib, hashlib, hmac, datetime, sys
ROOT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies"); OUT=ROOT/"artifacts/modis-slstr-reopen/evidence/slstr"
sys.path.insert(0,str(OUT/"pylibs"))
try:
    import blake3 as blake3mod
    HAVE_B3=True
except Exception:
    HAVE_B3=False
def load_env():
    d={}
    for line in (ROOT/".env").read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k,v=line.split("=",1); d[k.strip()]=v.strip().strip('"').strip("'")
    return d
env=load_env()
# mint (for $value probe + catalogue)
data=urllib.parse.urlencode({"grant_type":"client_credentials","client_id":env["CDSE_CLIENT_ID"],"client_secret":env["CDSE_CLIENT_SECRET"]}).encode()
req=urllib.request.Request("https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",data=data,headers={"Content-Type":"application/x-www-form-urlencoded"},method="POST")
with urllib.request.urlopen(req,timeout=60) as r:
    mj=json.loads(r.read().decode()); token=mj["access_token"]
print("mint 200 token_present True expires_in",mj.get("expires_in"))
def get_json(url):
    req=urllib.request.Request(url,headers={"Accept":"application/json","Authorization":f"Bearer {token}"})
    with urllib.request.urlopen(req,timeout=90) as r: return r.status,json.loads(r.read().decode())
def range_probe(url):
    req=urllib.request.Request(url,headers={"Authorization":f"Bearer {token}","Range":"bytes=0-1023"})
    try:
        with urllib.request.urlopen(req,timeout=60) as r: body=r.read(2048); return r.status,dict(r.headers),body
    except urllib.error.HTTPError as e: return e.code,dict(e.headers),e.read(2048)

AK=env["CDSE_S3_ACCESS_KEY"]; SK=env["CDSE_S3_SECRET_KEY"]
def s3_get(path):
    host="eodata.dataspace.copernicus.eu"; region="default"
    now=datetime.datetime.now(datetime.timezone.utc); amzdate=now.strftime("%Y%m%dT%H%M%SZ"); datestamp=now.strftime("%Y%m%d")
    ph=hashlib.sha256(b"").hexdigest()
    headers={"host":host,"x-amz-content-sha256":ph,"x-amz-date":amzdate}
    signed=";".join(sorted(headers)); canon_h="".join(f"{k}:{headers[k]}\n" for k in sorted(headers))
    canon=f"GET\n{path}\n\n{canon_h}\n{signed}\n{ph}"
    scope=f"{datestamp}/{region}/s3/aws4_request"
    sts=f"AWS4-HMAC-SHA256\n{amzdate}\n{scope}\n{hashlib.sha256(canon.encode()).hexdigest()}"
    def hm(k,m): return hmac.new(k,m.encode(),hashlib.sha256).digest()
    k=hm(("AWS4"+SK).encode(),datestamp); k=hm(k,region); k=hm(k,"s3"); k=hm(k,"aws4_request")
    sig=hmac.new(k,sts.encode(),hashlib.sha256).hexdigest()
    h=dict(headers); h["Authorization"]=f"AWS4-HMAC-SHA256 Credential={AK}/{scope}, SignedHeaders={signed}, Signature={sig}"
    req=urllib.request.Request(f"https://{host}{path}",headers=h)
    with urllib.request.urlopen(req,timeout=180) as r: return r.status,dict(r.headers),r.read()

products=[
 {"label":"P1_S3A_2020old","id":"0a9798ab-9366-4fa3-80e7-eaae981d7dcf"},
 {"label":"P2_S3B_2026recent","id":"8b51e3c3-8ee1-4fa1-b998-0f6c29924594"},
]
FILES=["FRP_in.nc","xfdumanifest.xml","flags_in.nc","indices_in.nc"]
ledger={"s3_body_bytes":0,"value_probe_bytes":0,"products":[]}
records={}
for p in products:
    pid=p["id"]
    st,full=get_json(f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({pid})")
    name=full["Name"]; s3path=full["S3Path"]; clen=full["ContentLength"]
    checks={c["Algorithm"]:c["Value"] for c in full.get("Checksum",[])}
    print(p["label"],name,clen,checks)
    # Nodes children
    sen3=name
    st2,nodes=get_json(f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({pid})/Nodes({sen3})/Nodes")
    children=nodes.get("result",[])
    child_inv=[{"Name":c["Name"],"ContentLength":c["ContentLength"]} for c in children]
    sum_cl=sum(c["ContentLength"] for c in children)
    print(" nodes",st2,"nchildren",len(children),"sumContentLength",sum_cl,"vs OData ContentLength",clen,"diff",clen-sum_cl)
    # $value range probe (1KB)
    dl=f"https://download.dataspace.copernicus.eu/odata/v1/Products({pid})/$value"
    vst,vhd,vbody=range_probe(dl); ledger["value_probe_bytes"]+=len(vbody)
    vprev=vbody[:400].decode("utf-8","replace") if vst not in (200,206) else vbody[:16].hex()
    print(" $value range probe",vst,vprev[:200])
    dest=OUT/"products"/p["label"]/sen3; dest.mkdir(parents=True,exist_ok=True)
    files_rec=[]
    for fname in FILES:
        exp=[c["ContentLength"] for c in children if c["Name"]==fname]
        exp=exp[0] if exp else None
        raw=f"{s3path}/{fname}"  # s3path starts /eodata/...
        epath="/".join(urllib.parse.quote(seg,safe="") for seg in raw.split("/"))
        st3,hd,body=s3_get(epath); ledger["s3_body_bytes"]+=len(body)
        (dest/fname).write_bytes(body)
        md5=hashlib.md5(body).hexdigest()
        b2=hashlib.blake2b(body,digest_size=32).hexdigest()
        b3=blake3mod.blake3(body).hexdigest() if HAVE_B3 else None
        rec={"file":fname,"s3_key_bucket":"eodata","s3_key":raw[len("/eodata/"):],"http_status":st3,"expected_from_nodes":exp,"downloaded_bytes":len(body),"size_match_nodes":(len(body)==exp) if exp is not None else None,"etag_header_present":bool(hd.get("ETag")),"md5":md5,"blake2b256":b2,"blake3":b3,
             "md5_eq_odata_product": md5==checks.get("MD5"),"blake2b256_eq_odata_blake3": b2==checks.get("BLAKE3"),"blake3_eq_odata_blake3": (b3==checks.get("BLAKE3")) if b3 else None}
        files_rec.append(rec); print(" ",fname,st3,len(body),"exp",exp,"md5match",rec["md5_eq_odata_product"],"b3match",rec["blake3_eq_odata_blake3"])
    prec={"label":p["label"],"id":pid,"name":name,"s3path":s3path,"content_length_odata":clen,"checksum_odata":full.get("Checksum"),"content_date":full.get("ContentDate"),"online":full.get("Online"),"nodes_children":child_inv,"nodes_sum_contentlength":sum_cl,"contentlength_minus_nodes_sum":clen-sum_cl,"value_range_probe":{"url":dl,"status":vst,"preview":vprev},"files":files_rec,"dest_dir":str(dest.relative_to(OUT))}
    records[p["label"]]=prec; ledger["products"].append({"label":p["label"],"name":name,"content_length":clen,"nodes_sum":sum_cl})
ledger["pip_download_note"]="h5py 2.9MiB + numpy 5.3MiB + blake3 (uv) ~9MB counted in report budget"
print("LEDGER",ledger)
(OUT/"download_record.json").write_text(json.dumps({"products":records,"ledger":ledger,"have_blake3":HAVE_B3},indent=2))
print("wrote download_record.json")
