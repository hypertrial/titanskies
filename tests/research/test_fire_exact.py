import hashlib
import json
import random
from fractions import Fraction

import pytest
from research.fire_exact import bounds, check, replay
from research.fire_inputs import CONTRACT, decode, inventory

from ingest.fire.lean import build_lean_line
from ingest.fire.verification import explicit_consistency_sat


def test_exact_against_real_solver():
    rng = random.Random(412)
    cases = []
    expected = []
    for i in range(160):
        intervals = []
        for _ in range(1 + i % 6):
            a = Fraction(rng.randrange(6), 3)
            intervals.append((a, a + Fraction(rng.randrange(5), 4)))
        reported = {
            name: Fraction(rng.randrange(8), 3) if (1 + i % 7) & (1 << j) else None for j, name in enumerate(("minimum", "maximum", "mean"))
        }
        tolerances = {k: Fraction(rng.randrange(3), 4) for k in reported}
        args = dict(intervals=intervals, reported=reported, tolerances=tolerances)
        cases.append(bounds(build_lean_line(**args)))
        feasible = explicit_consistency_sat(**args)
        assert feasible is not None
        expected.append("SAT" if feasible else "UNSAT")
    assert check(cases) == expected
    assert set(expected) == {"SAT", "UNSAT"}


def test_extrema_witness_and_large_population():
    assert check(
        [
            (0, 0, 10, 10, 0, 0, 0, 10, 0, 10),
            (0, 0, 10, 10, 10, 10, 0, 10, 0, 10),
            (0, 0, 10, 10, 10, 10, *([0, 10] * 50)),
            (1, 2, 2, 3, 2, 2, 0, 4),
        ]
    ) == ["UNSAT", "SAT", "SAT", "SAT"]
    for claim in ["FIRE1 0 0 0 1 0 0 0 0 0 0", "FIRE1 1 1 0 1 3 2 0 0 0 0 1 0", "bad 1 1 0 0 1 2 0 0 0 0 0 0"]:
        with pytest.raises(ValueError):
            bounds(claim)


def test_tampered_receipts_and_batches(tmp_path, monkeypatch):
    receipt = tmp_path / "receipt"
    name = "OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc"
    row = {"interpretationId": CONTRACT.policy.policy_id, "key": name, "sha256": "a" * 64, "verification": {}}
    receipt.write_text((json.dumps(row) + "\n") * 2)
    with pytest.raises(ValueError, match="duplicate"):
        inventory([receipt])
    receipt.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="changed source"):
        decode((receipt, row["sha256"], {}))
    f = tmp_path / "2026-05-25.jsonl"
    f.write_text(json.dumps(dict(file=name, sha256=row["sha256"], baseline={}, claims={q: "EMPTY" for q in CONTRACT.policy.quantities})))
    f.with_suffix(".sha256").write_text(hashlib.sha256(f.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="missing v2 comparison"):
        replay(tmp_path, [receipt])
    monkeypatch.setattr(
        "research.fire_exact.empty_verdicts", lambda path, digest, names: {q: {"checked": [], "verdict": "SAT"} for q in names}
    )
    row["verification"] = {q: "SAT" for q in CONTRACT.policy.quantities}
    row["verification"]["power"] = "UNSAT"
    receipt.write_text(json.dumps(row))
    item = json.loads(f.read_text())
    item["baseline"] = row["verification"]
    f.write_text(json.dumps(item))
    f.with_suffix(".sha256").write_text(hashlib.sha256(f.read_bytes()).hexdigest())
    from research.fire_evidence import checked_batch

    summary = replay(tmp_path, [receipt])
    assert checked_batch(f, summary) == f.read_bytes()
    assert summary["differences"] == [(name, "power", "UNSAT", "SAT")]
    f.write_text(json.dumps(item, sort_keys=True) + "\n")
    f.with_suffix(".sha256").write_text(hashlib.sha256(f.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="unverified claim batch"):
        checked_batch(f, summary)
    f.write_text("")
    with pytest.raises(ValueError, match="changed batch"):
        replay(tmp_path, [receipt])


def test_other_contradiction_is_not_zero_minimum_evidence():
    from research.fire_evidence import minimum_evidence, omit_minimum

    claim = "FIRE1 1 1 1 1 5 5 5 0 5 0 9 0"
    assert check([bounds(claim), omit_minimum(claim)]) == ["UNSAT", "UNSAT"]
    assert minimum_evidence(dict(recomputedMinimum="5", reportedMinimum="5")) == "exception"
    assert minimum_evidence(dict(recomputedMinimum="5", reportedMinimum="0")) == "positive_with_reported_zero"


def test_receipt_identity(tmp_path):
    from research.fire_evidence import bind_receipts

    path = tmp_path / "scan.nc"
    old = {"power": "SAT"}
    records = {1: (path, "original", old)}
    verdicts = {path.name: {"sha256": "original", "baseline": old}}
    bind_receipts(records, verdicts)
    for digest, baseline in [("changed", old), ("original", {"power": "UNSAT"})]:
        with pytest.raises(ValueError, match="receipt changed"):
            bind_receipts({1: (path, digest, baseline)}, verdicts)
