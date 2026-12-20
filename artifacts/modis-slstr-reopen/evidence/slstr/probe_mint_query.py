#!/usr/bin/env python3
"""Mint CDSE token + query SL_2_FRP candidates. Never prints/writes secrets or token."""
import json, urllib.request, urllib.parse, urllib.error, pathlib, sys
ROOT = pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies")
OUT = ROOT/"artifacts/modis-slstr-reopen/evidence/slstr"
OUT.mkdir(parents=True, exist_ok=True)

def load_env():
    d={}
    for line in (ROOT/".env").read_text().splitlines():
        line=line.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        k,v=line.split("=",1); d[k.strip()]=v.strip().strip('"').strip("'")
    return d

env=load_env()
need=["CDSE_CLIENT_ID","CDSE_CLIENT_SECRET","CDSE_S3_ACCESS_KEY","CDSE_S3_SECRET_KEY"]
present={k: (k in env and bool(env[k])) for k in need}
print("env_present:", present)

token=None; mint_record={"env_present":present}
# --- MINT ---
try:
    data=urllib.parse.urlencode({"grant_type":"client_credentials","client_id":env.get("CDSE_CLIENT_ID",""),"client_secret":env.get("CDSE_CLIENT_SECRET","")}).encode()
    req=urllib.request.Request("https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token", data=data, headers={"Content-Type":"application/x-www-form-urlencoded"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        body=r.read().decode("utf-8","replace"); status=r.status
        j=json.loads(body) if body else {}
        token=j.get("access_token")
        mint_record.update({"http_status":status,"token_present":bool(token),"token_type":j.get("token_type"),"expires_in":j.get("expires_in"),"scope":j.get("scope"),"keys":sorted(j.keys())})
except urllib.error.HTTPError as e:
    body=e.read().decode("utf-8","replace")[:2000]
    # redact any token-like long strings conservatively: don't include body verbatim if it contains token values (it shouldn't on error)
    mint_record.update({"http_status":e.code,"error_body_redacted":body[:2000],"token_present":False})
except Exception as e:
    mint_record.update({"error_type":type(e).__name__,"error":str(e)[:500],"token_present":False})
print("mint:", {k:v for k,v in mint_record.items() if k!="error_body_redacted"})
if "error_body_redacted" in mint_record: print("mint_error_body:", mint_record["error_body_redacted"][:1000])
(OUT/"mint_record.json").write_text(json.dumps(mint_record,indent=2))

def get_json(url, token=None):
    h={"Accept":"application/json"}
    if token: h["Authorization"]=f"Bearer {token}"
    req=urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8","replace"))
    except urllib.error.HTTPError as e:
        b=e.read().decode("utf-8","replace")[:2000]
        try: return e.code, json.loads(b)
        except Exception: return e.code, {"raw":b}

records={}
if token:
    # recent query: try $orderby ContentDate desc if available; fallback plain recent (catalogue default order)
    base="https://catalogue.dataspace.copernicus.eu/odata/v1/Products?"
    queries={
      "recent_top20": base+urllib.parse.urlencode({"$filter":"contains(Name,'SL_2_FRP')","$top":"20","$select":"Name,Id,ContentLength,S3Path,ContentDate,SensingTime"}),
      "s3a_top20": base+urllib.parse.urlencode({"$filter":"contains(Name,'SL_2_FRP') and contains(Name,'S3A')","$top":"20","$select":"Name,Id,ContentLength,S3Path,ContentDate,SensingTime"}),
      "s3b_top20": base+urllib.parse.urlencode({"$filter":"contains(Name,'SL_2_FRP') and contains(Name,'S3B')","$top":"20","$select":"Name,Id,ContentLength,S3Path,ContentDate,SensingTime"}),
    }
    for label,url in queries.items():
        st,j=get_json(url,token)  # token accepted though anonymous also worked for catalogue
        records[label]={"url":url,"status":st,"body":j}
        vals=j.get("value",[]) if isinstance(j,dict) else []
        print(label, st, "n=",len(vals))
        for v in vals[:5]: print(" ", v.get("Name"), v.get("ContentLength"), v.get("Id"))
    # full entity for old DESIGN product + first S3A + first S3B
    old_id="0a9798ab-9366-4fa3-80e7-eaae981d7dcf"
    full_ids={"old_design":old_id}
    for label in ("s3a_top20","s3b_top20"):
        vals=records[label]["body"].get("value",[])
        if vals: full_ids[label+"_first"]=vals[0].get("Id")
    for label,pid in full_ids.items():
        if not pid: continue
        url=f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({pid})"
        st,j=get_json(url,token)
        records[f"full_{label}"]={"url":url,"status":st,"body":j}
        print(f"full_{label}",st, j.get("Name") if isinstance(j,dict) else "", j.get("ContentLength") if isinstance(j,dict) else "", j.get("Checksum") if isinstance(j,dict) else "")
        # Nodes listing
        url2=f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({pid})/Nodes"
        st2,j2=get_json(url2,token)
        records[f"nodes_{label}"]={"url":url2,"status":st2,"body":j2}
        print(f" nodes_{label}",st2, str(j2)[:800])
else:
    print("NO TOKEN - stopping per instructions (blocked-auth unless S3 alt)")
(OUT/"odata_candidates.json").write_text(json.dumps(records,indent=2))
print("wrote", OUT/"odata_candidates.json")
