"""Compare the frozen 614 residual cases with independently decoded raw frames.

The retained archive is a sample, not the complete upstream input inventory.
"""

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .challenge_policy import SUMMARY
from .falsify import digest, scale
from .falsify_cert import bits, packet, quartet

CASES = "49b4899fec89c6f9a3e6aa1154018e80ac7d9c66907d74c55c8a190b5ae22a6d"
EVIDENCE = "78c0d0209c0b7f359f32287a7886e9c03f48e0ca48347b087e69e2b321a6a868"
CATEGORIES = {"same_position": 198, "same_violation": 37, "incomplete": 108, "cross_group": 271}
FIELDS = ("temperature", "wind_speed", "wind_direction", "pressure")


def gap(a: str, b: str) -> int:
    return int((datetime.strptime(b, "%Y%m%d%H%M") - datetime.strptime(a, "%Y%m%d%H%M")).total_seconds() // 60)


def analyse(cases: list[dict[str, Any]], evidence: list[dict[str, str]], frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts = Counter(x["category"] for x in cases)
    if dict(counts) != CATEGORIES or len(evidence) != sum(CATEGORIES.values()):
        raise ValueError("unexpected cohort")
    by_stamp = {r["stamp"]: r for r in evidence}
    if len(by_stamp) != sum(CATEGORIES.values()) or {r["stamp"] for r in cases} != set(by_stamp):
        raise ValueError("evidence keys")
    index = defaultdict(list)
    for frame in frames:
        if frame["status"] != "match":
            continue
        suffix = frame["header"].split()[3] if len(frame["header"].split()) == 4 else "-"
        for i, row in enumerate(frame["rows"]):
            for k, value in enumerate(scale(row[3][0])):
                if value is not None:
                    index[row[0], k, value].append((frame, i, suffix))
    result = []
    for case in cases:
        ev = by_stamp[case["stamp"]]
        if [int(ev[k]) for k in ("t", "w", "wd", "p")] != case["observed"]:
            raise ValueError("evidence observation")
        alternatives = {}
        for k, name in enumerate(FIELDS):
            entries = []
            for sid, cycle, seq, suffix, number in case["gdas_fields"][name]:
                matches = []
                for f, pos, raw_suffix in index.get((sid, k, case["observed"][k]), []):
                    if raw_suffix != suffix:
                        continue
                    matches.append(
                        dict(
                            stamp=f["stamp"],
                            gap_minutes=gap(case["stamp"], f["stamp"]),
                            sha=f["sha"],
                            file=f["file"],
                            header=f["header"],
                            position=pos + 1,
                        )
                    )
                entries.append(dict(gdas=[sid, cycle, seq, suffix, number], raw=matches))
            alternatives[name] = entries
        same = []
        routes = []
        donor = int(ev["sid"])
        for f in frames:
            if f.get("stamp") != case["stamp"] or f["status"] != "match":
                continue
            ids = [r[0] for r in f["rows"]]
            suffix = f["header"].split()[3] if len(f["header"].split()) == 4 else "-"
            if 86971 in ids:
                if len(ids) != len(set(ids)) or any(len(x[3]) != 2 for x in f["rows"]):
                    raise ValueError("ambiguous roster or width")
                i = ids.index(86971)
                j, k = divmod(i, 2)
                values = list(scale(f["rows"][j][3][k]))
                routes.append(
                    dict(
                        sha=f["sha"],
                        header=f["header"],
                        target=i + 1,
                        donor=j + 1,
                        donor_id=ids[j],
                        occurrence=k + 1,
                        raw=values,
                        exact=values == case["observed"],
                        same_as_gdas_suffix=suffix == ev["bbb"],
                    )
                )
            if 86971 not in ids or donor not in ids or suffix != ev["target_bbb"] or suffix != ev["bbb"]:
                continue
            i, j = ids.index(86971), ids.index(donor)
            obs = list(scale(f["rows"][j][3][0]))
            same.append(
                dict(
                    sha=f["sha"],
                    header=f["header"],
                    file=f["file"],
                    target=i + 1,
                    donor=j + 1,
                    gdas_target=int(ev["target"]),
                    gdas_donor=int(ev["i"]),
                    donor_id=donor,
                    raw_donor=obs,
                    exact=obs == case["observed"],
                    positional=i == 2 * j,
                )
            )
        result.append(
            dict(
                stamp=case["stamp"],
                category=case["category"],
                observed=case["observed"],
                alternatives=alternatives,
                same_frame=same,
                routes=routes,
            )
        )
    return result


def run(world: Path, archive: Path, out: Path) -> None:
    case_path = world / "five.56kKAH/stable1/cases.jsonl"
    evidence_path = world / "five.56kKAH/projections/evidence.csv"
    if digest(case_path) != CASES or digest(evidence_path) != EVIDENCE:
        raise ValueError("frozen input digest")
    summary_path = archive / "summary.json"
    if digest(summary_path) != SUMMARY:
        raise ValueError("unexpected archive snapshot")
    summary = json.loads(summary_path.read_bytes())
    for name in ("frames.jsonl", "inventory.json"):
        if digest(archive / name) != summary["sha"][name]:
            raise ValueError("archive digest")
    cases = [r for r in map(json.loads, case_path.read_text().splitlines()) if r["category"] in CATEGORIES]
    with evidence_path.open(newline="") as f:
        evidence = list(csv.DictReader(f))
    frames = list(map(json.loads, (archive / "frames.jsonl").read_text().splitlines()))
    rows = analyse(cases, evidence, frames)
    by_sha = {f["sha"]: f for f in frames if f["status"] == "match"}
    proof = [
        "import Source412Evidence",
        "open Source412Evidence SigmaIndependent",
        "set_option maxRecDepth 8192",
        "set_option maxHeartbeats 4000000",
    ]
    counts: Counter[str] = Counter()
    for row in rows:
        counts["cases/" + row["category"]] += 1
        for name, entries in row["alternatives"].items():
            gaps = [m["gap_minutes"] for x in entries for m in x["raw"]]
            for label, predicate in (("original", lambda n: n == 0), ("following_hour", lambda n: n == 60), ("other", lambda n: n != 0)):
                counts["cases_with_" + label + "/" + row["category"] + "/" + name] += any(predicate(n) for n in gaps)
            counts["field_candidates/" + row["category"] + "/" + name] += len(entries)
            counts["field_candidates_original/" + row["category"] + "/" + name] += sum(
                any(m["gap_minutes"] == 0 for m in x["raw"]) for x in entries
            )
        counts["with_target/" + row["category"]] += bool(row["routes"])
        counts["any_exact/" + row["category"]] += any(h["exact"] for h in row["routes"])
        for hit in row["same_frame"]:
            counts["same_frame/" + row["category"]] += 1
            counts["same_frame_exact/" + row["category"]] += hit["exact"]
            counts["same_frame_positional/" + row["category"]] += hit["positional"]
            counts["gdas_roster_diff/" + row["category"]] += (hit["target"], hit["donor"]) != (hit["gdas_target"], hit["gdas_donor"])
        for hit in row["routes"]:
            if not hit["exact"] or hit["occurrence"] != 1 or not hit["donor_id"]:
                continue
            f = by_sha[hit["sha"]]
            msg = packet(world, f)
            i, j = hit["target"] - 1, hit["donor"] - 1
            q = quartet(world, f, j)
            v = "[" + ",".join(f"some ({n} : Int)" for n in row["observed"]) + "]"
            target_bits = bits(msg, f["bit_offsets"][i]["sid"], 17)
            donor_bits = bits(msg, f["bit_offsets"][j]["sid"], 17)
            proof.append(f"-- {row['stamp']} {hit['header']} {hit['sha']}")
            proof.append(
                f"example : station {target_bits} 86971 = true ∧ station {donor_bits} {hit['donor_id']} = true ∧ "
                f"{q} = {v} ∧ WorldSigma.donorIndex {i + 1} = {j} ∧ {i} = 2*{j} := by decide +kernel"
            )
            counts["certificates"] += 1
    out.mkdir(parents=True, exist_ok=False)
    (out / "cases.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    (out / "Historical.lean").write_text("\n".join(proof) + "\n")
    report = dict(
        counts=counts,
        archive_summary_sha=digest(summary_path),
        frames_sha=summary["sha"]["frames.jsonl"],
        cases_sha=CASES,
        evidence_sha=EVIDENCE,
        input_files=sorted(json.loads((archive / "inventory.json").read_bytes())["files"]),
    )
    (out / "summary.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: challenge_history WORLD ARCHIVE OUTPUT")
    run(*map(Path, sys.argv[1:]))
