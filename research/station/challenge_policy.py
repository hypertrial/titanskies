"""One fixed suffix order for all stations and times. No per-outcome version selection."""

import json
import sys
from collections import Counter, defaultdict
from itertools import batched, permutations
from pathlib import Path
from typing import Any

from .falsify import digest, scale
from .falsify_cert import bits, packet, quartet
from .falsify_proof import checked, vector
from .falsify_reconstruct import write
from .falsify_recovery import verified_bytes

SUMMARY = "e41efb9d2698be3d5b1ed342883c8d076240ecc05e0ad15047dbceaa7c944a06"
LOCKED = "7a88001c01ed4c6556ee268ff959e714f26a2ba8ac8278841fef3c9f16860451"
LABELS = ("O", "CCA", "CCB", "CCC", "CCD", "CCE")
Row = dict[str, Any]


def rankings(labels: tuple[str, ...]) -> list[tuple[str, ...]]:
    return [p for n in range(1, len(labels) + 1) for p in permutations(labels, n)]


def replay(versions: Row, order: tuple[str, ...], model: str, fill: bool) -> list[int | None]:
    values = [versions[k][model] for k in order if k in versions]
    if not values:
        return [None] * 4
    if not fill:
        return values[0]
    return [next((n for n in col if n is not None), None) for col in zip(*values, strict=True)]


def fits(r: Row, order: tuple[str, ...], model: str, fill: bool) -> bool:
    guess = replay(r["versions"], order, model, fill)
    return all(y is None or x == y for x, y in zip(guess, r["obs"], strict=True))


def scores(rows: list[Row], orders: list[tuple[str, ...]], model: str, fill: bool) -> list[int]:
    # Only the relative order of versions present at this key can change a prediction.
    grouped = defaultdict(list)
    for r in rows:
        grouped[tuple(sorted(r["versions"]))].append(r)
    totals = [0] * len(orders)
    for labels, group in grouped.items():
        local = {p: sum(fits(r, p, model, fill) for r in group) for p in rankings(labels)}
        for j, order in enumerate(orders):
            totals[j] += local.get(tuple(k for k in order if k in labels), 0)
    return totals


def report(rows: list[Row], labels: tuple[str, ...], later: list[Row] | None = None) -> Row:
    orders = rankings(labels)
    result: Row = dict(n=len(rows), orders=len(orders), models={})
    for model in ("flat", "own", "donor", "compact"):
        for fill in (True, False):
            counts = scores(rows, orders, model, fill)
            best = max(counts)
            ids = [j for j, c in enumerate(counts) if c == best]
            order = orders[ids[0]]
            info: Row = dict(best=best, ties=len(ids), first=order, distribution=Counter(counts))
            if later is not None:
                values = scores(later, orders, model, fill)
                info.update(transfer=[min(values[j] for j in ids), max(values[j] for j in ids)], transfer_n=len(later))
            if model == "flat" and fill:
                info["failures"] = [(r["stamp"], r["sid"]) for r in rows if not fits(r, order, model, fill)]
            result["models"][model + ("/fill" if fill else "/whole")] = info
    return result


def versions(frames: list[Row]) -> dict[tuple[str, int], Row]:
    panel: dict[tuple[str, int], Row] = defaultdict(dict)
    for f in frames:
        sid_list = [row[0] for row in f["rows"]]
        suffix = f["header"].split()[3:]
        label = suffix[0] if suffix else "O"
        if label not in LABELS or len(suffix) > 1 or len(sid_list) != len(set(sid_list)):
            raise ValueError("ambiguous frame")
        slots = [(j, k, list(scale(cell))) for j, row in enumerate(f["rows"]) for k, cell in enumerate(row[3])]
        compact = [x for _, _, x in slots if None not in x]
        for i, sid in enumerate(sid_list):
            if not sid:
                continue
            j, k, flat = slots[i]
            key = (f["stamp"], sid)
            if label in panel[key]:
                raise ValueError("competing copies within one label")
            panel[key][label] = dict(
                sha=f["sha"],
                pos=i,
                origin=j,
                occurrence=k + 1,
                source=sid_list[j],
                flat=flat,
                own=list(scale(f["rows"][i][3][0])),
                donor=list(scale(f["rows"][j][3][0])),
                compact=compact[i] if i < len(compact) else [None] * 4,
            )
    return panel


