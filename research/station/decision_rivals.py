"""Cross-check positional rules outside the paired sample, including partial outputs."""

import json
import sys
from collections import Counter, defaultdict
from itertools import permutations
from pathlib import Path
from typing import Any

from .decision_rules import JOINED, classify, key
from .falsify import digest, frozen_report
from .falsify_cert import bits, packet, verified_rows
from .falsify_policy import combine
from .falsify_proof import checked, vector
from .falsify_reconstruct import REPLAY, write
from .falsify_recovery import verified_bytes


def orders(n: int) -> list[tuple[int, ...]]:
    if not 1 <= n <= 4:
        raise ValueError("outside enumerated inventory")
    return [p for k in range(1, n + 1) for p in permutations(range(n), k)]


def replay(frames: list[dict[str, Any]], model: str, order: tuple[int, ...]) -> list[int | None]:
    v: list[int | None] = [None] * 4
    for i in order:
        v = combine(v, frames[i]["pred"][model], 0)
    return v


def compatible(pred: list[int | None], fields: Any, blanks: bool) -> bool:
    return all(
        (k == "numeric" and x == v) or (k == "blank" and (not blanks or x is None)) or k == "alternate"
        for x, (k, v) in zip(pred, fields, strict=True)
    )


def outcomes(a: list[int | None], b: list[int | None], fields: Any) -> dict[str, tuple[bool, bool]]:
    return {mode: (compatible(a, fields, blanks), compatible(b, fields, blanks)) for mode, blanks in (("numeric", False), ("exact", True))}


def packed_frame(frame: dict[str, Any], root: Path) -> tuple[str, bytes]:
    if frame["version"] != 38 or frame["status"] != "match":
        raise ValueError("unexpected mixed-width profile")
    data = packet(root, frame)
    cells = []
    for row, p in zip(frame["rows"], frame["bit_offsets"], strict=True):
        offsets = [[p["temperature"], p["windSpeed"], p["windDirection"], p["pressure"]]]
        if len(row[3]) == 2:
            if row[2] != 9 or (p["direction2"], p["speed2"]) != (p["stat"] + 20, p["stat"] + 29):
                raise ValueError("secondary layout")
            offsets.append([p["stat"] + 41, p["speed2"], p["direction2"], p["stat"] + 6])
        occurrences = []
        for locations, raw in zip(offsets, row[3], strict=True):
            terms = []
            for pos, width, expected in zip(locations, (16, 12, 9, 14), raw, strict=True):
                arg = bits(data, pos, width)
                value, pad = map(int, arg.split())
                if (value >> pad) % (1 << width) != (expected if expected is not None else (1 << width) - 1):
                    raise ValueError("measurement slice")
                terms.append(f"(extract {arg} {width})")
            occurrences.append("quartet " + " ".join(terms))
        cells.append("[" + ",".join(occurrences) + "]")
    return "[" + ",".join(cells) + "]", data


