"""Earth Engine FDCC catalog band check (correct asset IDs) + Planetary
Computer STAC collection search for GOES fire. Output ee_pc_check.json."""
import json, re, urllib.request, urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 outlier-census"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"

def main():
    out = {}
    for aid in ["NOAA_GOES_16_FDCC", "NOAA_GOES_18_FDCC", "NOAA_GOES_19_FDCC", "NOAA_GOES_16_FDCF", "NOAA_GOES_18_FDCF"]:
        url = f"https://developers.google.com/earth-engine/datasets/catalog/{aid}"
        st, body = get(url)
        bands = sorted(set(re.findall(r"\| `([A-Za-z_]+)` \|", body))) if st == 200 else []
        out[aid] = {"url": url, "status": st, "bands_table_first_col": bands,
                    "outlier_mentions": body.lower().count("outlier") if st == 200 else None}
        print(aid, st, bands, "outlier_mentions=", out[aid]["outlier_mentions"])
    # Planetary Computer STAC
    st, body = get("https://planetarycomputer.microsoft.com/api/stac/v1/collections")
    rec = {"status": st}
    try:
        d = json.loads(body)
        ids = [c["id"] for c in d.get("collections", [])]
        rec["n_collections"] = len(ids)
        rec["goes_or_fire"] = [i for i in ids if "goes" in i.lower() or "fire" in i.lower()]
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {e}"
    out["planetary_computer"] = rec
    print("PC:", rec)
    (HERE/"ee_pc_check.json").write_text(json.dumps(out, indent=1))
    print("wrote ee_pc_check.json")

if __name__ == "__main__":
    main()
