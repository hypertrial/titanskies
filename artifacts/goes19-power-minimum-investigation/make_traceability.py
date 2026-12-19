"""Generate verifier traceability artifacts for claims not in summary files (tooling only)."""
from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import h5py
import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
BUNDLE = Path(__file__).resolve().parent
OUT = BUNDLE / "evidence" / "verifier"
OUT.mkdir(parents=True, exist_ok=True)
SLOT = timedelta(minutes=5)


def parse_instant(v: str) -> datetime:
    return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(UTC)


def main() -> int:
    trace: dict[str, object] = {}
    # 1. Sibling equality: fresh merged vs sibling weekly reports.
    fresh = {r["key"]: r for r in json.loads((BUNDLE / "evidence" / "fresh-sepnov-merged-report.json").read_text())["rows"]}
    sib: dict[str, dict] = {}
    for p in sorted((ROOT.parent / "titanskies-data" / "goes19").glob("week-*/report.json")):
        for r in json.loads(p.read_text())["rows"]:
            sib[r["key"]] = r
    common = set(fresh) & set(sib)
    trace["sibling_equality"] = {
        "freshKeys": len(fresh),
        "siblingKeys": len(sib),
        "onlyFresh": len(set(fresh) - set(sib)),
        "onlySibling": len(set(sib) - set(fresh)),
        "common": len(common),
        "sha256Mismatches": sum(1 for k in common if fresh[k].get("sha256") != sib[k].get("sha256")),
        "quantityOrVerificationDiffs": sum(
            1 for k in common
            if fresh[k].get("quantities") != sib[k].get("quantities") or fresh[k].get("verification") != sib[k].get("verification")
        ),
    }
    # 2. Missing slots (Sep-Nov fresh) + concentration by date.
    start = datetime(2026, 9, 1, tzinfo=UTC)
    end = datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC)
    covered = set()
    for r in fresh.values():
        stamp = parse_instant(str(r["scanStart"]))
        covered.add(stamp.replace(second=0, microsecond=0, minute=stamp.minute - stamp.minute % 5))
    missing = []
    slot = start
    while slot <= end:
        if slot not in covered:
            missing.append(slot)
        slot += SLOT
    by_date = Counter(m.strftime("%Y-%m-%d") for m in missing)
    trace["missing_slots_sepnov"] = {
        "expected": int((end - start) // SLOT) + 1,
        "covered": len(covered),
        "missingCount": len(missing),
        "missingByDateTop": dict(by_date.most_common(10)),
        "missingSlots": [m.isoformat() for m in missing],
    }
    # 3. Singleton census from Sep-Nov scalar prepass.
    prepass = [json.loads(l) for l in (BUNDLE / "evidence" / "scalar-prepass-sepnov-sibling.jsonl").read_text().splitlines() if l.strip()]
    census = {}
    for q in ("temperature", "area", "power"):
        sing = [r for r in prepass if r[q].get("count") == 1]
        census[q] = {
            "singletons": len(sing),
            "minRawZero": sum(1 for r in sing if r[q].get("minimum") == 0.0),
            "meanEqualsMax": sum(1 for r in sing if r[q].get("mean") == r[q].get("maximum")),
        }
    trace["singleton_census_sepnov_prepass"] = census
    # 4. Std relative errors from systematic captures.
    sys_recs = [json.loads(l) for l in (BUNDLE / "evidence" / "systematic-captures.jsonl").read_text().splitlines() if l.strip()]
    std_stats = {}
    for q in ("temperature", "area", "power"):
        errs = []
        for r in sys_recs:
            sd = r["capture"]["prod"]["standardDeviation"].get(q, {})
            rec_std = sd.get("recomputed_std_float")
            rep_std = sd.get("reported_std_raw_float")
            if rec_std and rep_std not in (None, -999.0):
                errs.append(abs(rep_std - rec_std) / rec_std)
        errs.sort()
        std_stats[q] = {
            "n": len(errs),
            "medianRelErr": errs[len(errs) // 2] if errs else None,
            "p90RelErr": errs[int(len(errs) * 0.9)] if errs else None,
            "maxRelErr": errs[-1] if errs else None,
        }
    trace["systematic_std_relative_errors"] = std_stats
    # 5. Saturated screen: top-80 Sep-Nov files by reported power count, Mask 11/31 presence.
    by_count = sorted(prepass, key=lambda r: (r["power"].get("count") or 0), reverse=True)[:80]
    sib_files = ROOT.parent / "titanskies-data" / "goes19"
    path_by_name = {}
    for d in sib_files.glob("week-*/files"):
        for p in d.iterdir():
            path_by_name[p.name] = p
    sat_files = 0
    mask11_total = 0
    for r in by_count:
        with h5py.File(path_by_name[r["name"]], "r") as f:
            masks = np.asarray(f["Mask"][()])
        n11 = int(((masks == 11) | (masks == 31)).sum())
        mask11_total += n11
        sat_files += int(n11 > 0)
    trace["saturated_screen_top80_by_power_count"] = {
        "filesScreened": len(by_count),
        "filesWithMask11Or31": sat_files,
        "totalMask11Or31Pixels": mask11_total,
    }
    # 6. Area count-disagreement census across all capture records.
    disagreements = []
    for fname in ("sample-captures.jsonl", "systematic-captures.jsonl", "addendum-may-captures.jsonl"):
        for line in (BUNDLE / "evidence" / fname).read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            rec = r.get("capture") or {}
            aq = rec.get("prod", {}).get("quantities", {}).get("area", {})
            rep = aq.get("reported", {}).get("count")
            recomp = aq.get("recomputed", {}).get("count")
            if rep != recomp:
                disagreements.append({"source": fname, "stratum": r.get("stratum"), "name": r.get("name"),
                                      "reported": rep, "recomputed": recomp})
    trace["area_count_disagreements_all_captures"] = disagreements
    out = OUT / "traceability.json"
    out.write_text(json.dumps(trace, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in trace.items() if k != "missing_slots_sepnov"}, indent=1)[:3000])
    print("missing by date top:", trace["missing_slots_sepnov"]["missingByDateTop"])  # type: ignore[index]
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