def merge(panel: dict[tuple[str, int], Row], pubs: list[Row]) -> tuple[list[Row], Counter[str]]:
    index = {(r["stamp"], r["sid"]): r for r in pubs}
    if len(index) != len(pubs):
        raise ValueError("duplicate key")
    rows = []
    counts: Counter[str] = Counter()
    for key, v in sorted(panel.items()):
        r = index.get(key)
        if r is None:
            counts["absent"] += 1
        elif any(not f["source"] for f in v.values()):
            counts["anonymous_donor"] += 1
        else:
            counts[r["status"]] += 1
            if r["status"] in ("complete", "partial"):
                rows.append(dict(**r, versions=v))
    return rows, counts


def examples(locked: list[Row], frames: list[Row], world: Path, out: Path) -> None:
    by_sha = {f["sha"]: f for f in frames}
    lines = ["import DecisionEvidence", "open DecisionEvidence DecisionEvidence.Field Source412Evidence SigmaIndependent"]
    selected: list[str] = []
    feature_rows = []
    lines.extend(
        [
            "open CorrectionEvidence",
            "set_option maxRecDepth 8192",
            "set_option maxHeartbeats 16000000",
            "abbrev Inputs := List Nat × List Nat × Nat × Nat × Nat × Nat",
        ]
    )
    for r in locked:
        if r["sid"] != 86971:
            continue
        if set(r["versions"]) != {"O", "CCC"}:
            raise ValueError("third version")
        qs = []
        rosters = []
        positions = []
        for label in ("O", "CCC"):
            f = r["versions"][label]
            frame = by_sha[f["sha"]]
            m = packet(world, frame)
            i, j = f["pos"], f["origin"]
            if f["occurrence"] != 1 or any(len(row[3]) != 2 for row in frame["rows"]):
                raise ValueError("primary layout")
            a, b = [bits(m, frame["bit_offsets"][n]["sid"], 17) for n in (i, j)]
            q = quartet(world, frame, j)
            name = f"ids{len(selected)}{label}"
            rosters.append(name)
            positions.append(i)
            # Compare every packed 17-bit identifier, including the missing marker.
            items = [f"extract {bits(m, loc['sid'], 17)} 17" for loc in frame["bit_offsets"]]
            lines.append(f"def {name} : List Nat := [" + ", ".join(items) + "]")
            lines.append(f"-- {frame['header']} {frame['sha']}")
            lines.append(
                f"example : station {a} 86971 = true ∧ station {b} {f['source']} = true ∧ "
                f"{i} = 2*{j} ∧ {q} = {vector(f['flat'])} := by decide +kernel"
            )
            qs.append(q)
        idx = len(selected)
        lines.append(
            f"def inputs{idx} : Inputs := ({rosters[0]}, {rosters[1]}, {positions[0]}, {positions[1]}, "
            f"availability {qs[0]}, availability {qs[1]})"
        )
        feature_rows.append((qs, r["obs"]))
        obs = ",".join(f"numeric ({n})" for n in r["obs"])
        selected.append(f"({qs[0]},{qs[1]},[{obs}])")
    if len(selected) != 3:
        raise ValueError("target population")
    lines.append("theorem equal01 : inputs0 = inputs1 := by decide +kernel")
    lines.append("theorem equal20 : inputs2 = inputs0 := by decide +kernel")
    for field in range(4):
        terms = []
        for j in (2, 0):
            vs, published = feature_rows[j]
            terms.append((f"({vs[0]})[{field}]?.join", f"({vs[1]})[{field}]?.join", f"(some ({published[field]} : Int))"))
        a, b, u = terms[0]
        c, d, v = terms[1]
        lines.append(
            "example : ¬ ∃ policy : Inputs → Bool, "
            f"(if policy inputs2 then {b} else {a}) = {u} ∧ (if policy inputs0 then {d} else {c}) = {v} := by\n"
            f"  exact incompatible inputs2 inputs0 equal20 ({a}) ({b}) {u} ({c}) ({d}) {v} (by decide +kernel) (by decide +kernel)"
        )
    lines.append("def targets : List Record := [" + ",\n".join(selected) + "]")
    lines.append("example : feasible true targets = [] := by decide +kernel")
    lines.append(
        "example : ¬ ∃ rule, ∀ row ∈ targets, matchesRow true rule row = true := by\n"
        "  rintro ⟨rule,h⟩\n  have bad := (iff_shared true targets rule).mpr h\n"
        "  rw [show feasible true targets = [] by decide +kernel] at bad\n  simp at bad"
    )
    (out / "Conflict.lean").write_text("\n".join(lines) + "\n")


