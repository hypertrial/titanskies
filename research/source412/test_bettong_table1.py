"""Synthetic receipt coherence and exact-comparison tests."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
from bettong.canonical import canonical_json_bytes

spec = importlib.util.spec_from_file_location("table1_test", Path(__file__).with_name("bettong_table1.py"))
table1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(table1)


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


@pytest.fixture
def receipts(monkeypatch):
    census = {"schema": "widget.raw-census/1", "census": "a" * 64, "rows": 2}
    archive = {
        "schema": "widget.archive/1",
        "elapsed": 12.5,
        "workers": 2,
        "days": [{"day": "20260101", "rows": 1}, {"day": "20260102", "rows": 2}],
    }
    bridge = {"schema": "widget.bridge/1", "parquet_sha256": "b" * 64, "rows": 2}
    candidates = {"schema": "widget.candidates/1", "rows": 2, "complete": True}
    targets = {"schema": "widget.targets/1", "pins": {"census": census["census"], "weather": bridge["parquet_sha256"]}, "rows": 2}
    reference = {
        name: encoded(value) for name, value in (("archive", archive), ("bridge", bridge), ("candidates", candidates), ("targets", targets))
    }
    reference["census"] = b"historical different receipt\n"
    monkeypatch.setattr(table1, "CENSUS_PIN", hashlib.sha256(canonical_json_bytes(census)).hexdigest())
    return reference, census, archive, bridge, candidates, targets


def test_exact_receipts_and_permitted_archive_runtime_change(receipts):
    reference, census, archive, bridge, candidates, targets = receipts
    fresh = {**archive, "elapsed": 3599.5, "workers": 4}
    output = table1.compare_fresh(reference, census, fresh, bridge, candidates, targets)
    assert isinstance(output, bytes)
    assert output == table1.compare_fresh(reference, census, fresh, bridge, candidates, targets)


@pytest.mark.parametrize("elapsed", [0, -1, 3600.01, float("nan"), float("inf"), True, "1", None])
def test_invalid_elapsed_is_refused(receipts, elapsed):
    ref, census, archive, bridge, candidates, targets = receipts
    with pytest.raises((ValueError, TypeError)):
        table1.compare_fresh(ref, census, {**archive, "elapsed": elapsed}, bridge, candidates, targets)


@pytest.mark.parametrize("workers", [0, 5, True, 1.0, "1", None])
def test_invalid_worker_count_is_refused(receipts, workers):
    ref, census, archive, bridge, candidates, targets = receipts
    with pytest.raises((ValueError, TypeError)):
        table1.compare_fresh(ref, census, {**archive, "workers": workers}, bridge, candidates, targets)


@pytest.mark.parametrize(
    "fault",
    [
        "archive_extra",
        "archive_missing",
        "archive_reordered",
        "bridge_type",
        "candidates_extra",
        "targets_missing",
        "census_digest",
        "reference_bytes",
    ],
)
def test_drift_extra_missing_and_type_substitution_refused(receipts, fault):
    ref, census, archive, bridge, candidates, targets = copy.deepcopy(receipts)
    if fault == "archive_extra":
        archive["extra"] = 1
    elif fault == "archive_missing":
        del archive["schema"]
    elif fault == "archive_reordered":
        archive["days"].reverse()
    elif fault == "bridge_type":
        bridge["rows"] = True
    elif fault == "candidates_extra":
        candidates["extra"] = 1
    elif fault == "targets_missing":
        del targets["rows"]
    elif fault == "census_digest":
        census["rows"] = 3
    else:
        ref["bridge"] += b" "
    with pytest.raises((ValueError, TypeError)):
        table1.compare_fresh(ref, census, archive, bridge, candidates, targets)


def test_cross_receipt_census_and_weather_bindings(receipts, monkeypatch):
    ref, census, archive, bridge, candidates, targets = copy.deepcopy(receipts)
    census["census"] = "c" * 64
    monkeypatch.setattr(table1, "CENSUS_PIN", hashlib.sha256(canonical_json_bytes(census)).hexdigest())
    with pytest.raises((ValueError, TypeError)):
        table1.compare_fresh(ref, census, archive, bridge, candidates, targets)
    census["census"] = targets["pins"]["census"]
    monkeypatch.setattr(table1, "CENSUS_PIN", hashlib.sha256(canonical_json_bytes(census)).hexdigest())
    bridge["parquet_sha256"] = "d" * 64
    ref["bridge"] = encoded(bridge)
    with pytest.raises((ValueError, TypeError)):
        table1.compare_fresh(ref, census, archive, bridge, candidates, targets)


@pytest.mark.parametrize("elapsed,workers", [(0.001, 1), (3600, 4)])
def test_allowed_runtime_boundaries(receipts, elapsed, workers):
    ref, census, archive, bridge, candidates, targets = receipts
    output = table1.compare_fresh(ref, census, {**archive, "elapsed": elapsed, "workers": workers}, bridge, candidates, targets)
    assert isinstance(output, bytes)


@pytest.mark.parametrize("fault", ["missing", "extra"])
def test_reference_inventory_must_be_exact(receipts, fault):
    ref, census, archive, bridge, candidates, targets = copy.deepcopy(receipts)
    if fault == "missing":
        del ref["targets"]
    else:
        ref["unexpected"] = b"extra"
    with pytest.raises((ValueError, TypeError)):
        table1.compare_fresh(ref, census, archive, bridge, candidates, targets)


@pytest.mark.parametrize("deadline", [9900, 10000, 13600.000001, float("inf"), float("nan")])
def test_deadline_refuses_expiry_and_extension(monkeypatch, deadline):
    monkeypatch.setattr(table1.time, "monotonic", lambda: 10000)
    with pytest.raises(TimeoutError):
        table1._check(deadline)


def test_one_hour_includes_time_spent_in_previous_stage(monkeypatch):
    readings = iter([10000.0, 13599.999, 13600.0])
    monkeypatch.setattr(table1.time, "monotonic", lambda: next(readings))
    table1._check(13600.0)
    table1._check(13600.0)
    with pytest.raises(TimeoutError):
        table1._check(13600.0)


@pytest.fixture
def investigate_case(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace

    from bettong import population_bound, population_recount

    tmp_path.chmod(0o700)
    projections = tmp_path / "projections"
    projections.mkdir()
    entry = {"sha256": "a" * 64, "size": 1, "rows": 1}
    projection = {"outputs": {"target-a": entry, "candidate-a": entry}}
    (projections / "full3-receipt.json").write_bytes(encoded(projection))
    paths = {}
    for key in ("inventory", "locations", "archive", "bridge", "candidates", "targets", "census"):
        path = tmp_path / (key + ".json")
        path.write_bytes(encoded({"fixture": key}))
        paths[key] = path
    dummy = tmp_path / "input"
    dummy.write_bytes(b"input")
    inputs = table1.Inputs(
        projections=projections,
        raw_station_archive=dummy,
        station_reader=dummy,
        members=dummy,
        daily_archives=dummy,
        alternate_roots=(),
        locations=dummy,
        weather=dummy,
        parquet=dummy,
        runtime=dummy,
        census=dummy,
    )
    monkeypatch.setattr(
        table1.historical, "linked_report", lambda reference: {"archive_reference_sha256": "b" * 64, "candidate_sha256": "c" * 64}
    )
    monkeypatch.setattr(table1.census_reader, "replay", lambda *a, **k: {"stage": "census"})
    monkeypatch.setattr(table1.weather_reader, "replay", lambda *a, **k: {"stage": "archive"})
    monkeypatch.setattr(table1.weather_bridge, "audit", lambda *a, **k: {"stage": "bridge"})
    monkeypatch.setattr(table1.candidate_audit, "audit", lambda *a, **k: {"stage": "candidate"})
    monkeypatch.setitem(__import__("sys").modules, "bettong_target_audit", SimpleNamespace(audit=lambda *a, **k: {"stage": "target"}))
    monkeypatch.setattr(table1, "compare_fresh", lambda *a: b"synthetic report")
    calls = []

    def no_new_event(*args, **kwargs):
        pytest.fail("replay must not create another verifier event")

    monkeypatch.setattr(population_bound, "run_bound", no_new_event)
    monkeypatch.setattr(population_recount, "recheck_bound", no_new_event)

    def replay(*args, **kwargs):
        calls.append((args, kwargs))
        return {"hash": "d" * 64}

    monkeypatch.setattr(population_recount, "replay_bound", replay)
    ledger = tmp_path / "existing-verification.jsonl"
    ledger.write_bytes(b"existing event")
    verification = ("independent-verifier", tmp_path / "original-run", "e" * 64, "f" * 64)
    return inputs, paths, tmp_path, ledger, verification, calls, population_recount, time.monotonic() + 60


def call_replay(case, *, replay_arg=None, verification=None):
    inputs, paths, root, ledger, default_verification, _, _, deadline = case
    return table1.investigate(
        inputs,
        paths,
        root / "out",
        operator="operator",
        trusted="a" * 64,
        deadline=deadline,
        verification=default_verification if verification is None else verification,
        replay=(ledger, "d" * 64) if replay_arg is None else replay_arg,
    )


def test_local_replay_reuses_existing_verifier_and_pins(investigate_case):
    _, _, root, ledger, verification, calls, _, _ = investigate_case
    result = call_replay(investigate_case)
    assert result["replayed_verification_head"] == "d" * 64 and result["portable"] is False
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args[1] == verification[1] and args[5] == verification[2] and args[6] == verification[0]
    assert args[7] == ledger and kwargs["verifier_head"] == "d" * 64
    assert kwargs["lifecycle_head"] == verification[3] and kwargs["scratch"] == root / "out/scratch"
    assert ledger.read_bytes() == b"existing event"
    assert not (root / "out/verification.jsonl").exists()


def test_replay_requires_verifier(investigate_case):
    inputs, paths, root, ledger, _, _, _, deadline = investigate_case
    with pytest.raises(ValueError):
        table1.investigate(inputs, paths, root / "out", operator="operator", trusted="a" * 64, deadline=deadline, replay=(ledger, "d" * 64))
    assert not (root / "out").exists()


@pytest.mark.parametrize("fault", ["head", "scratch", "evidence"])
def test_replay_rejects_wrong_head_leftovers_or_changed_evidence(investigate_case, monkeypatch, fault):
    _, paths, root, _, _, _, population_recount, _ = investigate_case

    def corrupt(*args, **kwargs):
        if fault == "scratch":
            (kwargs["scratch"] / "leftover").write_bytes(b"x")
        elif fault == "evidence":
            paths["archive"].write_bytes(b"changed")
        return {"hash": "0" * 64 if fault == "head" else "d" * 64}

    monkeypatch.setattr(population_recount, "replay_bound", corrupt)
    with pytest.raises(ValueError):
        call_replay(investigate_case)
    assert not (root / "out/verification.jsonl").exists()
