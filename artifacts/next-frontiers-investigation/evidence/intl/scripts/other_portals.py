"""Lane C task 5: MTG FCI / GK2A AMI / FY-4 AGRI anonymous access attempts + S5P/TEMPO/ECOSTRESS/GEDI CMR spot-checks.
Anonymous GET/HEAD only; records status/final-url/content-type/snippet. No login attempt.
"""
import json, urllib.request, urllib.parse, urllib.error
from pathlib import Path
OUT = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "TitanSkies-LaneC-Portals/1.0"}

def probe(label, url, method="GET"):
    req = urllib.request.Request(url, method=method, headers={**UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = b"" if method == "HEAD" else r.read(20000)
            return {"label": label, "url": url, "method": method, "status": r.status, "final_url": r.url,
                    "content_type": r.headers.get("Content-Type"), "content_length": r.headers.get("Content-Length"),
                    "etag": r.headers.get("ETag"), "snippet": body[:600].decode("utf-8", "replace")}
    except urllib.error.HTTPError as e:
        body = b"" if method == "HEAD" else e.read(20000)
        return {"label": label, "url": url, "method": method, "status": e.code, "final_url": e.url if hasattr(e, "url") else url,
                "content_type": e.headers.get("Content-Type"), "snippet": body[:600].decode("utf-8", "replace")}
    except Exception as e:
        return {"label": label, "url": url, "method": method, "status": None, "error": repr(e)[:300]}

probes = []
# EUMETSAT (MTG FCI)
for label, u in [
    ("eumetsat_data_services", "https://user.eumetsat.int/data-centre/data-services"),
    ("eumetsat_datahub_collections_guessed", "https://api.eumetsat.int/datahub/collections?limit=3"),
    ("eumetsat_data_store_api_guess1", "https://api.eumetsat.int/data-store/collections"),
    ("eumetsat_product_cld_page_guess", "https://www.eumetsat.int/mtg-fci-l2-cloud-product-cld"),
    ("eumetsat_cds_mtg_guess", "https://cds.climate.copernicus.eu/datasets/satellite-mtg-fci-l2-cloud"),
]:
    probes.append(probe(label, u))
# KMA GK2A AMI
for label, u in [
    ("kma_home", "https://nmsc.kma.go.kr/"),
    ("kma_gk2a_dataSearch", "https://nmsc.kma.go.kr/satellite/gk2a/dataSearch/totalDataList.do"),
    ("kma_gk2a_data", "https://nmsc.kma.go.kr/satellite/gk2a/data.do"),
    ("kma_ami_openapi_guess", "https://nmsc.kma.go.kr/openapi/gk2a/ami"),
]:
    probes.append(probe(label, u))
# CMA NSMC FY-4 AGRI
for label, u in [
    ("nsmc_portal", "http://satellite.nsmc.org.cn/PortalSite/Default.aspx"),
    ("nsmc_dataset_fy4b", "http://satellite.nsmc.org.cn/DataPortal/en/data/dataset.html?satelliteCode=FY4B"),
    ("nsmc_https_try", "https://satellite.nsmc.org.cn/DataPortal/en/data/dataset.html?satelliteCode=FY4B"),
]:
    probes.append(probe(label, u))
# JMA HSDC (distinct from NOAA bucket product) - one probe for disposition
probes.append(probe("jma_satellite_page", "https://www.jma.go.jp/jma/jma-eng/satellite/"))

# ECOSTRESS / TEMPO / GEDI / S5P CMR spot checks (anonymous metadata only)
for sn, prov in [("TEMPO_NO2_L2", "LARC_CLOUD"), ("ECO_L2_LSTE", "LPCLOUD"), ("GEDI02_B", "ORNL"), ("GEDI02_A", "ORNL")]:
    # provider uncertain for GEDI/TEMPO: query without provider if needed fallback recorded
    for params in [{"short_name": sn, "provider": prov, "page_size": 1}, {"short_name": sn, "page_size": 1}]:
        u = "https://cmr.earthdata.nasa.gov/search/granules.umm_json?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(u, headers={**UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read()); items = d.get("items", [])
                rec = {"label": f"cmr_{sn}", "url": u, "status": r.status, "hits": d.get("hits")}
                if items:
                    umm = items[0].get("umm", {})
                    rec["sample_attrs"] = {a.get("Name"): a.get("Values") for a in (umm.get("AdditionalAttributes") or [])}
                    rec["sample_granule"] = (umm.get("DataGranule") or {}).get("GranuleUR")
                    rec["archive_info"] = (umm.get("DataGranule") or {}).get("ArchiveAndDistributionInformation")
                    rec["collection_concept"] = items[0].get("meta", {}).get("collection-concept-id")
                    probes.append(rec); break
                else:
                    rec["note"] = "0 hits with this provider filter"
                    if params is list(params): pass
                    probes.append(rec)
        except Exception as e:
            probes.append({"label": f"cmr_{sn}", "url": u, "status": None, "error": repr(e)[:300]})

(OUT / "mtg_gk2a_fy4" / "portal_probes.json").write_text(json.dumps(probes, indent=1))
for p in probes:
    print(p["label"], p.get("status"), (p.get("final_url") or p["url"])[:100])
