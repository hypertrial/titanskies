"""Remote consumer census for exact FDCC outlier variable names.
Surfaces: grep.app API, Sourcegraph stream API, GitHub code-search API
(unauthenticated expected to 401), Satpy abi_l2_nc.yaml raw, Earth Engine
catalog pages (guessed asset IDs), goes2go repo tree via GitHub API.
Every attempt logged (status, hits/sample paths). No auth attempted.
Output consumer_census_remote.json + printed summary."""
import json, urllib.request, urllib.parse, urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = ["fire_temperature_outlier_pixel_count", "fire_area_outlier_pixel_count", "fire_radiative_power_outlier_pixel_count"]

def get(url, timeout=30, headers=None):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "Mozilla/5.0 outlier-census"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:2000] if hasattr(e, "read") else ""
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"

def main():
    out = {"queries": {}}
    # 1. grep.app
    for name in NAMES:
        url = "https://grep.app/api/search?q=" + urllib.parse.quote(name)
        st, body = get(url)
        rec = {"url": url, "status": st}
        try:
            d = json.loads(body)
            hits = d.get("hits", {})
            rec["total_hits"] = hits.get("total")
            rec["repos_sample"] = sorted({h["repo"]["raw"] for h in hits.get("hits", [])})[:20]
            rec["paths_sample"] = [h["path"]["raw"] for h in hits.get("hits", [])][:20]
        except Exception as e:
            rec["parse_error"] = f"{type(e).__name__}: {e}"; rec["body_head"] = body[:500]
        out["queries"][f"grepapp:{name}"] = rec
        print(f"grep.app {name}: status={st} total={rec.get('total_hits')} repos={rec.get('repos_sample')}", flush=True)
    # drop-everything pattern probes on grep.app
    for q in ["fire_area_outlier_pixel_count>0", "outlier_pixel_count>0", "outlierCounts"]:
        url = "https://grep.app/api/search?q=" + urllib.parse.quote(q)
        st, body = get(url)
        rec = {"url": url, "status": st}
        try:
            d = json.loads(body); hits = d.get("hits", {})
            rec["total_hits"] = hits.get("total")
            rec["repos_sample"] = sorted({h["repo"]["raw"] for h in hits.get("hits", [])})[:20]
        except Exception as e:
            rec["parse_error"] = f"{type(e).__name__}: {e}"; rec["body_head"] = body[:300]
        out["queries"][f"grepapp_pat:{q}"] = rec
        print(f"grep.app pat {q}: status={st} total={rec.get('total_hits')}", flush=True)
    # 2. Sourcegraph stream API (literal, global)
    for name in NAMES[:1]:
        q = f"context:global patternType=literal {name}"
        url = "https://sourcegraph.com/.api/search/stream?" + urllib.parse.urlencode({"q": q, "v": "3", "t": "literal"})
        st, body = get(url, headers={"Accept": "text/event-stream", "User-Agent": "Mozilla/5.0 outlier-census"})
        rec = {"url": url, "status": st, "body_len": len(body)}
        # event-stream: count repositoryPath occurrences crudely
        rec["mentions"] = body.count("repository") if body else 0
        rec["body_head"] = body[:800]
        out["queries"][f"sourcegraph:{name}"] = rec
        print(f"sourcegraph {name}: status={st} len={len(body)}", flush=True)
    # 3. GitHub code search API unauthenticated (expected 401)
    for name in NAMES:
        url = "https://api.github.com/search/code?q=" + urllib.parse.quote(name)
        st, body = get(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "outlier-census"})
        out["queries"][f"githubapi:{name}"] = {"url": url, "status": st, "body_head": body[:400]}
        print(f"githubapi {name}: status={st}", flush=True)
    # 4. Satpy reader yaml raw
    for url in ["https://raw.githubusercontent.com/pytroll/satpy/main/satpy/etc/readers/abi_l2_nc.yaml"]:
        st, body = get(url)
        rec = {"url": url, "status": st, "len": len(body)}
        low = body.lower()
        rec["mentions_outlier"] = low.count("outlier")
        rec["mentions_fire"] = low.count("fire")
        rec["exact_name_hits"] = {n: body.count(n) for n in NAMES}
        out["queries"]["satpy_yaml"] = rec
        print(f"satpy yaml: status={st} outlier_mentions={rec['mentions_outlier']} fire={rec['mentions_fire']}", flush=True)
    # 5. Earth Engine catalog guessed asset pages (status only)
    ee_ids = ["NOAA/GOES/16/ABI/L2/FDCF", "NOAA/GOES/16/ABI/L2/FDCC", "NOAA/GOES/18/ABI/L2/FDCF", "NOAA/GOES/19/ABI/L2/FDCF",
              "NOAA/GOES/17/ABI/L2/FDCF"]
    ee = {}
    for aid in ee_ids:
        url = "https://developers.google.com/earth-engine/datasets/catalog/" + aid.replace("/", "_")
        st, body = get(url)
        ee[aid] = {"url": url, "status": st, "len": len(body),
                   "band_mentions_sample": body.count("outlier") if st == 200 else None}
        print(f"EE {aid}: status={st}", flush=True)
    out["queries"]["earth_engine_catalog"] = ee
    # 6. goes2go: GitHub API repo search (unauthenticated, low rate)
    st, body = get("https://api.github.com/search/repositories?q=goes2go", headers={"User-Agent": "outlier-census"})
    rec = {"status": st}
    try:
        d = json.loads(body)
        rec["repos"] = [(it["full_name"], it.get("description")) for it in d.get("items", [])[:5]]
    except Exception as e:
        rec["parse_error"] = f"{type(e).__name__}: {e}"; rec["body_head"] = body[:400]
    out["queries"]["goes2go_repo_search"] = rec
    print("goes2go repos:", rec.get("repos"), flush=True)
    (HERE/"consumer_census_remote.json").write_text(json.dumps(out, indent=1))
    print("wrote consumer_census_remote.json")

if __name__ == "__main__":
    main()
