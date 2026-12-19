"""Detail inspection of gh-search consumer hits: NCAR lrose-core constant
occurrence counts, ForczykResearch MATLAB outlier handling/comparisons,
mmidzik catalog copy, ksharonin kerchunk notebook context, cedardevs OneStop
test-data XML context. Output consumer_details.txt."""
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = []

def fetch(url):
    try:
        return urllib.request.urlopen(url, timeout=60).read().decode("utf-8", "replace")
    except Exception as e:
        return f"FETCH_ERROR {type(e).__name__}: {e}"

def section(title, body):
    OUT.append(f"\n=== {title} ===\n{body}")

cc = fetch("https://raw.githubusercontent.com/NCAR/lrose-core/master/codebase/apps/ingest/src/GoesRnetCDF2Mdv/GoesRnetCDF2Mdv.cc")
lines = cc.splitlines()
txt = [f"GoesRnetCDF2Mdv.cc lines={len(lines)}"]
for needle in ["FIRE_TEMPERATURE_OUTLIER", "FIRE_AREA_OUTLIER", "FIRE_RADIATIVE_POWER_OUTLIER"]:
    hits = [i+1 for i, l in enumerate(lines) if needle in l]
    txt.append(f"{needle}: occurrences={len(hits)} at lines {hits} (definition/declaration only => never read/written)")
section("NCAR/lrose-core GoesRnetCDF2Mdv.cc", "\n".join(txt))

for path in ["SRC/ReadL2Fire.m", "ReadManyL2FireFiles.m", "SRC/ReadManyL2FireFiles.m"]:
    body = fetch(f"https://raw.githubusercontent.com/ForczykResearch/Goes16/master/{path}")
    ls = body.splitlines()
    hits = [(i+1, l.strip()) for i, l in enumerate(ls) if "outlier" in l.lower()]
    comps = [(i+1, l.strip()) for i, l in enumerate(ls) if "FireOutlier" in l and (">" in l or "<" in l or "==" in l)]
    txt = [f"{path}: lines={len(ls)} outlier_lines={len(hits)} FireOutlier_comparisons={comps}"]
    txt += [f"  {n}: {l[:220]}" for n, l in hits[:12]]
    section(f"ForczykResearch/Goes16 {path}", "\n".join(txt))

body = fetch("https://raw.githubusercontent.com/mmidzik/goes-fdc-catalog/master/catalog/goes-18-fdcc/collection.json")
ls = body.splitlines()
hits = [i for i, l in enumerate(ls) if "outlier" in l.lower()]
txt = [f"collection.json lines={len(ls)} outlier_hits={len(hits)} (STAC-style catalog variable listing, descriptions copied from file long_name)"]
for h in hits[:2]: txt.append(" | ".join(ls[max(0,h-1):h+8])[:700])
section("mmidzik/goes-fdc-catalog collection.json", "\n".join(txt))

body = fetch("https://raw.githubusercontent.com/ksharonin/kerchunkC/master/code/jupyter/sliderule_testing.ipynb")
ls = body.splitlines()
hits = [(i+1, l.strip()[:240]) for i, l in enumerate(ls) if "outlier_pixel_count" in l]
txt = [f"sliderule_testing.ipynb outlier lines={len(hits)} (kerchunk reference variable-name list)"]
txt += [f"  {n}: {l}" for n, l in hits[:12]]
section("ksharonin/kerchunkC sliderule_testing.ipynb", "\n".join(txt))

body = fetch("https://raw.githubusercontent.com/cedardevs/onestop-test-data/master/GOES/collections/C01520.xml")
ls = body.splitlines()
hits = [(i+1, l.strip()[:240]) for i, l in enumerate(ls) if "outlier_pixel_count" in l]
txt = [f"C01520.xml outlier lines={len(hits)} (OneStop ISO metadata test collection)"]
txt += [f"  {n}: {l}" for n, l in hits[:12]]
section("cedardevs/onestop-test-data GOES/collections/C01520.xml", "\n".join(txt))

(HERE/"consumer_details.txt").write_text("\n".join(OUT) + "\n")
print("\n".join(OUT)[:6000])
print("wrote consumer_details.txt")
