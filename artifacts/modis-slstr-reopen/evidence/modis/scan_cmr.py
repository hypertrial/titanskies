#!/usr/bin/env python3
"""Anonymous CMR scan for MODIS reopening sample selection. No token used/printed."""
import json, pathlib, urllib.request, urllib.parse

OUT = pathlib.Path(__file__).parent / "cmr_scan.json"
CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "titanskies-modis-evidence/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, json.loads(r.read().decode())

def parse(entry):
    umm = entry.get("umm", {}) or {}
    attrs = {}
    for a in umm.get("AdditionalAttributes", []) or []:
        vals = a.get("Values") or a.get("values") or []
        if vals: attrs[a.get("Name")] = vals[0]
    urls = []
    for l in umm.get("RelatedUrls", []) or []:
        u = l.get("URL") or l.get("url")
        if u and u.endswith(".hdf") and not u.startswith("s3:"): urls.append(u)
    arch = ((umm.get("DataGranule") or {}).get("ArchiveAndDistributionInformation") or umm.get("ArchiveAndDistributionInformation") or [])
    size = None; md5 = None
    for a in arch:
        if size is None: size = a.get("SizeInBytes")
        c = a.get("Checksum") or {}
        if c: md5 = c.get("Value")
    temp = (((umm.get("TemporalExtent") or {}).get("RangeDateTime") or {}).get("BeginningDateTime"))
    return {"granule_ur": umm.get("GranuleUR") or (entry.get("meta") or {}).get("native-id"),
            "temporal": temp, "day_night": (umm.get("DataGranule") or {}).get("DayNightFlag"),
            "attrs": attrs, "size_bytes": size, "cmr_md5": md5, "hdf_urls": urls}

def scan(short, provider, temporal):
    rows=[]; status=None; hits=None; page=1; first_url=None
    while True:
        qs = {"short_name": short, "provider": provider, "page_size": 100, "page_num": page, "temporal": temporal}
        url = CMR + "?" + urllib.parse.urlencode(qs)
        if first_url is None: first_url=url
        status, data = get(url)
        hits = data.get("hits")
        items = data.get("items", [])
        if not items: break
        rows.extend(parse(e) for e in items)
        if len(rows) >= (hits or 0): break
        page += 1
        if page>10: break
    return {"short_name": short, "provider": provider, "temporal": temporal, "url": first_url, "status": status, "hits": hits, "rows": rows}

WINDOWS = []
for sn,pr in [("MOD14","LPCLOUD"),("MYD14","LPCLOUD")]:
    for t in ["2002-07-04T00:00:00Z,2002-07-05T00:00:00Z","2026-01-01T00:00:00Z,2026-01-02T00:00:00Z","2020-06-15T00:00:00Z,2020-06-16T00:00:00Z"]:
        WINDOWS.append((sn,pr,t))
for sn,pr in [("MOD35_L2","LAADS"),("MYD35_L2","LAADS")]:
    for t in ["2000-03-01T00:00:00Z,2000-03-02T00:00:00Z","2002-07-04T00:00:00Z,2002-07-05T00:00:00Z","2020-06-15T00:00:00Z,2020-06-16T00:00:00Z","2026-01-01T00:00:00Z,2026-01-02T00:00:00Z"]:
        WINDOWS.append((sn,pr,t))

def main():
    results=[]
    for short, prov, temp in WINDOWS:
        try: r = scan(short, prov, temp)
        except Exception as ex: r = {"short_name": short, "temporal": temp, "status": None, "error": f"{type(ex).__name__}: {ex}", "rows": []}
        results.append(r)
        print(short, temp[:10], "status", r.get("status"), "hits", r.get("hits"), "rows", len(r.get("rows",[])), flush=True)
        if short in ("MOD14","MYD14"):
            cands=[x for x in r["rows"] if x["attrs"].get("FIREPIXELS") not in (None,"0","0.0")]
            cands.sort(key=lambda x: -(int(float(x["attrs"]["FIREPIXELS"])) if x["attrs"].get("FIREPIXELS") else 0))
            for row in cands[:5]: print("  FIRE>0", row["temporal"], row["attrs"], row["size_bytes"], row["hdf_urls"][:1])
            if r["rows"]: print("  sample0", r["rows"][0]["temporal"], r["rows"][0]["attrs"])
        else:
            anoms=[]
            for row in r["rows"]:
                a=row["attrs"]
                try: cl=float(a.get("ClearPct250m",0)); cc=float(a.get("CloudCoverPct250m",0)); su=float(a.get("SuccessfulRetrievalPct",0))
                except Exception: continue
                if cl+cc>0 and abs((cl+cc)-su)>1: anoms.append((abs((cl+cc)-su),row))
            anoms.sort(reverse=True, key=lambda x:x[0])
            for _,row in anoms[:5]: print("  ANOM", row["temporal"], row["attrs"], row["size_bytes"], row["hdf_urls"][:1])
            smallday=[x for x in r["rows"] if float(x["attrs"].get("ClearPct250m",0) or 0)>0 and x["size_bytes"]]
            smallday.sort(key=lambda x:x["size_bytes"])
            for row in smallday[:3]: print("  SMALLDAY", row["temporal"], row["attrs"], row["size_bytes"], row["hdf_urls"][:1])
    OUT.write_text(json.dumps(results, indent=1))
    print("wrote", OUT)

if __name__=="__main__": main()
