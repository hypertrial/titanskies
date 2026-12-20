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
def get(url, headers_extra=None, timeout=60):
    h={"Authorization":f"Bearer {token}"}
    if headers_extra: h.update(headers_extra)
    req=urllib.request.Request(url,headers=h)
    try:
        with urllib.request.urlopen(req,timeout=timeout) as r:
            body=r.read(4096); return r.status, dict(r.headers), body
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read(4096)
    except Exception as e:
        return None, {}, f"{type(e).__name__}: {e}".encode()
records={}
# --- probe node download URL patterns for old product FRP_in.nc with Range 0-1023 ---
old="0a9798ab-9366-4fa3-80e7-eaae981d7dcf"; sen3="S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3"
baseDL="https://download.dataspace.copernicus.eu/odata/v1"
patterns={
 "A_nodes_nodes_value": f"{baseDL}/Products({old})/Nodes({sen3})/Nodes(FRP_in.nc)/$value",
 "B_nodes_nodes_Content_value": f"{baseDL}/Products({old})/Nodes({sen3})/Nodes(FRP_in.nc)/Content/$value",
 "C_products_nodes_value": f"{baseDL}/Products({old})/Nodes(FRP_in.nc)/$value",
 "D_sen3_frp_value": f"{baseDL}/Products({old})/Nodes({sen3})/Nodes(FRP_in.nc)/Nodes/$value",
}
for label,url in patterns.items():
    st,hd,body=get(url,{"Range":"bytes=0-1023"})
    records[f"node_{label}"]={"url":url,"status":st,"content_type":hd.get("Content-Type"),"content_length_hdr":hd.get("Content-Length"),"content_range":hd.get("Content-Range"),"body_prefix_hex":body[:16].hex(),"body_preview":body[:300].decode("utf-8","replace") if st!=200 and st!=206 else f"<{len(body)} bytes binary>"}
    print(label,st,hd.get("Content-Type"),hd.get("Content-Range"),body[:60])
# --- probe top-level $value Range for old (auth check, 1KB only) ---
url=f"{baseDL}/Products({old})/$value"
st,hd,body=get(url,{"Range":"bytes=0-1023"})
records["toplevel_range"]={"url":url,"status":st,"content_range":hd.get("Content-Range"),"content_length_hdr":hd.get("Content-Length"),"prefix_hex":body[:16].hex()}
print("toplevel $value range",st,hd.get("Content-Range"),body[:20])
# --- scan S3B 2026 top50 and S3A 2026 top50 for smallest (plain, no orderby) ---
base="https://catalogue.dataspace.copernicus.eu/odata/v1/Products?"
for sat in ("S3B","S3A"):
    for yr in ("2026","2025"):
        url=base+urllib.parse.urlencode({"$filter":f"contains(Name,'{sat}_SL_2_FRP____{yr}')","$top":"50","$select":"Name,Id,ContentLength"})
        req2=urllib.request.Request(url,headers={"Accept":"application/json","Authorization":f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req2,timeout=90) as r: j=json.loads(r.read().decode()); st=r.status
        except urllib.error.HTTPError as e:
            st=e.code; j={"raw":e.read().decode("utf-8","replace")[:1000]}
        except Exception as e:
            st=None; j={"error":str(e)}
        records[f"scan_{sat}_{yr}50"]={"url":url,"status":st,"body":j}
        vals=j.get("value",[]) if isinstance(j,dict) else []
        print(f"scan {sat} {yr}",st,"n",len(vals))
        for v in sorted(vals,key=lambda x:x.get("ContentLength") or 10**18)[:5]:
            print("  small",v.get("ContentLength"),v.get("Name"),v.get("Id"))
(OUT/"probe_nodes_small.json").write_text(json.dumps(records,indent=2))
print("wrote probe")
