"""Constrain one rule per raw frame pair, including observed blanks. No outcome imputation."""

import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from .falsify import digest, frozen_report
from .falsify_cert import verified_rows
from .falsify_policy import combine, pair
from .falsify_proof import POLICY, checked, vector
from .falsify_reconstruct import write
from .falsify_recovery import verified_bytes
from .falsify_release import RELEASES

JOINED = {
    "18": "070c7e01cf745b85c6b5d828ffc83db10f6b0cb9869ada3782df5406167e6751",
    "21": "3b047f65c9d5fc5d4811e31235d7ee332c3ca823c70b1479c1445aec16e1afaa",
}
PINS = {"18": "8a25e4aab2602b037da5c383b52568fc5d348f073645e77cfec6c99d07dac50d", "21": POLICY}
RULES = ("original", "correction", "originalFill", "correctionFill")
PRIORITY = RULES[::-1]
MODELS = (
    "flat",
    "own",
    "fixed2",
    "sorted_flat",
    "adjacent",
    "compact_complete",
    "compact_field",
    "previous_flat",
    "next_flat",
    "donor_primary",
)


def classify(cell: list[str], sid: int) -> tuple[str, int | None]:
    value, m, q, report, source, native = cell
    if not any(cell):
        return "blank", None
    if m or q or not re.fullmatch(r"-?\d+(?:\.\d{1,3})?", value):
        return "unresolved", None
    num = int(Decimal(value) * 1000)
    if (source, report, native) == ("412", "FM94_1", f"WMO-{sid:05d}"):
        return "numeric", num
    if source == "413" and report == "FM15" and re.fullmatch("ICAO-[A-Z0-9]{4}", native):
        return "alternate", num
    return "unresolved", None


def compatible(a: list[int | None], b: list[int | None], fields: Any, censor: bool = True) -> list[str]:
    predictions = (a, b, combine(a, b, 0), combine(a, b, 15))
    return [
        k
        for k, p in zip(RULES, predictions, strict=True)
        if all(kind != "unresolved" and ((censor and kind == "alternate") or x == v) for x, (kind, v) in zip(p, fields, strict=True))
    ]


def key(r: dict[str, Any]) -> tuple[int, str]:
    return r["sid"], r["stamp"]


def load(census: Path, policy: Path, source: Path, ed: str) -> Any:
    report = frozen_report(census)
    rows = verified_rows(census, report, ed)
    pins = json.loads((source / "summary.json").read_bytes())
    if (pins["archive"], pins["edition"], pins["census"]) != (RELEASES[ed][1], ed, report["census_sha256"][ed]):
        raise ValueError("release provenance")
    join = checked(source / "joined.json", JOINED[ed])
    pub = {key(x): x for x in join}
    if len(pub) != len(join) or pub.keys() != {key(x) for x in rows}:
        raise ValueError("census key mismatch")
    frozen = checked(policy / (ed + ".json"), PINS[ed])
    pairs = {key(r): r for r in frozen}
    groups = defaultdict(list)
    categories: Counter[str] = Counter()
    for r in rows:
        rec = pub[key(r)]
        if any(s[0] != [rec["station"], rec["file"], rec["line"]] for s in r["source"]):
            raise ValueError("row provenance")
        fields = [classify(cell, r["sid"]) for cell in rec["fields"]]
        if len(fields) != 4 or [v if k == "numeric" else None for k, v in fields] != r["obs"]:
            raise ValueError("published quartet mismatch")
        status, frames = pair(r)
        categories[status] += 1
        if frames is None:
            continue
        p = pairs[key(r)]
        a, b = frames
        if (
            p["frames"] != [a["sha"], b["sha"]]
            or p["observed"] != r["obs"]
            or [a["pred"]["flat"], b["pred"]["flat"]] != [p["original"], p["correction"]]
        ):
            raise ValueError("policy linkage")
        groups[tuple(p["frames"])].append(dict(**p, fields=fields, inputs=frames, publication=rec))
    if categories["pair"] != len(frozen) or len(pairs) != len(frozen):
        raise ValueError("pair count")
    return groups, categories


def option_sets(rows: list[dict[str, Any]], model: str = "flat", censor: bool = True) -> list[str]:
    allowed = set(RULES)
    for r in rows:
        a, b = [f["pred"][model] for f in r["inputs"]]
        allowed.intersection_update(compatible(a, b, r["fields"], censor))
    return [k for k in RULES if k in allowed]


