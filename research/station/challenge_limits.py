"""Bound any per-field version selector and test receipt-clock models on the same raw panel."""

import sys
from collections import Counter, defaultdict
from itertools import batched
from pathlib import Path
from typing import Any

import duckdb

from .challenge_policy import Row, fits
from .decision_timing import delay_certificate, fit
from .falsify import digest
from .falsify_policy import latency
from .falsify_proof import checked, vector
from .falsify_reconstruct import write
from .falsify_transfer import SUMMARY

PANEL = "510a4ace82f091c734400a8110069704750c624220db7c88e32f3a1660386017"


def classify(r: Row) -> str:
    values = [v["flat"] for v in r["versions"].values()]
    if not values or len(r["obs"]) != 4 or None in r["obs"] or any(len(v) != 4 for v in values):
        raise ValueError("requires complete observation and quartet predictions")
    if r["obs"] in values:
        return "whole"
    if all(x in col for x, col in zip(r["obs"], zip(*values, strict=True), strict=True)):
        return "mix"
    if any(all(x is None for x in col) for col in zip(*values, strict=True)):
        contradictory = any(
            x not in col and any(v is not None for v in col) for x, col in zip(r["obs"], zip(*values, strict=True), strict=True)
        )
        return "both" if contradictory else "unavailable"
    return "conflict"


def certificate(rows: list[Row], out: Path) -> None:
    lines = [
        """import DecisionEvidence
open CorrectionEvidence
set_option maxHeartbeats 16000000
abbrev Case := List Vector4 × Vector4
def covers (c : Case) : Bool :=
  (List.range 4).all fun i => c.1.any fun v => v[i]? == c.2[i]?
def whole (c : Case) : Bool := c.1.contains c.2
def conflict (c : Case) : Bool :=
  (List.range 4).any fun i =>
    (c.1.any fun v => (v[i]?.join).isSome) && !(c.1.any fun v => v[i]? == c.2[i]?)
def gap (c : Case) : Bool :=
  (List.range 4).any fun i => !(c.1.any fun v => (v[i]?.join).isSome)
theorem impossible (c : Case) (h : covers c = false) :
    ¬ ∃ pick : Nat → Vector4, ∀ i < 4, pick i ∈ c.1 ∧ (pick i)[i]? = c.2[i]? := by
  rintro ⟨pick,hp⟩
  have yes : covers c = true := by
    unfold covers
    apply List.all_eq_true.mpr
    intro i hi
    obtain ⟨hin,he⟩ := hp i (List.mem_range.mp hi)
    exact List.any_eq_true.mpr ⟨pick i,hin,by simp [he]⟩
  simp [yes] at h
"""
    ]
    for j, chunk in enumerate(batched(rows, 32)):
        records = []
        for r in chunk:
            vs = ",".join(vector(v["flat"]) for v in r["versions"].values())
            records.append("([" + vs + "]," + vector(r["obs"]) + ")")
        lines.append(f"def xs{j} : List Case := [" + ",\n".join(records) + "]")
        n = sum(classify(r) in ("whole", "mix") for r in chunk)
        w = sum(classify(r) == "whole" for r in chunk)
        lines.append(f"example : (xs{j}.filter covers).length = {n} ∧ (xs{j}.filter whole).length = {w} := by decide +kernel")
        conflicts = sum(classify(r) in ("both", "conflict") for r in chunk)
        gaps = sum(classify(r) in ("both", "unavailable") for r in chunk)
        lines.append(f"example : (xs{j}.filter conflict).length = {conflicts} ∧ (xs{j}.filter gap).length = {gaps} := by decide +kernel")
    out.write_text("\n".join(lines) + "\n")


def clocks(base: Path, stamps: set[str]) -> dict[tuple[str, str], list[Row]]:
    hashes = checked(base / "summary.json", SUMMARY)["sha256"]
    groups = defaultdict(list)
    with duckdb.connect(config={"threads": 2}) as db:
        for month in sorted({s[:6] for s in stamps}):
            path = base / ("raw-" + month + ".parquet")
            if digest(path) != hashes[path.name]:
                raise ValueError("GDAS digest")
            recs = db.execute(
                """select stamp, bbb, cycle, seq, num, sid, ry, rm, rd, hr, mi
             from read_parquet(?) where stamp in (select unnest(?)) and bu='ISAI01' and org='SBBR'
             order by stamp,bbb,cycle,num""",
                [str(path), sorted(stamps)],
            )
            keys = [c[0] for c in recs.description]
            for row in recs.fetchall():
                groups[row[0], row[1]].append(dict(zip(keys, row, strict=True)))
    return groups


def run(world: Path, policy: Path, out: Path) -> None:
    rows = [r for r in checked(policy / "21.json", PANEL) if r["status"] == "complete"]
    data = clocks(world / "five.56kKAH/projections", {r["stamp"] for r in rows})
    counts: Counter[str] = Counter()
    votes = defaultdict(list)
    timed = []
    cases = []
    for r in rows:
        status = classify(r)
        versions = r["versions"]
        named = any(v["own"] == r["obs"] for v in versions.values())
        counts[status] += 1
        if named:
            counts[status + "/named"] += 1
        record: dict[str, Any] = dict(stamp=r["stamp"], sid=r["sid"], status=status, named=named)
        cases.append(record)
        if len(versions) != 2 or "O" not in versions:
            continue
        counts["pairs"] += 1
        (suffix,) = set(versions) - {"O"}
        delay = latency(data[r["stamp"], suffix], r["sid"], r["stamp"])
        if delay is None:
            counts["no_clock"] += 1
            continue
        choices = [fits(r, order, "flat", True) for order in [("O", suffix), (suffix, "O")]]
        record.update(delay=delay, fits_numeric=choices)
        timed.append(record)
        if choices[0] != choices[1]:
            votes[delay].append(choices[1])
        else:
            counts["clock_both" if choices[0] else "clock_neither"] += 1
    out.mkdir()
    certificate(rows, out / "Limits.lean")
    bounds = delay_certificate(sorted(votes.items()), out / "Clock.lean")
    results = dict(
        panel=PANEL,
        counts=counts,
        decisive=sum(map(len, votes.values())),
        clock=bounds,
        early=fit(timed, "delay"),
        late=fit(timed, "delay", False),
        n=len(rows),
        proof=digest(out / "Limits.lean"),
    )
    print(results)
    write(out / "cases.json", cases)
    write(out / "limits.json", results)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
