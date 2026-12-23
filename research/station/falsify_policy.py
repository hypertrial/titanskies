"""Enumerate field precedence and suffix rules for original/correction pairs."""

import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from .falsify import classify, digest, frozen_report
from .falsify_cert import verified_rows
from .falsify_reconstruct import load, unique, write

ALL = (0, 1, 2, 3)


def pair(row):
    frames = row["frames"]
    if len(frames) != 2:
        return "other_count", None
    a, b = sorted(frames, key=lambda x: x["header"])
    if not re.fullmatch(r"[A-Z]{4}\d{2} [A-Z0-9]{4} " + row["stamp"][6:], a["header"]) or not re.fullmatch(
        re.escape(a["header"]) + r" CC[A-Z]", b["header"]
    ):
        return "other_header", None
    if any(f["bad_target"] or f["bad_donor"] or f["mixed"] for f in (a, b)):
        return "ambiguous_address", None
    return "pair", (a, b)


def combine(a, b, mask):
    """Bit i gives the correction precedence for field i. Fall back only on missing."""
    if len(a) != 4 or len(b) != 4 or not 0 <= mask < 16:
        raise ValueError("policy inputs")
    return [y if x is None or (y is not None and mask & (1 << i)) else x for i, (x, y) in enumerate(zip(a, b, strict=True))]


def preference(a, b, obs):
    return "".join(
        "-" if None in (x, y, z) or x == y else "A" if x == z else "B" if y == z else "X" for x, y, z in zip(a, b, obs, strict=True)
    )


def latency(records, sid, stamp):
    """GDAS receipt time is a proxy only. Require target identity and consistent time."""
    if not unique(records) or not any(r["sid"] == sid for r in records):
        return None
    clocks = {tuple(r[k] for k in ("ry", "rm", "rd", "hr", "mi")) for r in records}
    if len(clocks) != 1:
        return None
    try:
        dt = datetime(*clocks.pop()) - datetime.strptime(stamp, "%Y%m%d%H%M")
    except (ValueError, TypeError):
        return None
    return int(dt.total_seconds() // 60) if dt.total_seconds() >= 0 else None


def analyze(rows, gd):
    outcomes = Counter()
    evidence = []
    scores = defaultdict(Counter)
    for row in rows:
        state, frames = pair(row)
        outcomes[state] += 1
        if frames is None:
            continue
        a, b = frames
        family = a["header"][:11]
        label = b["header"].split()[-1]
        stamp = row["stamp"]
        sid = row["sid"]
        obs = row["obs"]
        delay = latency(gd.get((stamp, label), []), sid, stamp) if family == "ISAI01 SBBR" else None
        first, second = (x["pred"]["flat"] for x in frames)
        choices = {f"mask-{m}": combine(first, second, m) for m in range(16)}
        choices.update(original=first, correction=second, named=combine(a["pred"]["own"], b["pred"]["own"], 15))
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            choices["through-" + letter] = choices["mask-15" if label[-1] <= letter else "mask-0"]
        verdict = {name: classify(pred, obs, ALL) for name, pred in choices.items()}
        distinction = preference(first, second, obs)
        masks = [m for m in range(16) if verdict["mask-" + str(m)] == "match"]
        evidence.append(
            dict(
                sid=sid,
                stamp=stamp,
                header=a["header"],
                suffix=label,
                frames=[a["sha"], b["sha"]],
                original=first,
                correction=second,
                observed=obs,
                preference=distinction,
                delay=delay,
                masks=masks,
            )
        )
        for scope in ("all", family):
            counts = scores[scope]
            counts["pairs"] += 1
            counts["preference/" + distinction] += 1
            counts["decisive" if distinction != "----" else "no_conflict"] += 1
            for name, v in verdict.items():
                counts[name + "/" + v] += 1
            if None not in obs:
                counts["complete"] += 1
                counts["any_mask"] += bool(masks)
                counts["mixed_required"] += bool(masks) and obs != first and obs != second
                if all(None not in x for x in (first, second)):
                    counts["both_complete"] += 1
                    for name, v in verdict.items():
                        counts["common/" + name + "/" + v] += 1
    return outcomes, scores, evidence


def thresholds(records):
    """All distinct dichotomies induced by a single elapsed-minute threshold."""
    sample = [r for r in records if r["delay"] is not None and set(r["preference"]) & set("AB")]
    rows = []
    for threshold in [-1] + sorted({r["delay"] for r in sample}):
        for early in (True, False):
            matches = sum(set(row["preference"]) - {"-"} == ({"B"} if (row["delay"] <= threshold) == early else {"A"}) for row in sample)
            rows.append(dict(through=threshold, early_correction=early, matches=matches, total=len(sample)))
    return rows


def run(root, review, out):
    _, gd = load(root, review)
    census = review / "census"
    report = frozen_report(census)
    out.mkdir()
    results = {}
    for ed in ("18", "21"):
        pop, scores, rows = analyze(verified_rows(census, report, ed), gd)
        write(out / (ed + ".json"), rows)
        grid = thresholds(rows)
        results[ed] = dict(population=pop, scores=scores, thresholds=grid, sha=digest(out / (ed + ".json")))
        print(ed, pop, sorted(grid, key=lambda x: -x["matches"])[:2])
        for k, v in scores.items():
            print(
                k,
                {
                    key: v[key]
                    for key in [
                        "pairs",
                        "complete",
                        "any_mask",
                        "mixed_required",
                        "both_complete",
                        "mask-15/match",
                        "mask-0/match",
                        "named/match",
                        "decisive",
                    ]
                },
            )
    write(out / "summary.json", dict(results=results, census=digest(census / "report.json"), source=digest(Path(__file__))))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
