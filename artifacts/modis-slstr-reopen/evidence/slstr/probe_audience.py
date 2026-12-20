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
old="0a9798ab-9366-4fa3-80e7-eaae981d7dcf"
DL=f"https://download.dataspace.copernicus.eu/odata/v1/Products({old})/$value"
def mint(extra):
    form={"grant_type":"client_credentials","client_id":env["CDSE_CLIENT_ID"],"client_secret":env["CDSE_CLIENT_SECRET"]}
    form.update(extra)
    data=urllib.parse.urlencode(form).encode()
    req=urllib.request.Request("https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",data=data,headers={"Content-Type":"application/x-www-form-urlencoded"},method="POST")
    try:
        with urllib.request.urlopen(req,timeout=60) as r:
            j=json.loads(r.read().decode()); return r.status,j
    except urllib.error.HTTPError as e:
        b=e.read().decode("utf-8","replace")[:1000]
        try: return e.code,json.loads(b)
        except Exception: return e.code,{"raw":b}
def probe(token):
    req=urllib.request.Request(DL,headers={"Authorization":f"Bearer {token}","Range":"bytes=0-1023"})
    try:
        with urllib.request.urlopen(req,timeout=60) as r:
            body=r.read(2048); return r.status,dict(r.headers),body
    except urllib.error.HTTPError as e:
        return e.code,dict(e.headers),e.read(2048)
    except Exception as e:
        return None,{},str(e).encode()
variants={
 "baseline":{},
 "aud_download_host":{"audience":"download.dataspace.copernicus.eu"},
 "aud_download_odata":{"audience":"https://download.dataspace.copernicus.eu/odata/v1/Products"},
 "aud_dataspace":{"audience":"https://dataspace.copernicus.eu"},
 "aud_eodata":{"audience":"eodata"},
 "scope_openid":{"scope":"openid"},
}
records={}
for label,extra in variants.items():
    st,j=mint(extra)
    tok=j.get("access_token") if isinstance(j,dict) else None
    rec={"mint_status":st,"token_present":bool(tok),"expires_in":j.get("expires_in") if isinstance(j,dict) else None,"scope":j.get("scope") if isinstance(j,dict) else None,"mint_keys":sorted(j.keys()) if isinstance(j,dict) else [],"extra_keys":sorted(extra.keys())}
    if not tok:
        rec["mint_body"]=str(j)[:1000]
    else:
        pst,hd,body=probe(tok)
        rec.update({"dl_status":pst,"content_range":hd.get("Content-Range"),"accept_ranges":hd.get("Accept-Ranges"),"body_preview":body[:300].decode("utf-8","replace") if pst not in (200,206) else f"<{len(body)}B prefix_hex={body[:16].hex()}>"})
    records[label]=rec
    print(label,rec)
(OUT/"audience_probe.json").write_text(json.dumps(records,indent=2))
print("wrote")
