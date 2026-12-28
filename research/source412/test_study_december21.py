"""Synthetic December 21 study admission tests; no retained data."""

import copy
import hashlib
import time

import pytest
from bettong.canonical import digest_of
from bettong.ledger import Actor
from research.source412 import study_december21 as study


@pytest.fixture
def plan_case(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "__file__", str(tmp_path / "a/b/c/study_december21.py"))
    data = tmp_path / "titanskies-data"
    evidence = tmp_path / "output/bettong-412-02"
    targets = tmp_path / "targets"
    for path in (data, evidence, targets):
        path.mkdir(parents=True, mode=0o700)
    receipts = {}
    for label in ("census", "revisions", "selection", "weather"):
        path = tmp_path / (label + ".json")
        path.write_text("{}")
        receipts[label] = str(path)
    plan = {
        "operator": Actor("operator", "synthetic-agent", "synthetic-session").to_dict(),
        "trusted": "a" * 64,
        "targets": str(targets),
        "receipts": receipts,
    }
    return data, evidence, evidence / "new-study", plan


@pytest.mark.parametrize(
    "fault",
    [
        "extra",
        "missing-operator",
        "missing-trusted",
        "missing-targets",
        "missing-receipts",
        "extra-receipt",
        "missing-receipt",
        "relative-targets",
        "bad-digest",
        "review",
    ],
)
def test_invalid_plan_refused_before_output(plan_case, fault):
    data, evidence, output, plan = plan_case
    if fault == "extra":
        plan["unknown"] = True
    elif fault.startswith("missing-") and fault != "missing-receipt":
        del plan[fault.removeprefix("missing-")]
    elif fault == "extra-receipt":
        plan["receipts"]["extra"] = str(data)
    elif fault == "missing-receipt":
        del plan["receipts"]["weather"]
    elif fault == "relative-targets":
        plan["targets"] = "relative"
    elif fault == "bad-digest":
        plan["trusted"] = "invalid"
    else:
        plan["handoff"] = {"review": str(data / "review"), "review_sha256": "0" * 64}
    with pytest.raises((ValueError, OSError)):
        study.run(data, evidence, output, plan, deadline=time.monotonic() + 60)
    assert not output.exists()


def test_existing_output_is_not_clobbered(plan_case):
    data, evidence, output, plan = plan_case
    output.mkdir()
    marker = output / "keep"
    marker.write_bytes(b"preserve")
    with pytest.raises((ValueError, OSError)):
        study.run(data, evidence, output, plan, deadline=time.monotonic() + 60)
    assert marker.read_bytes() == b"preserve"


@pytest.mark.parametrize("fault", ["wrong-edition", "stale"])
def test_manifest_rejected_before_output(plan_case, fault):
    data, evidence, output, plan = plan_case
    hashes = dict.fromkeys(plan["receipts"], hashlib.sha256(b"{}").hexdigest())
    plan["trusted"] = digest_of(
        dict(
            schema="bettong.population-evidence/1",
            investigation="source412-table1" if fault == "wrong-edition" else study.INVESTIGATION,
            operator=plan["operator"],
            contract=study.CONTRACT,
            evidence=hashes,
        )
    )
    if fault == "stale":
        (data.parent / "selection.json").write_bytes(b'{"changed":true}')
    with pytest.raises(ValueError, match="December 21 manifest"):
        study.run(data, evidence, output, plan, deadline=time.monotonic() + 60)
    assert not output.exists()


def test_expired_deadline_and_missing_receipt_fail_closed(plan_case):
    data, evidence, output, plan = plan_case
    with pytest.raises(TimeoutError):
        study.run(data, evidence, output, plan, deadline=time.monotonic() - 1)
    assert not output.exists()
    altered = copy.deepcopy(plan)
    (data.parent / "weather.json").unlink()
    with pytest.raises((ValueError, OSError)):
        study.run(data, evidence, output, altered, deadline=time.monotonic() + 60)
    assert not output.exists()
