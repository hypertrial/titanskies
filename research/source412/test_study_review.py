"""Synthetic review handoff checks; evidence contents are not scientific proof."""

import hashlib
from dataclasses import asdict

import pytest
from bettong.canonical import canonical_json_bytes, digest_of
from bettong.errors import BettongError
from bettong.ledger import Actor
from bettong.population import Projection, Search
from research.source412 import study_december18 as study

LABELS = ("inventory", "coverage", "decoding", "coordinates", "findings", "controls")


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def review_case(tmp_path, monkeypatch):
    operator = Actor("operator", "op-agent", "op-session")
    verifier = Actor("verifier", "ver-agent", "ver-session")
    reviewer = Actor("falsifier", "review-agent", "review-session")
    spec = Search("a" * 64, Projection("b" * 64, 40, 2), Projection("c" * 64, 80, 4), 2, (0,), 1000)
    contract = {"schema": "bettong.population/1", **asdict(spec)}
    raw_contract = canonical_json_bytes(contract)
    run = tmp_path / "run"
    (run / "projection").mkdir(parents=True)
    (run / "projection/contract.json").write_bytes(raw_contract)
    monkeypatch.setattr(study, "_CONTRACT", sha(raw_contract))

    def counts(n):
        return {"projection_rows": n, "raw_total": n, "retained": n, "excluded": 0, "unexplained": 0, "exclusion_reasons": {}}

    coverage = {"schema": "bettong.population.coverage/2", "targets": counts(2), "candidates": counts(4), "documented_gaps": []}
    evidence = {name: name.encode() for name in LABELS}
    evidence["coverage"] = canonical_json_bytes(coverage)
    folder = tmp_path / "evidence"
    folder.mkdir()
    for name, data in evidence.items():
        (folder / name).write_bytes(data)
    head = "d" * 64
    review = {
        "schema": "bettong.population.review/1",
        "investigation": "source412-table1",
        "candidate_head": head,
        "contract": digest_of(contract),
        "provenance": spec.provenance,
        "targets": asdict(spec.targets),
        "candidates": asdict(spec.candidates),
        "reviewer": reviewer.to_dict(),
        "decision": "PASS",
        "evidence": {key: sha(value) for key, value in evidence.items()},
    }
    path = tmp_path / "review.json"
    outer = {
        "schema": "bettong.population.review/2",
        "review": review,
        "operator": operator.to_dict(),
        "verifier": verifier.to_dict(),
        "lifecycle_head": "f" * 64,
        "verifier_head": "1" * 64,
        "manifest": "e" * 64,
    }
    raw = canonical_json_bytes(outer)
    path.write_bytes(raw)
    plan = {"operator": operator.to_dict(), "trusted": "e" * 64, "handoff": {"review": str(path), "review_sha256": sha(raw)}}
    verification = (verifier, run, head, "f" * 64)
    replay = (tmp_path / "verification.jsonl", "1" * 64)
    return plan, verification, replay, outer, evidence, coverage, path


def test_valid_review_handoff(review_case):
    plan, verification, replay, outer, evidence, _, _ = review_case
    result = study._review(plan, verification, replay)
    assert result is not None
    assert result.reviewer.to_dict() == outer["review"]["reviewer"]
    assert result.review == canonical_json_bytes(outer)
    assert result.digest == plan["handoff"]["review_sha256"]
    assert result.evidence == evidence


@pytest.mark.parametrize("fault", ["head", "actor", "missing", "digest", "coverage", "verifier-head", "no-wrapper"])
def test_review_handoff_refuses_inconsistent_evidence(review_case, fault):
    plan, verification, replay, outer, evidence, coverage, path = review_case
    review = outer["review"]
    if fault == "head":
        review["candidate_head"] = "0" * 64
    elif fault == "actor":
        review["reviewer"]["agent_id"] = plan["operator"]["agent_id"]
    elif fault == "missing":
        (path.parent / "evidence" / "controls").unlink()
    elif fault == "digest":
        (path.parent / "evidence" / "controls").write_bytes(b"altered")
    elif fault == "verifier-head":
        outer["verifier_head"] = "0" * 64
    elif fault == "no-wrapper":
        outer = review
    else:
        coverage["targets"]["unexplained"] = 1
        altered = canonical_json_bytes(coverage)
        (path.parent / "evidence" / "coverage").write_bytes(altered)
        review["evidence"]["coverage"] = sha(altered)
    raw = canonical_json_bytes(outer)
    path.write_bytes(raw)
    plan["handoff"]["review_sha256"] = sha(raw)
    with pytest.raises((BettongError, ValueError, OSError)):
        study._review(plan, verification, replay)
