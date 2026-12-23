"""Exploratory value cutoffs for presence. Never turn an alternate source into a blank."""

import sys
from collections import Counter
from itertools import batched
from pathlib import Path
from typing import Any

from .decision_rivals import compatible
from .decision_rules import JOINED, classify, key
from .falsify import digest, frozen_report
from .falsify_cert import verified_rows
from .falsify_proof import checked, vector
from .falsify_reconstruct import write


def singletons(census: Path, source: Path, ed: str) -> list[dict[str, Any]]:
    rows = verified_rows(census, frozen_report(census), ed)
    joined = checked(source / ed / "joined.json", JOINED[ed])
    pub = {key(x): x for x in joined}
    if len(pub) != len(rows) or len(pub) != len(joined):
        raise ValueError("join cardinality")
    result = []
    for r in rows:
        if len(r["frames"]) != 1:
            continue
        f = r["frames"][0]
        if f["bad_target"] or f["bad_donor"] or f["mixed"]:
            continue
        rec = pub[key(r)]
        if any(s[0] != [rec["station"], rec["file"], rec["line"]] for s in r["source"]):
            raise ValueError("publication address")
        fields = [classify(x, r["sid"]) for x in rec["fields"]]
        if len(fields) != 4 or [v if k == "numeric" else None for k, v in fields] != r["obs"]:
            raise ValueError("published fields")
        if any(k == "unresolved" for k, _ in fields) or not any(k == "numeric" for k, _ in fields):
            continue
        result.append(dict(sid=r["sid"], stamp=r["stamp"], frame=f["sha"], code=f["code"], pred=f["pred"]["flat"], fields=fields))
    return result


def limits(rows: list[dict[str, Any]], index: int) -> tuple[int, int, list[tuple[int, bool]]]:
    examples = [
        (r["pred"][index], r["fields"][index][0] == "numeric")
        for r in rows
        if r["pred"][index] is not None and r["fields"][index][0] in ("numeric", "blank")
    ]
    return max(v for v, p in examples if not p), min(v for v, p in examples if p), examples


def evaluate(rows: list[dict[str, Any]], cuts: dict[int, int]) -> Counter[str]:
    c: Counter[str] = Counter()
    for r in rows:
        v = r["pred"]
        fields = r["fields"]
        screened = [None if x is not None and i in cuts and x < cuts[i] else x for i, x in enumerate(v)]
        raw = compatible(v, fields, True)
        after = compatible(screened, fields, True)
        c["rows"] += 1
        c["before"] += raw
        c["after"] += after
        c["lost"] += raw and not after
        c["gained"] += after and not raw
        c["gained_code9"] += after and not raw and r["code"] == 9
        c["numeric_conflicts"] += not compatible(v, fields, False)
        for i in cuts:
            kind = fields[i][0]
            if v[i] is not None and kind in ("numeric", "blank"):
                c[f"{i}/presence_errors"] += (screened[i] is not None) != (kind == "numeric")
                c[f"{i}/suppressed"] += screened[i] is None
                c[f"{i}/other_code_suppressed"] += screened[i] is None and r["code"] != 9
    return c


def certificate(rows: list[dict[str, Any]], cuts: dict[int, int], lines: list[str], panel: str) -> None:
    for j, chunk in enumerate(batched(rows, 48)):
        records = []
        for r in chunk:
            obs = ",".join(k if v is None else f"{k} ({v} : Int)" for k, v in r["fields"])
            records.append(f"({vector(r['pred'])},[{obs}],{str(r['code'] == 9).lower()})")
        c = evaluate(list(chunk), cuts)
        a, b, d = c["before"] - c["lost"], c["gained_code9"], c["numeric_conflicts"]
        if c["lost"] or c["after"] != a + b or a + b + d != len(chunk):
            raise ValueError("unexpected screening outcome")
        name = f"panel{panel}_{j}"
        lines.append(f"def {name} : List TestRow := [" + ",\n".join(records) + "]")
        lines.append(f"example : screenCounts ({cuts[0]}) ({cuts[3]}) {name} = ({a},{b},{d},0) := by decide +kernel")


def additional_rows(early: list[dict[str, Any]], late: list[dict[str, Any]]) -> list[dict[str, Any]]:
    earlier = {key(r): r for r in early}
    later = {key(r): r for r in late}
    if len(earlier) != len(early) or len(later) != len(late):
        raise ValueError("duplicate single-frame key")
    if any(later.get(k) != row for k, row in earlier.items()):
        raise ValueError("earlier single-frame record changed or missing")
    return [r for k, r in later.items() if k not in earlier]


def run(census: Path, source: Path, out: Path) -> None:
    panels = {ed: singletons(census, source, ed) for ed in ("18", "21")}
    lines = [
        "import DecisionEvidence",
        "open DecisionEvidence DecisionEvidence.Field",
        "set_option maxHeartbeats 16000000",
        "set_option maxRecDepth 8192",
    ]
    report: dict[str, Any] = {}
    cuts = {}
    for ed, rows in panels.items():
        stats = {}
        for i in (0, 3):
            lo, hi, values = limits(rows, i)
            if lo >= hi:
                raise ValueError("no separating cutoff")
            if ed == "18":
                cuts[i] = (lo + hi + 1) // 2
            name = f"obs{ed}_{i}"
            # Multiplicity cannot affect universal membership or sharp endpoints.
            unique = sorted(set(values))
            stats[i] = dict(lo=lo, hi=hi, blank=sum(not p for _, p in values), present=sum(p for _, p in values), distinct=len(unique))
            lines.append(f"def {name} : List (Int × Bool) := {str(unique).lower()}")
            lines.append(
                f"example (cut : Int) : (∀ x ∈ {name}, (cut ≤ x.1 ↔ x.2 = true)) ↔ ({lo} : Int) < cut ∧ cut ≤ ({hi} : Int) := by\n"
                f"  exact sharp_cut ({lo}) ({hi}) cut {name} (by decide +kernel) (by decide +kernel) (by decide +kernel)"
            )
            lines.append(
                f"example : ∀ x ∈ {name}, (({cuts[i]} : Int) ≤ x.1 ↔ x.2 = true) := by\n"
                f"  exact any_cut ({lo}) ({hi}) ({cuts[i]}) {name} (by decide +kernel) (by decide +kernel)"
            )
        report[ed] = dict(limits=stats, results=evaluate(rows, cuts))
    new = additional_rows(panels["18"], panels["21"])
    report["later_only"] = evaluate(new, cuts)
    for label, panel in [("18", panels["18"]), ("21", panels["21"]), ("new", new)]:
        certificate(panel, cuts, lines, label)
    report["cuts"] = cuts
    out.mkdir()
    write(out / "inputs.json", panels)
    (out / "Limits.lean").write_text("\n".join(lines) + "\n")
    report["sha"] = {p.name: digest(p) for p in out.iterdir()}
    write(out / "summary.json", report)
    print(report)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