def certify(rows: list[Row], order: tuple[str, ...], out: Path) -> None:
    lines = [
        "import DecisionEvidence",
        "open Source412Evidence",
        "set_option maxHeartbeats 16000000",
        "abbrev Test := List (List (Option Int)) × List (Option Int)",
        "def correct (r : Test) : Bool := r.1.foldr (fun new old => overlay old new) [none,none,none,none] == r.2",
    ]
    for j, chunk in enumerate(batched(rows, 48)):
        records = []
        for r in chunk:
            values = ",".join(vector(r["versions"][k]["flat"]) for k in order if k in r["versions"])
            records.append("([" + values + "]," + vector(r["obs"]) + ")")
        lines.append(f"def test{j} : List Test := [" + ",\n".join(records) + "]")
        n = sum(fits(r, order, "flat", True) for r in chunk)
        lines.append(f"example : (test{j}.filter correct).length = {n} := by decide +kernel")
    out.write_text("\n".join(lines) + "\n")


def run(world: Path, archive: Path, out: Path) -> None:
    summary = checked(archive / "summary.json", SUMMARY)
    fs = [
        f
        for f in map(json.loads, verified_bytes(archive / "frames.jsonl", summary["sha"]["frames.jsonl"]).splitlines())
        if f["status"] == "match"
    ]
    panel = versions(fs)
    panels = {}
    result: Row = dict(keys=len(panel), frames=len(fs), archive=SUMMARY)
    out.mkdir()
    for ed in ("18", "21"):
        name = ed + ".json"
        rows, counts = merge(panel, checked(archive / name, summary["sha"][name]))
        write(out / name, rows)
        panels[ed] = {(r["stamp"], r["sid"]): r for r in rows if r["status"] == "complete"}
        result[ed] = dict(counts=counts, partial=report([r for r in rows if r["status"] == "partial"], LABELS))
    earlier, later = panels["18"], panels["21"]
    result["shared"] = len(earlier.keys() & later.keys())
    result["revised"] = sum(earlier[k]["obs"] != later[k]["obs"] for k in earlier.keys() & later.keys())
    new = [r for k, r in later.items() if k not in earlier]
    result["18"]["complete"] = report(list(earlier.values()), LABELS, new)
    result["21"]["complete"] = report(list(later.values()), LABELS)
    reference = checked(world / "next/locked/21.json", LOCKED)
    locked = []
    for x in reference:
        if x["status"] in ("different", "exact"):
            r = later[x["stamp"], x["sid"]]
            if r["obs"] != x["obs"] or not set(r["versions"]) <= set(LABELS[:4]):
                raise ValueError("locked comparison changed")
            locked.append(r)
    if len(locked) != 103:
        raise ValueError("locked population")
    result["locked"] = report(locked, LABELS[:4])
    result["hours"] = {s: report([r for r in locked if r["stamp"] == s], LABELS[:4]) for s in sorted({r["stamp"] for r in locked})}
    examples(locked, fs, world, out)
    for label, rows in [("locked", locked), ("all", list(later.values()))]:
        info = result["locked"] if label == "locked" else result["21"]["complete"]
        certify(rows, info["models"]["flat/fill"]["first"], out / (label + ".lean"))
    result["digests"] = {p.name: digest(p) for p in out.iterdir()}
    write(out / "policy.json", result)
    for group in [result["locked"], result["18"]["complete"], result["21"]["complete"]]:
        print(group["n"], {k: v["best"] for k, v in group["models"].items()})


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
