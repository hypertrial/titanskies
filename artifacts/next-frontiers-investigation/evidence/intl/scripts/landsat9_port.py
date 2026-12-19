"""Lane C task 4: Landsat 9 port audit via Planetary Computer (anonymous SAS).
Mirrors promoted claim exactly via ingest.landsat.checker.count_radsat/check_radsat_reserved
(imported read-only). Downloads MTL + QA_RADSAT only; TIFF bytes deleted after counting,
hashes/counts recorded. >=3 scenes across years.
"""
import base64, hashlib, json, sys, urllib.request, urllib.parse, urllib.error
from fractions import Fraction
from pathlib import Path
for _anc in Path(__file__).resolve().parents:
    if (_anc / "ingest" / "landsat").is_dir():
        sys.path.insert(0, str(_anc)); break
import numpy as np
from ingest.landsat.checker import count_radsat, check_radsat_reserved, count_qa, check_cloud_cover
from ingest.landsat.reader import read_qa_band

OUT = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "TitanSkies-LaneC-Landsat9/1.0"}

def req(url, method="GET", data=None, headers=None):
    r = urllib.request.Request(url, method=method, data=data, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()

def stac_search(dt):
    body = json.dumps({"collections": ["landsat-c2-l2"], "datetime": dt, "limit": 50}).encode()
    st, hd, b = req("https://planetarycomputer.microsoft.com/api/stac/v1/search", method="POST", data=body,
                    headers={"Content-Type": "application/json"})
    return st, json.loads(b)

def sas_sign(href):
    u = "https://planetarycomputer.microsoft.com/api/sas/v1/sign?" + urllib.parse.urlencode({"href": href})
    st, hd, b = req(u)
    return json.loads(b).get("href") if st == 200 else None

def mtl_parse(text):
    d = {}
    for line in text.splitlines():
        line = line.strip()
        if "=" in line and not line.startswith("GROUP") and not line.startswith("END"):
            k, v = line.split("=", 1); d[k.strip()] = v.strip().strip('"')
    return d

scenes_out = []
for dt in ["2022-07-01T00:00:00Z/2022-07-31T00:00:00Z", "2024-07-01T00:00:00Z/2024-07-31T00:00:00Z",
           "2025-01-01T00:00:00Z/2025-12-31T00:00:00Z", "2026-06-01T00:00:00Z/2026-12-19T00:00:00Z"]:
    st, d = stac_search(dt)
    feats_all = d.get("features", [])
    feats = [f for f in feats_all if str(f.get("properties", {}).get("platform", "")).upper().startswith("LANDSAT_9") or f["id"].startswith("LC09")]
    feats = feats or feats_all[:1]
    print(" platform values seen:", sorted({str(f.get('properties',{}).get('platform')) for f in feats_all[:50]}), flush=True)
    print(dt, "search", st, "features", len(feats), [f["id"] for f in feats[:2]], flush=True)
    if not feats: continue
    chosen = None
    for f in feats:
        assets = f.get("assets", {})
        if "qa_radsat" in assets and "mtl" in str(assets.keys()).lower() or ("qa_radsat" in assets and any("MTL" in k for k in assets)):
            chosen = f; break
    if chosen is None: chosen = feats[0]
    f = chosen
    assets = f.get("assets", {})
    rec = {"datetime_query": dt, "search_status": st, "item_id": f["id"],
           "properties_subset": {k: f.get("properties", {}).get(k) for k in ("platform", "instrument", "datetime", "eo:cloud_cover", "landsat:product_id", "landsat:scene_id", "landsat:wrs_path", "landsat:wrs_row")},
           "asset_keys": sorted(assets.keys()),
           "asset_file_sizes": {k: assets[k].get("file:size") for k in ("qa_radsat", "qa_pixel") if k in assets},
           "asset_checksums_stac": {k: assets[k].get("file:checksum") for k in assets if assets[k].get("file:checksum")}}
    # MTL asset: PC keys vary ('mtl.txt'/'metadata'/'MTL'); pick by title/href suffix
    mtl_key = next((k for k in assets if k.upper().startswith("MTL") or k.lower() == "metadata"), None)
    qa_key = "qa_radsat" if "qa_radsat" in assets else next((k for k in assets if "radsat" in k.lower()), None)
    # MTL
    if mtl_key:
        signed = sas_sign(assets[mtl_key]["href"])
        st2, hd2, b2 = req(signed)
        rec["mtl"] = {"asset_key": mtl_key, "status": st2, "bytes": len(b2), "sha256": hashlib.sha256(b2).hexdigest(),
                      "content_md5_header": hd2.get("Content-MD5"), "content_md5_hex": (base64.b64decode(hd2["Content-MD5"]).hex() if hd2.get("Content-MD5") else None)}
        mtl = mtl_parse(b2.decode("utf-8", "replace"))
        rec["mtl_fields"] = {k: mtl.get(k) for k in ("LANDSAT_PRODUCT_ID", "LANDSAT_SCENE_ID", "SPACECRAFT_ID", "SENSOR_ID",
            "CLOUD_COVER", "CLOUD_COVER_LAND", "PROCESSING_LEVEL", "COLLECTION_NUMBER", "COLLECTION_CATEGORY",
            "DATE_ACQUIRED", "SCENE_CENTER_TIME", "SUN_AZIMUTH", "SUN_ELEVATION", "WRS_PATH", "WRS_ROW",
            "IMAGE_QUALITY", "RADIANCE_MULT_BAND_1", "TEMPERATURE_MULT_BAND_ST_B10", "TEMPERATURE_MULT_BAND_ST_B11" )}
        rec["mtl_n_keys"] = len(mtl)
        (OUT / "landsat9" / f"{f['id']}_MTL.txt").write_bytes(b2)
    # QA_RADSAT
    if qa_key:
        signed = sas_sign(assets[qa_key]["href"])
        st3, hd3, b3 = req(signed)
        tmp = OUT / "landsat9" / "_tmp_qa_radsat.tif"; tmp.write_bytes(b3)
        arr = read_qa_band(tmp); tmp.unlink()
        counts = count_radsat(arr)
        prov_hex = None
        if hd3.get("Content-MD5"):
            try: prov_hex = base64.b64decode(hd3["Content-MD5"]).hex()
            except Exception: pass
        # supplier provenance: PC Content-MD5 (hex) under supplier_content_md5; fallback STAC checksum if 64-hex
        prov = {}
        if prov_hex: prov["supplier_content_md5"] = prov_hex
        if rec.get("asset_checksums_stac", {}).get(qa_key): prov.setdefault("stac_checksum", rec["asset_checksums_stac"][qa_key].split(":")[-1])
        result = check_radsat_reserved(counts, prov)
        rec["qa_radsat"] = {"asset_key": qa_key, "status": st3, "bytes": len(b3), "sha256_of_downloaded_bytes": hashlib.sha256(b3).hexdigest(),
                            "content_md5_hex": prov_hex, "shape": list(arr.shape), "dtype": str(arr.dtype),
                            "counts": {"total": counts.total, "reserved_nonzero": counts.reserved_nonzero,
                                       "terrain_occlusion": counts.terrain_occlusion,
                                       "band_saturation": dict(counts.band_saturation)},
                            "checker_status": result.status, "checker_detail": result.detail[:300],
                            "provenance_verified": result.provenance_verified, "provenance_keys_used": list(prov.keys())}
        # QA_PIXEL diagnostic only if asset size small? Task says MTL+QA_RADSAT; skip qa_pixel download to save budget.
    scenes_out.append(rec)
    print(" scene", rec["item_id"], rec.get("qa_radsat", {}).get("checker_status"), rec.get("qa_radsat", {}).get("counts"), flush=True)

(OUT / "landsat9" / "port_audit.json").write_text(json.dumps(scenes_out, indent=1))
print("scenes", len(scenes_out))
