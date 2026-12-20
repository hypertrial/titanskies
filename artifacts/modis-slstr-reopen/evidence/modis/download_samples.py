#!/usr/bin/env python3
"""Authenticated MODIS sample download. Token parsed from repo .env, never printed/logged/written."""
import hashlib, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve()
EVID = ROOT.parent
REPO = EVID.parents[3]  # artifacts/modis-slstr-reopen/evidence/modis -> titanskies
DATA = EVID / "data"
DATA.mkdir(exist_ok=True)

def load_token():
    env = REPO / ".env"
    for line in env.read_text().splitlines():
        line=line.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        k,v=line.split("=",1)
        if k.strip()=="EARTHDATA_TOKEN":
            v=v.strip().strip('"').strip("'")
            return v or None
    return None

def main():
    token = load_token()
    print("token_present:", bool(token))  # boolean only, never value
    scan = json.loads((EVID/"cmr_scan.json").read_text())
    by_file={}
    rows=[]
    for r in scan:
        for row in r["rows"]:
            for u in row["hdf_urls"]:
                by_file[pathlib.Path(u).name]= (r["short_name"], row, u)
    # explicit selection: filename substrings; MYD14 2026 resolved dynamically below
    wanted = [
        ("MOD14","MOD14.A2002185.0940.061.2020071113733.hdf","2002 fire632"),
        ("MOD14","MOD14.A2020167.0825.061.2020335222845.hdf","2020 fire1058"),
        ("MOD14","MOD14.A2026001.1700.061.2026001201429.hdf","2026 Both CMR-attrs-absent"),
        ("MYD14","MYD14.A2002185.1230.061.2020071093609.hdf","2002 fire4845"),
        ("MYD14","MYD14.A2020167.1255.061.2020335223517.hdf","2020 fire2763"),
        ("MOD35_L2","MOD35_L2.A2000061.0940.061.2017202185912.hdf","2000 anomaly Succ80.61"),
        ("MOD35_L2","MOD35_L2.A2026001.0120.061.2026001131338.hdf","2026 normal day Succ100"),
        ("MYD35_L2","MYD35_L2.A2026001.1530.061.2026002153928.hdf","2026 strong anomaly Succ14.17"),
        ("MYD35_L2","MYD35_L2.A2002185.0855.061.2017362181044.hdf","2002 normal day Succ100"),
    ]
    # dynamic: MYD35 2002 night smallest; MOD35 2026 night smallest; MYD14 2026 Day/Both >=19UTC
    for r in scan:
        if r["short_name"]=="MYD35_L2" and r["temporal"].startswith("2002"):
            nights=[x for x in r["rows"] if x.get("day_night")=="Night" and x["size_bytes"]]
            nights.sort(key=lambda x:x["size_bytes"]); row=nights[0]
            wanted.append(("MYD35_L2", pathlib.Path(row["hdf_urls"][0]).name, "2002 night smallest degenerate"))
        if r["short_name"]=="MOD35_L2" and r["temporal"].startswith("2026"):
            nights=[x for x in r["rows"] if x.get("day_night")=="Night" and x["size_bytes"]]
            nights.sort(key=lambda x:x["size_bytes"]); row=nights[0]
            wanted.append(("MOD35_L2", pathlib.Path(row["hdf_urls"][0]).name, "2026 night smallest degenerate"))
        if r["short_name"]=="MYD14" and r["temporal"].startswith("2026"):
            cands=[x for x in r["rows"] if x.get("day_night") in ("Day","Both") and (x["temporal"] or "")>="2026-01-01T19:00"]
            if cands:
                row=cands[0]; wanted.append(("MYD14", pathlib.Path(row["hdf_urls"][0]).name, "2026 Day/Both CMR-attrs-absent"))
    if not token:
        print("AUTH-BLOCKED: EARTHDATA_TOKEN absent"); return 2
    import requests
    records=[]; blocked=set(); total=0
    for short, fname, role in wanted:
        if short in blocked:
            records.append({"short_name":short,"file":fname,"role":role,"status":"skipped_auth_blocked_product"}); continue
        if fname not in by_file:
            records.append({"short_name":short,"file":fname,"role":role,"status":"not_in_scan"}); continue
        _, row, url = by_file[fname]
        dest = DATA/fname
        rec={"short_name":short,"file":fname,"role":role,"url":url,"cmr_temporal":row["temporal"],"cmr_day_night":row.get("day_night"),"cmr_attrs":row["attrs"],"cmr_size_bytes":row["size_bytes"],"cmr_md5":row["cmr_md5"]}
        try:
            with requests.get(url, headers={"Authorization": f"Bearer {token}", "User-Agent":"titanskies-modis-evidence/1.0"}, stream=True, timeout=120) as resp:
                rec["http_status"]=resp.status_code
                rec["etag"]=resp.headers.get("ETag")
                rec["content_length_header"]=resp.headers.get("Content-Length")
                rec["content_type"]=resp.headers.get("Content-Type")
                if resp.status_code in (401,403):
                    body=resp.content[:500].decode("utf-8","replace")
                    rec["auth_failure_body_snippet_redacted"]=body[:300]
                    rec["verdict_hint"]="auth-blocked"
                    blocked.add(short)
                    print(short, fname, "AUTH", resp.status_code)
                elif resp.status_code!=200:
                    rec["body_snippet"]=resp.content[:300].decode("utf-8","replace")
                    print(short, fname, "HTTP", resp.status_code)
                else:
                    h256=hashlib.sha256(); hmd5=hashlib.md5(); n=0
                    with open(dest,"wb") as f:
                        for chunk in resp.iter_content(1024*256):
                            if chunk: f.write(chunk); h256.update(chunk); hmd5.update(chunk); n+=len(chunk)
                    total+=n
                    rec.update({"size_bytes":n,"sha256":h256.hexdigest(),"md5":hmd5.hexdigest(),"saved_as":f"data/{fname}"})
                    print(short, fname, "OK", n, "etag=", rec["etag"], "md5match_cmr=", (rec["md5"]==row["cmr_md5"] if row["cmr_md5"] else None))
        except Exception as ex:
            rec["error"]=f"{type(ex).__name__}: {ex}"
            print(short, fname, "ERR", rec["error"])
        records.append(rec)
    (EVID/"download_records.json").write_text(json.dumps({"total_bytes":total,"records":records},indent=1))
    print("total_bytes", total, "records", len(records), "blocked", sorted(blocked))
    return 0

if __name__=="__main__": sys.exit(main())
