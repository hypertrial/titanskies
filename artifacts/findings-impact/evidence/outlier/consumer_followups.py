"""Follow-ups: gh code search (3 exact names + FAIR/upper variants), raw-file
context for NCAR/lrose-core GoesRnetCDF2Mdv and ForczykResearch ReadL2Fire.m,
Satpy yaml fire context, goes2go tree+README+fire grep. Logged to
consumer_followups.json. READ-ONLY network fetches."""
import json, re, subprocess, urllib.request, urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = ["fire_temperature_outlier_pixel_count", "fire_area_outlier_pixel_count", "fire_radiative_power_outlier_pixel_count"]

def get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 outlier-census"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try: body = e.read().decode("utf-8", "replace")
        except Exception: body = ""
        return e.code, body
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"

def ctx(body, needle, before=6, after=10, maxhits=8):
    lines = body.splitlines(); out = []
    for i, l in enumerate(lines):
        if needle.lower() in l.lower():
            out.append("\n".join(lines[max(0,i-before):i+after+1]))
            if len(out) >= maxhits: break
    return out

def gh_search(q, limit=30):
    try:
        p = subprocess.run(["gh", "search", "code", q, "--limit", str(limit)], capture_output=True, text=True, timeout=120)
        return {"returncode": p.returncode, "stdout": p.stdout[:8000], "stderr": p.stderr[:1000]}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}

def main():
    out = {}
    for n in NAMES:
        r = gh_search(n)
        out[f"gh:{n}"] = r
        hits = [l for l in r.get("stdout","").splitlines() if l.strip()]
        print(f"gh {n}: rc={r.get('returncode')} hits={len(hits)}")
        for h in hits[:12]: print("  ", h[:200])
    for q in ["FIRE_AREA_OUTLIER_PIXEL_COUNT", "fire_area_outlier_pixel_count>0", "outlier_pixel_count\" fire"]:
        r = gh_search(q, limit=15)
        out[f"gh_pat:{q}"] = r
        hits = [l for l in r.get("stdout","").splitlines() if l.strip()]
        print(f"gh pat {q}: rc={r.get('returncode')} hits={len(hits)}")
        for h in hits[:8]: print("  ", h[:200])
    # NCAR lrose-core raw files (default branch master per lrose-core convention; try master then main)
    for rel in ["codebase/apps/ingest/src/GoesRnetCDF2Mdv/GoesRnetCDF2Mdv.cc",
                "codebase/apps/ingest/src/GoesRnetCDF2Mdv/GoesRnetCDF2Mdv.hh"]:
        got = None
        for br in ["master", "main"]:
            st, body = get(f"https://raw.githubusercontent.com/NCAR/lrose-core/{br}/{rel}")
            if st == 200: got = (br, st, body); break
        rec = {"status": got[1] if got else None, "branch": got[0] if got else None}
        if got:
            rec["outlier_contexts"] = ctx(got[2], "OUTLIER")
            rec["outlier_lines"] = [l.strip()[:220] for l in got[2].splitlines() if "outlier" in l.lower()][:30]
        out[f"raw:NCAR/lrose-core/{rel}"] = rec
        print(f"NCAR {rel}: {rec['status']} outlier_lines={len(rec.get('outlier_lines',[]))}")
        for l in rec.get("outlier_lines", [])[:12]: print("   ", l)
    # ForczykResearch matlab
    got = None
    for br in ["master", "main"]:
        st, body = get(f"https://raw.githubusercontent.com/ForczykResearch/Goes16/{br}/SRC/ReadL2Fire.m")
        if st == 200: got = (br, st, body); break
    rec = {"status": got[1] if got else None, "branch": got[0] if got else None}
    if got:
        rec["outlier_contexts"] = ctx(got[2], "outlier")
    out["raw:ForczykResearch/Goes16/SRC/ReadL2Fire.m"] = rec
    print("Forczyk:", rec["status"])
    for c in rec.get("outlier_contexts", [])[:4]: print("   ", c.replace(chr(10), " | ")[:300])
    # Satpy fire context
    st, body = get("https://raw.githubusercontent.com/pytroll/satpy/main/satpy/etc/readers/abi_l2_nc.yaml")
    out["satpy_fire_context"] = ctx(body, "fire", before=4, after=6, maxhits=10) if st == 200 else {"status": st}
    print("satpy fire contexts:", len(out["satpy_fire_context"]) if isinstance(out["satpy_fire_context"], list) else out["satpy_fire_context"])
    if isinstance(out["satpy_fire_context"], list):
        for c in out["satpy_fire_context"][:6]: print("   ", c.replace(chr(10), " | ")[:280])
    # goes2go tree + README
    st, body = get("https://api.github.com/repos/blaylockbk/goes2go/git/trees/HEAD?recursive=1")
    rec = {"tree_status": st}
    try:
        d = json.loads(body)
        rec["paths_sample"] = [t["path"] for t in d.get("tree", [])][:60]
        rec["fire_paths"] = [t["path"] for t in d.get("tree", []) if "fire" in t["path"].lower() or "fdc" in t["path"].lower()]
    except Exception as e:
        rec["tree_parse_error"] = f"{type(e).__name__}: {e}"; rec["body_head"] = body[:400]
    st2, body2 = get("https://raw.githubusercontent.com/blaylockbk/goes2go/main/README.md")
    if st2 != 200: st2, body2 = get("https://raw.githubusercontent.com/blaylockbk/goes2go/master/README.md")
    rec["readme_status"] = st2
    rec["readme_fire_context"] = ctx(body2, "fire", before=3, after=5, maxhits=6) if st2 == 200 else []
    rec["readme_outlier_hits"] = body2.lower().count("outlier") if st2 == 200 else None
    rec["readme_fdc_hits"] = len(re.findall(r"FDC", body2)) if st2 == 200 else None
    out["goes2go"] = rec
    print("goes2go fire_paths:", rec.get("fire_paths"), "readme outlier/fdc:", rec.get("readme_outlier_hits"), rec.get("readme_fdc_hits"))
    (HERE/"consumer_followups.json").write_text(json.dumps(out, indent=1))
    print("wrote consumer_followups.json")

if __name__ == "__main__":
    main()