def run(census: Path, source: Path, ed: str, out: Path, root: Path) -> None:
    report = frozen_report(census)
    rows = verified_rows(census, report, ed)
    replayed = {f["sha"]: f for f in map(json.loads, verified_bytes(census.parent / "replay.jsonl", REPLAY).splitlines())}
    joined = checked(source / "joined.json", JOINED[ed])
    pub = {key(x): x for x in joined}
    if len(pub) != len(rows) or len(pub) != len(joined):
        raise ValueError("join")
    totals: Counter[str] = Counter()
    witnesses = []
    groups = defaultdict(list)
    proof = [
        "import DecisionEvidence",
        "open DecisionEvidence DecisionEvidence.Field DecisionEvidence.Rule Source412Evidence SigmaIndependent",
    ]
    known: dict[str, tuple[str, bytes]] = {}
    for row in rows:
        rec = pub[key(row)]
        if any(s[0] != [rec["station"], rec["file"], rec["line"]] for s in row["source"]):
            raise ValueError("source coordinates")
        fields = [classify(cell, row["sid"]) for cell in rec["fields"]]
        if len(fields) != 4 or [v if k == "numeric" else None for k, v in fields] != row["obs"]:
            raise ValueError("observation")
        fs = sorted(row["frames"], key=lambda x: x["sha"])
        ids = tuple(x["sha"] for x in fs)
        if len(set(ids)) != len(fs):
            raise ValueError("repeated frame")
        if any(x["bad_target"] or x["bad_donor"] or x["mixed"] for x in fs):
            totals["ambiguous"] += 1
            continue
        if any(k == "unresolved" for k, _ in fields) or not any(k == "numeric" for k, _ in fields):
            totals["unresolved"] += 1
            continue
        totals["included"] += 1
        groups[ids].append((fs, fields, row["sid"], row["stamp"]))
        if len(fs) != 1:
            continue
        f = fs[0]
        a, b = f["pred"]["flat"], f["pred"]["fixed2"]
        if a == b:
            totals["identical"] += 1
            continue
        item = dict(
            sid=row["sid"], stamp=row["stamp"], header=f["header"], sha=f["sha"], position=f["pos"], flat=a, fixed2=b, fields=fields
        )
        scores = outcomes(a, b, fields)
        for mode, fits in scores.items():
            label = ("neither", "fixed2", "flat", "both")[2 * fits[0] + fits[1]]
            totals[mode + "/" + label] += 1
            item[mode] = label
        fbits = replayed[f["sha"]]
        index = f["pos"] - 1
        if not 0 <= index < len(fbits["rows"]) or fbits["rows"][index][:2] != [row["sid"], row["stamp"]]:
            raise ValueError("target address mismatch")
        if f["sha"] not in known:
            name = f"cells{len(known)}"
            expr, data = packed_frame(fbits, root)
            known[f["sha"]] = name, data
            proof.append(f"def {name} : List (List CorrectionEvidence.Vector4) := {expr}")
        name, data = known[f["sha"]]
        sidbits = bits(data, fbits["bit_offsets"][index]["sid"], 17)
        totals["fixed_numeric_contradiction"] += any(
            k == "numeric" and q is not None and q != v for (k, v), q in zip(fields, b, strict=True)
        )
        item["occurrence"] = f["occ"]
        item["code"] = f["code"]
        witnesses.append(item)
        obs = ",".join(k if v is None else f"{k} ({v} : Int)" for k, v in fields)
        proof.append(f"-- {row['sid']} {row['stamp']} {f['sha']}")
        proof.append(
            f"example : station {sidbits} {row['sid']} = true ∧ "
            f"routingScores {name} {index} {vector(a)} {vector(b)} [{obs}] = "
            f"some ({str(scores['numeric']).lower()}, {str(scores['exact']).lower()}) := by decide +kernel"
        )
    summary: defaultdict[int, Counter[str]] = defaultdict(Counter)
    results = []
    for ids, group in sorted(groups.items()):
        n = len(ids)
        stats = summary[n]
        stats["groups"] += 1
        stats["keys"] += len(group)
        choices = {}
        for model in ("flat", "fixed2", "own"):
            for mode, blanks in (("numeric", False), ("exact", True)):
                k = model + "/" + mode
                choices[k] = [p for p in orders(n) if all(compatible(replay(fs, model, p), fields, blanks) for fs, fields, _, _ in group)]
                stats[k] += bool(choices[k])
        results.append(dict(frames=ids, keys=[(sid, t) for _, _, sid, t in group], ordered_subsets=choices))
    out.mkdir()
    (out / "Rivals.lean").write_text("\n".join(proof) + "\n")
    write(out / "groups.json", results)
    write(out / "witnesses.json", witnesses)
    counts = dict(
        ed=ed,
        rows=len(rows),
        totals=totals,
        disagreements=len(witnesses),
        distinct_frames=len({r["sha"] for r in witnesses}),
        by_size=summary,
        sha={p.name: digest(p) for p in out.iterdir()},
    )
    write(out / "summary.json", counts)
    print(counts)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5]))
