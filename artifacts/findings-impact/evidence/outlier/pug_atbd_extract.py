"""Extract verbatim outlier/valid-range definitions from PUG Vol5 v3.0 and
Enterprise Fire ATBD v2.7 text already in-repo. Output pug_atbd_definitions.txt
with source line numbers. READ-ONLY re production code; writes only here."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
EXT = ROOT / "artifacts/goes19-power-minimum-investigation/evidence/external-docs"
OUT = Path(__file__).with_name("pug_atbd_definitions.txt")

def grab(lines, lo, hi, label):
    return [f"\n--- {label} (pug-vol5-v3.txt lines {lo}-{hi}) ---"] + \
           [f"{i+1}|{lines[i].rstrip()}" for i in range(lo-1, min(hi, len(lines)))]

def main():
    pug = (EXT / "pug-vol5-v3.txt").read_text(errors="replace").splitlines()
    atbd = (EXT / "atbd-enterprise-fire-v2.7.txt").read_text(errors="replace").splitlines()
    out = []
    out.append("PUG Vol5 v3.0 (2025-09-11) + Enterprise Fire ATBD v2.7 (2020-10-31), verbatim extracts")
    out.append("Sources: artifacts/goes19-power-minimum-investigation/evidence/external-docs/")
    # locate anchors dynamically
    def find(pat, lines, start=0):
        rx = re.compile(pat)
        return [i+1 for i, l in enumerate(lines) if rx.search(l) and i+1 > start]
    for pat in [r"outlier counts, which are processed", r"Table 5\.20\.1-2",
                r"5\.20\.3\s+Level 2\+ Semi-Static", r"Fire_Parameters\.bin",
                r"fire_temperature_ou", r"valid_range\s+600\.0 1200\.0",
                r"valid_range\s+4000\.0 4000000\.0", r"valid_range\s+75 50000",
                r"valid_range\s+75\.0 50000\.0", r"outside the\s*$"]:
        hits = find(pat, pug)
        out.append(f"\nPUG anchor /{pat}/ at lines: {hits[:12]}")
    # fixed windows from pug-fdcc-excerpt.txt provenance (verified by anchors above at runtime)
    a1 = find(r"outlier counts, which are processed", pug)[0]
    out += grab(pug, a1-3, a1+3, "PUG sec4.6 generic outlier definition")
    a2 = find(r"Table 5\.20\.1-2 Fire", pug)[0]
    out += grab(pug, a2-2, a2+55, "PUG Table 5.20.1-2 measurement ranges + footnotes")
    a3 = find(r"Metadata in the Fire \(HSC\) product provides", pug)[0]
    out += grab(pug, a3, a3+16, "PUG sec5.20.1 metadata paragraph (required measurement range; stats populations)")
    a4 = [h for h in find(r"5\.20\.3\s+Level 2\+ Semi-Static", pug) if h > 20000][0]
    out += grab(pug, a4, a4+62, "PUG sec5.20.3 semi-static params (outlier limits named, values NOT given; Fire_Parameters.bin filenames)")
    for pat, lab in [(r"Temp\s+short", "PUG Table 5.20.6-2 Temp pixel valid_range/scale/offset"),
                     (r"Power\s+float", "PUG Table 5.20.6-2 Power pixel valid_range"),
                     (r"Area\s+short", "PUG Table 5.20.6-2 Area pixel valid_range/scale/offset"),
                     (r"fire_temperature_ou", "PUG Table 5.20.6-2 temp outlier var (long_name/cell_methods)"),
                     (r"fire_area_outlier_pi", "PUG Table 5.20.6-2 area outlier var"),
                     (r"valid_range\s+600\.0 1200\.0", "PUG Table 5.20.6-2 temp summary valid_range"),
                     (r"valid_range\s+4000\.0 4000000\.0", "PUG Table 5.20.6-2 area summary valid_range"),
                     (r"valid_range\s+75\.0 50000\.0", "PUG Table 5.20.6-2 power summary valid_range"),
                     (r"In the event, the\s*$", "PUG sec4.7 clipping to valid range")]:
        hits = find(pat, pug)
        if hits:
            out += grab(pug, max(1, hits[0]-2), hits[0]+22, lab)
        else:
            out.append(f"\n--- {lab}: ANCHOR NOT FOUND /{pat}/ ---")
    hp = [h for h in find(r"fire_radiative_powe", pug) if h > 23399]
    if hp: out += grab(pug, hp[0]-2, hp[0]+24, "PUG Table 5.20.6-2 power outlier var (long_name/cell_methods)")
    a5 = find(r"algorithm generates a data value less", pug)
    if a5:
        out += grab(pug, a5[0]-3, a5[0]+4, "PUG sec4.7 clip rule (anchor2)")
    # ATBD negative search + positive anchors
    out.append("\n=== ATBD Enterprise Fire v2.7 ===")
    for pat in [r"outlier", r"valid_range", r"75 MW", r"50000", r"200000",
                r"square kilometers", r"returned in square kilometers",
                r"greater than 4 km", r"between the minimum allowable fire temperature",
                r"600 K . 1400 K", r"proportion of pixel on fire"]:
        hits = ([i+1 for i, l in enumerate(atbd) if re.search(pat, l, re.I)])
        out.append(f"ATBD /{pat}/ lines: {hits[:15]}")
    def agrab(lo, hi, label):
        return [f"\n--- {label} (atbd-enterprise-fire-v2.7.txt lines {lo}-{hi}) ---"] + \
               [f"{i+1}|{atbd[i].rstrip()}" for i in range(lo-1, min(hi, len(atbd)))]
    h = [i+1 for i, l in enumerate(atbd) if "area of the pixel in square kilometers is calculated" in l]
    if h: out += agrab(h[0]-1, h[0]+17, "ATBD 3.4.2.10 area returned in km2")
    h = [i+1 for i, l in enumerate(atbd) if "pixel area is tested" in l]
    if h: out += agrab(h[0]-1, h[0]+13, "ATBD 3.4.2.11 area >4km2 test / -9 init")
    h = [i+1 for i, l in enumerate(atbd) if "minimum allowable fire temperature" in l]
    if h: out += agrab(h[0]-2, h[0]+10, "ATBD 3.4.2.11 last-chance size=0, temp 350-400K negated")
    h = [i+1 for i, l in enumerate(atbd) if "fires are assumed to emit" in l or "600 K" in l and "1400" in l]
    if h: out += agrab(h[0]-4, h[0]+4, "ATBD FRPMIR 600-1400K approximation validity (not an outlier range)")
    OUT.write_text("\n".join(out) + "\n")
    print("wrote", OUT, len(out), "lines")

if __name__ == "__main__":
    main()
