"""Lane C task 2/3: MODIS CMR + SLSTR CDSE OData metadata-only probes (no auth attempt, no granule downloads).
Records every query URL, status, hit count, attribute/checksum presence, sample granule fields.
Also one fresh anonymous Earthdata/CDSE download probe each (expect 401) - documents gate, does not bypass.
"""
import json, urllib.request, urllib.parse, urllib.error, os
from pathlib import Path
OUT = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "TitanSkies-LaneC-Metadata/1.0"}

def get(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return {"url": url, "status": r.status, "content_type": r.headers.get("Content-Type"),
                    "body_len": len(body), "body": body}
    except urllib.error.HTTPError as e:
        body = e.read()
        return {"url": url, "status": e.code, "content_type": e.headers.get("Content-Type"),
                "body_len": len(body), "body": body, "headers_subset": {k: e.headers.get(k) for k in ("ETag", "WWW-Authenticate", "Location")} if e.headers else {}}
    except Exception as e:
        return {"url": url, "status": None, "error": repr(e)[:400], "body": b""}

log = {"credential_gate": {k: ("PRESENT-redacted" if os.environ.get(k) else "ABSENT") for k in ("EARTHDATA_TOKEN", "CDSE_TOKEN", "CDSE_PASSWORD")},
       "queries": []}

# --- MODIS collections (defines provider/short_name versions) ---
for sn, prov in [("MOD14", "LPCLOUD"), ("MYD14", "LPCLOUD"), ("MOD35_L2", "LAADS"), ("MYD35_L2", "LAADS"), ("MOD14A1", "LPCLOUD")]:
    u = "https://cmr.earthdata.nasa.gov/search/collections.umm_json?" + urllib.parse.urlencode({"short_name": sn, "provider": prov, "page_size": 2})
    r = get(u); entry = {"kind": "cmr_collection", "short_name": sn, "provider": prov, "url": u, "status": r["status"]}
    try:
        items = json.loads(r["body"]).get("items", [])
        entry["hits"] = json.loads(r["body"]).get("hits")
        entry["collections"] = [{"collection_concept_id": i.get("meta", {}).get("concept-id"),
                                 "version_id": i.get("umm", {}).get("VersionID"),
                                 "title": i.get("umm", {}).get("Title") or i.get("umm", {}).get("ShortName"),
                                 "dataset_id": i.get("umm", {}).get("DatasetId"),
                                 "science_description": (i.get("umm", {}).get("ScienceKeywords") or [])[:1],
                                 } for i in items]
        # additional attribute definitions if present in collection UMM
        ats = []
        for i in items:
            for a in (i.get("umm", {}).get("AdditionalAttributes") or []):
                ats.append({k: a.get(k) for k in ("Name", "DataType", "Description", "ParameterRange", "MeasurementUnit")})
        entry["collection_additional_attributes"] = ats[:40]
    except Exception as e:
        entry["parse_error"] = repr(e)[:200]; entry["snippet"] = r["body"][:500].decode("utf-8", "replace")
    log["queries"].append(entry)

# --- MODIS granules: 1 per short_name + era-spread samples for Terra/Aqua fire (2002, 2020, 2026 pages) ---
granule_specs = [
    ("MOD14", "temporal=2026-01-01T00:00:00Z,2026-01-02T00:00:00Z"),
    ("MYD14", "temporal=2026-01-01T00:00:00Z,2026-01-02T00:00:00Z"),
    ("MOD14", "temporal=2002-07-04T00:00:00Z,2002-07-05T00:00:00Z"),
    ("MYD14", "temporal=2002-07-04T00:00:00Z,2002-07-05T00:00:00Z"),
    ("MOD35_L2", "temporal=2026-01-01T00:00:00Z,2026-01-02T00:00:00Z"),
    ("MYD35_L2", "temporal=2026-01-01T00:00:00Z,2026-01-02T00:00:00Z"),
    ("MOD35_L2", "temporal=2000-03-01T00:00:00Z,2000-03-02T00:00:00Z"),
]
for sn, extra in granule_specs:
    prov = "LAADS" if "35" in sn else "LPCLOUD"
    params = {"short_name": sn, "provider": prov, "page_size": 3}
    params.update(dict(p.split("=", 1) for p in extra.split("&")))
    u = "https://cmr.earthdata.nasa.gov/search/granules.umm_json?" + urllib.parse.urlencode(params)
    r = get(u); entry = {"kind": "cmr_granules", "short_name": sn, "provider": prov, "url": u, "status": r["status"]}
    try:
        d = json.loads(r["body"]); entry["hits"] = d.get("hits")
        samples = []
        for i in d.get("items", [])[:3]:
            umm = i.get("umm", {})
            attrs = {a.get("Name"): a.get("Values") for a in (umm.get("AdditionalAttributes") or [])}
            gran = umm.get("DataGranule") or {}
            adi = gran.get("ArchiveAndDistributionInformation") or []
            urls = [l.get("URL") for l in (umm.get("RelatedUrls") or []) if l.get("URL")]
            samples.append({"granule_ur": gran.get("GranuleUR") or i.get("meta", {}).get("native-id"),
                            "temporal": ((umm.get("TemporalExtent") or {}).get("RangeDateTime") or {}),
                            "additional_attributes": attrs,
                            "archive_info": adi,
                            "checksums": [c for c in (gran.get("ArchiveAndDistributionInformation") or []) if "Checksum" in str(c)],
                            "related_urls_sample": urls[:3]})
        entry["samples"] = samples
    except Exception as e:
        entry["parse_error"] = repr(e)[:200]; entry["snippet"] = r["body"][:600].decode("utf-8", "replace")
    log["queries"].append(entry)

# --- Fresh anonymous Earthdata probe (one, MOD35 sample URL from CMR if found else known scout URL) ---
u = "https://data.laadsdaac.earthdatacloud.nasa.gov/prod-lads/MOD35_L2/MOD35_L2.A2000055.0000.061.2017202185902.hdf"
r = get(u)
log["queries"].append({"kind": "earthdata_anonymous_probe_GET", "url": u, "status": r["status"],
                       "content_type": r.get("content_type"), "snippet": r["body"][:400].decode("utf-8", "replace")})
u2 = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/MOD14.061/MOD14.A2026001.0000.061.2026002000000.hdf"
r = get(u2)
log["queries"].append({"kind": "earthdata_anonymous_probe_GET_LPDAAC_guessed_path_may_404_before_auth", "url": u2, "status": r["status"],
                       "content_type": r.get("content_type"), "snippet": r["body"][:400].decode("utf-8", "replace")})

# --- SLSTR CDSE OData ---
odata_queries = [
    ("slstr_frp_top3", "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter=contains(Name,'SL_2_FRP')&$top=3&$select=Name,Id,ContentLength,S3Path"),
    ("slstr_frp_expand_checksum", "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter=contains(Name,'SL_2_FRP')&$top=1&$expand=Checksum"),
    ("slstr_frp_expand_attrs", "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter=contains(Name,'SL_2_FRP')&$top=1&$expand=Attributes,Checksum"),
]
sl_id = None
for name, u in odata_queries:
    r = get(u); entry = {"kind": "cdse_odata", "name": name, "url": u, "status": r["status"]}
    txt = r["body"].decode("utf-8", "replace")
    try:
        d = json.loads(txt); vals = d.get("value", [])
        entry["value_count"] = len(vals)
        entry["products"] = []
        for v in vals[:3]:
            if not sl_id: sl_id = v.get("Id")
            entry["products"].append({k: v.get(k) for k in ("Name", "Id", "ContentLength", "S3Path", "Checksum")})
    except Exception as e:
        entry["snippet"] = txt[:800]
    log["queries"].append(entry)

if sl_id:
    u = f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({sl_id})/Checksum"
    r = get(u); log["queries"].append({"kind": "cdse_odata_checksum_endpoint", "url": u, "status": r["status"],
                                       "snippet": r["body"][:1200].decode("utf-8", "replace")})
    # fresh anonymous download probe: Range request, expect 401; read only error body
    u = f"https://download.dataspace.copernicus.eu/odata/v1/Products({sl_id})/$value"
    r = get(u, {"Range": "bytes=0-1023"})
    log["queries"].append({"kind": "cdse_anonymous_download_probe_range", "url": u, "status": r["status"],
                           "content_type": r.get("content_type"), "snippet": r["body"][:400].decode("utf-8", "replace")})
    u = f"https://catalogue.dataspace.copernicus.eu/odata/v1/Products({sl_id})/Nodes"
    r = get(u)
    log["queries"].append({"kind": "cdse_odata_nodes_probe", "url": u, "status": r["status"],
                           "snippet": r["body"][:800].decode("utf-8", "replace")})

(OUT / "modis" / "cmr_probes.json").write_text(json.dumps(log, indent=1))
(OUT / "slstr" / "odata_probes.json").write_text(json.dumps(log, indent=1))
print("done", log["credential_gate"])
for q in log["queries"]:
    print(q["kind"], q.get("status"), q.get("url", "")[:110], "hits=", q.get("hits"), q.get("value_count", ""))