def signature(r: dict[str, Any]) -> list[int]:
    a, b = r["inputs"]

    # Preserve the ordinal order of the four observation bits.
    def mask(v: list[int | None]) -> int:
        return sum(1 << i for i, x in enumerate(v) if x is not None)

    return [
        r["sid"],
        a["n"],
        b["n"],
        a["pos"],
        b["pos"],
        a["donor"],
        b["donor"],
        a["origin"],
        b["origin"],
        a["occ"],
        b["occ"],
        mask(r["original"]),
        mask(r["correction"]),
    ]


def packet(rows: list[dict[str, Any]]) -> dict[str, Any]:
    r = rows[0]
    if len({(x["stamp"], x["header"], x["suffix"], x["delay"]) for x in rows}) != 1:
        raise ValueError("packet metadata")
    a, b = r["inputs"]
    return dict(
        stamp=r["stamp"],
        family=r["header"][:11],
        suffix=r["suffix"],
        delay=r["delay"],
        frames=r["frames"],
        size=[a["n"], b["n"]],
        keys=len(rows),
        options=option_sets(rows),
        strict=option_sets(rows, censor=False),
        unresolved=any(k == "unresolved" for x in rows for k, _ in x["fields"]),
        alternatives={name: option_sets(rows, name) for name in MODELS if name != "flat"},
    )


def regimes(packets: list[dict[str, Any]]) -> dict[str, Any]:
    """Minimum errors of any function of the selected features. Each pair gets one vote."""
    results = {}
    for fields in [
        (),
        ("family",),
        ("family", "suffix"),
        ("family", "suffix", "size"),
        ("family", "suffix", "size", "delay"),
        ("family", "stamp"),
        ("family", "stamp", "suffix"),
    ]:
        groups = defaultdict(list)
        for i, p in enumerate(packets):
            groups[json.dumps([p[k] for k in fields])].append(i)
        failed: list[dict[str, Any]] = []
        for ids in groups.values():
            errors = min(sum(k not in packets[i]["options"] for i in ids) for k in RULES)
            if errors:
                failed.append(dict(ids=ids, errors=errors))
        results["+".join(fields) or "constant"] = dict(groups=len(groups), failures=failed, minimum_errors=sum(x["errors"] for x in failed))
    return results


def forward(packets: list[dict[str, Any]]) -> Counter[str]:
    """Choose a rule using only earlier hours. Ties use fixed preference, unseen strata use the baseline."""
    scores: Counter[str] = Counter()
    for p in packets:
        past = [x for x in packets if x["stamp"] < p["stamp"] and (x["family"], x["suffix"]) == (p["family"], p["suffix"])]
        rule = max(PRIORITY, key=lambda k: sum(k in x["options"] for x in past))
        p["forward"] = rule
        scores["unseen"] += not past
        scores["correct"] += rule in p["options"]
        scores["baseline_correct"] += "correctionFill" in p["options"]
        scores["total"] += 1
    return scores


def lean_record(r: dict[str, Any]) -> str:
    obs = ",".join(k if v is None else f"{k} ({v} : Int)" for k, v in r["fields"])
    return f"({vector(r['original'])},{vector(r['correction'])},[{obs}])"


def features(rows: list[dict[str, Any]], p: dict[str, Any]) -> list[list[int]]:
    return [
        list(p["family"].encode("ascii")),
        list(p["suffix"].encode("ascii")),
        [] if p["delay"] is None else [p["delay"]],
        *sorted(map(signature, rows)),
    ]


def contradictions(groups: list[list[dict[str, Any]]], packets: list[dict[str, Any]]) -> Any:
    # Retain one conflicting pair per feature class as a compact refutation.
    seen = set()
    for i in range(len(groups)):
        x = features(groups[i], packets[i])
        if str(x) in seen:
            continue
        for j in range(i + 1, len(groups)):
            if not set(packets[i]["options"]).intersection(packets[j]["options"]) and x == features(groups[j], packets[j]):
                seen.add(str(x))
                yield i, j
                break


