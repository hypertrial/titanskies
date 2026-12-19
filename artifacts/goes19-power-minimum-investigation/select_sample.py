"""Select the stratified Phase 3 sample + systematic Phase 4 sample (tooling only).

Inputs: sibling Sep-Nov scalar prepass JSONL + weekly report.json rows.
Outputs: sample-manifest.json (S0-S7 strata, ~35 files) and
systematic-manifest.json (every 100th prepass row by name, for corpus
invariants). Paths point at the sibling archive; fresh-cache counterparts are
matched by filename + SHA-256 at verification time.
"""
from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import h5py
import numpy as np

BUNDLE = Path(__file__).resolve().parent
SIBLING = BUNDLE.parent.parent.parent / "titanskies-data" / "goes19"


def main() -> int:
    prepass = [json.loads(l) for l in (BUNDLE / "evidence" / "scalar-prepass-sepnov-sibling.jsonl").read_text().splitlines() if l.strip()]
    by_name: dict[str, Path] = {}
    for d in sorted(SIBLING.glob("week-*/files")):
        for p in d.iterdir():
            by_name[p.name] = p
    rows_by_name: dict[str, dict] = {}
    for rp in sorted(SIBLING.glob("week-*/report.json")):
        for row in json.loads(rp.read_text())["rows"]:
            rows_by_name[Path(row["key"]).name] = row

    def entry(stratum: str, name: str, note: str = "") -> dict:
        pp = next(r for r in prepass if r["name"] == name)
        row = rows_by_name.get(name, {})
        return {
            "stratum": stratum,
            "name": name,
            "path": str(by_name[name]),
            "note": note,
            "reportedPowerCount": pp["power"].get("count"),
            "reportedPowerMinimum": pp["power"].get("minimum"),
            "reportedTempCount": pp["temperature"].get("count"),
            "reportedAreaCount": pp["area"].get("count"),
            "recomputedPowerMinimum": row.get("quantities", {}).get("power", {}).get("recomputedMinimum"),
            "verificationPower": row.get("verification", {}).get("power"),
            "sha256_report_row": row.get("sha256"),
        }

    def hour_of(name: str) -> int:
        # filename ..._sYYYYDOYHHMMSS... -> HH
        s = name.split("_s2026")[1][:7]
        return int(s[3:5])

    manifest: list[dict] = []
    # S1 singletons: spread across sorted names, mix of day/night hours.
    singles = sorted(r["name"] for r in prepass if r["power"].get("count") == 1)
    picks = [singles[0], singles[len(singles) // 3], singles[len(singles) // 2],
             singles[2 * len(singles) // 3], singles[-1]]
    day = next(n for n in singles if 15 <= hour_of(n) <= 21)
    night = next(n for n in singles if hour_of(n) <= 5)
    for i, name in enumerate(dict.fromkeys([*picks, day, night])):  # 6 unique-ish
        manifest.append(entry("S1_singleton", name, f"singleton index pick {i}"))
    # S2 n=2-10 bins.
    for lo, hi in [(2, 3), (4, 5), (6, 8), (9, 10)]:
        in_bin = sorted(r["name"] for r in prepass if lo <= (r["power"].get("count") or 0) <= hi)
        for name in (in_bin[0], in_bin[len(in_bin) // 2]):
            manifest.append(entry(f"S2_n{lo}-{hi}", name))
    # S3 large-n: four largest reported power counts.
    by_count = sorted(prepass, key=lambda r: (r["power"].get("count") or 0), reverse=True)
    for r in by_count[:4]:
        manifest.append(entry("S3_large_n", r["name"], f"reported power count {r['power'].get('count')}"))
    # S4 empty power.
    empties = sorted(r["name"] for r in prepass if not (r["power"].get("count") or 0) > 0)
    for name in [empties[0], empties[len(empties) // 3], empties[2 * len(empties) // 3], empties[-1]]:
        manifest.append(entry("S4_empty_power", name))
    # S5 smallest recomputed power minima from report rows.
    cand = []
    for name, row in rows_by_name.items():
        q = row.get("quantities", {}).get("power", {})
        if q.get("recomputedMinimum") is not None:
            cand.append((Fraction(str(q["recomputedMinimum"])), name))
    cand.sort()
    for fr, name in cand[:3]:
        manifest.append(entry("S5_smallest_recomputed_min", name, f"recomputed min {fr}"))
    # S6 saturated-mask presence: screen largest-count files' Mask grids (capped).
    picked6: list[str] = []
    for r in by_count[:80]:
        if len(picked6) >= 4:
            break
        path = by_name[r["name"]]
        with h5py.File(path, "r") as f:
            masks = np.asarray(f["Mask"][()])
        sat = {int(k): int(v) for k, v in zip(*np.unique(masks, return_counts=True)) if int(k) in (11, 31)}
        if sat:
            picked6.append(r["name"])
            manifest.append(entry("S6_saturated_present", r["name"], f"saturated mask counts {sat}"))
    # S7 M4 (3 of 7 sibling M4 files) + matched M6 same-week (3).
    m4 = sorted(n for n in by_name if "-M4_" in n)
    m6 = sorted(n for n in by_name if "-M6_" in n and n not in [e["name"] for e in manifest])
    for name in m4[::2][:3]:
        manifest.append(entry("S7_M4", name))
    for name in m6[::7000][:3]:
        manifest.append(entry("S7_M6_matched", name))

    # S8 area raw-minimum == -9.0 (Sep-Nov sibling; May fresh addendum captured separately).
    neg9 = sorted(r["name"] for r in prepass if r["area"].get("minimum") == -9.0 and (r["area"].get("count") or 0) > 0)
    for name in neg9[:: max(1, len(neg9) // 2)][:2]:
        manifest.append(entry("S8_area_raw_minus9", name))
    out = BUNDLE / "evidence" / "sample-manifest.json"
    out.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"sample manifest: {len(manifest)} entries -> {out}")
    for e in manifest:
        print(e["stratum"], e["name"], "pcount=", e["reportedPowerCount"])

    # Systematic Phase 4 sample: every 100th prepass row by name.
    ordered = sorted(prepass, key=lambda r: r["name"])
    systematic = [r["name"] for r in ordered[::100]]
    sys_path = BUNDLE / "evidence" / "systematic-manifest.json"
    sys_path.write_text(json.dumps(
        [{"stratum": "SYS_every100", "name": n, "path": str(by_name[n])} for n in systematic], indent=1) + "\n",
        encoding="utf-8")
    print(f"systematic manifest: {len(systematic)} entries -> {sys_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