def certificate(groups: list[list[dict[str, Any]]], packets: list[dict[str, Any]], path: Path) -> dict[str, int]:
    lines = [
        "import DecisionEvidence",
        "open DecisionEvidence DecisionEvidence.Rule DecisionEvidence.Field",
        "set_option maxHeartbeats 16000000",
        "set_option maxRecDepth 8192",
    ]
    first: dict[str, int] = {}
    for i, (rows, p) in enumerate(zip(groups, packets, strict=True)):
        lines.append("-- " + " ".join(p["frames"]))
        lines.append(f"def batch{i} : List Record := [" + ",\n".join(map(lean_record, rows)) + "]")
        for censor, options in (("true", p["options"]), ("false", p["strict"])):
            lines.append(f"example : feasible {censor} batch{i} = [{','.join(options)}] := by decide +kernel")
        if len(p["options"]) == 1:
            first.setdefault(p["options"][0], i)
    if set(first) == set(RULES):
        lines.append(
            "example (library : List Rule) (h : ∀ rows ∈ ["
            + ",".join(f"batch{i}" for i in first.values())
            + "], ∃ k ∈ library, ∀ row ∈ rows, matchesRow true k row = true) : ∀ r : Rule, r ∈ library := by\n  intro r\n  cases r"
        )
        for k in RULES:
            i = first[k]
            lines.append(f"  · exact required batch{i} {k} (by decide +kernel) library (h batch{i} (by simp))")
    for i, j in contradictions(groups, packets):
        x, y = (f"features{k}" for k in (i, j))
        for k, name in ((i, x), (j, y)):
            p = packets[k]
            lines.append(f"def {name} : List (List Nat) := {features(groups[k], p)}")
        lines.append(
            f"example : ¬ ∃ policy : List (List Nat) → Rule, policy {x} ∈ feasible true batch{i} ∧ "
            f"policy {y} ∈ feasible true batch{j} := by"
        )
        lines.append(f"  apply impossible {x} {y} (by decide +kernel) batch{i} batch{j}")
        lines.append("  intro r; cases r <;> decide +kernel")
    with path.open("x") as f:
        f.write("\n".join(lines) + "\n")
    return first


def run(census: Path, policy: Path, source: Path, ed: str, out: Path) -> None:
    groups, counts = load(census, policy, source, ed)
    groups = [groups[k] for k in sorted(groups)]
    # Donor primary uses the raw donor's own first occurrence, independent of target availability.
    report = frozen_report(census)
    raw = verified_bytes(census.parent / "raw.jsonl", report["raw"])
    frames = {f["sha"]: f for f in map(json.loads, raw.splitlines())}
    from .falsify import scale

    discrepancies = []
    field_counts: Counter[str] = Counter()
    for rows in groups:
        for r in rows:
            for f in r["inputs"]:
                row = frames[f["sha"]]["rows"][f["origin"] - 1]
                if row[:2] != [f["donor"], r["stamp"]]:
                    raise ValueError("donor")
                f["pred"]["donor_primary"] = list(scale(row[3][0]))
            for i, (kind, _) in enumerate(r["fields"]):
                field_counts[kind] += 1
                if kind != "numeric" and (r["original"][i] is not None or r["correction"][i] is not None):
                    discrepancies.append([r["sid"], r["stamp"], i, kind, r["publication"]["fields"][i]])
    packets = [packet(rows) for rows in groups]
    if any(p["unresolved"] for p in packets):
        raise ValueError("unresolved metadata: withhold model ranking")
    out.mkdir()
    first = certificate(groups, packets, out / "Cases.lean")
    forced = Counter("+".join(p["options"]) or "none" for p in packets)
    summary = dict(
        edition=ed,
        counts=counts,
        fields=field_counts,
        exceptions=Counter(r[3] for r in discrepancies),
        alternatives={m: sum(bool(p["alternatives"][m]) for p in packets) for m in MODELS if m != "flat"},
        packets=len(packets),
        fits=forced,
        strict_fits=sum(bool(p["strict"]) for p in packets),
        required=first,
        conflicts=list(contradictions(groups, packets)),
        regimes=regimes(packets),
        forward=forward(packets),
    )
    for name, value in [("packets", packets), ("records", groups), ("exceptions", discrepancies)]:
        write(out / (name + ".json"), value)
    summary["digests"] = {p.name: digest(p) for p in out.iterdir()}
    write(out / "summary.json", summary)
    print({k: v for k, v in summary.items() if k not in ("regimes", "digests")})


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], Path(sys.argv[5]))
