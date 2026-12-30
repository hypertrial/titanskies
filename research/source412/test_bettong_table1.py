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


@pytest.mark.parametrize("workers", [0, 7, True, 1.0, "1", None])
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


@pytest.mark.parametrize("elapsed,workers", [(0.001, 1), (3600, 4), (3600, 5), (3600, 6)])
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


@pytest.fixture
def dual_receipts(receipts, monkeypatch):
    import datetime as dt

    import bettong_adpsfc

    ref, census, archive, bridge, candidates, targets = copy.deepcopy(receipts)
    census.update(
        archive="c" * 64,
        members="d" * 64,
        member_log="e" * 64,
        files=2,
        rows=3,
        census_bytes=99,
        counts="f" * 64,
        decoder="8" * 64,
        source="9" * 64,
    )
    monkeypatch.setattr(table1, "CENSUS_PIN", hashlib.sha256(canonical_json_bytes(census)).hexdigest())
    table_pin = "7" * 64
    monkeypatch.setattr(bettong_adpsfc, "TABLE_SHA", table_pin)
    days = []
    for i in range(266):
        day = (dt.date(2026, 3, 30) + dt.timedelta(days=i)).strftime("%Y%m%d")
        cycles = ("00", "06", "12") if day == "20260901" else ("00", "06", "12", "18")
        days.append({"day": day, "cycles": {cycle: {"valid": 1, "excluded": 0, "messages": 1} for cycle in cycles}})
    archive["days"] = days
    archive["complete"] = True
    archive["scope"] = "raw weather decoding and location comparison"
    ref["archive"] = encoded(archive)
    archive["scope"] = "two raw weather decoders and location comparison"
    archive["second_table_sha256"] = table_pin
    archive["days"] = [{**day, "second_table_sha256": table_pin} for day in days]
    assets = {
        "reader": {"bytes": 1, "sha256": "1" * 64},
        "source": {"bytes": 2, "sha256": "2" * 64},
        "feeder": {"bytes": 3, "sha256": "3" * 64},
    }
    second = {
        "schema": "source412.second-census/1",
        "assets": assets,
        **{name: census[name] for name in ("archive", "members", "member_log", "files", "rows", "census", "census_bytes", "counts")},
    }
    return ref, census, archive, bridge, candidates, targets, second, assets


def test_dual_receipts_compare_with_historical_reference(dual_receipts):
    result = table1.compare_dual(*dual_receipts)
    assert isinstance(result, bytes)


@pytest.mark.parametrize("field", ["archive", "members", "member_log", "files", "rows", "census", "census_bytes", "counts"])
def test_dual_second_station_mismatch_refused(dual_receipts, field):
    args = copy.deepcopy(dual_receipts)
    args[6][field] = -1 if field in ("files", "rows", "census_bytes") else "0" * 64
    with pytest.raises((ValueError, TypeError, KeyError)):
        table1.compare_dual(*args)


@pytest.mark.parametrize("fault", ["table", "day_table", "missing_day", "duplicate_day", "cycle", "assets"])
def test_dual_weather_or_asset_mismatch_refused(dual_receipts, fault):
    args = copy.deepcopy(dual_receipts)
    archive, second = args[2], args[6]
    if fault == "table":
        archive["second_table_sha256"] = "0" * 64
    elif fault == "day_table":
        archive["days"][0]["second_table_sha256"] = "0" * 64
    elif fault == "missing_day":
        archive["days"].pop()
    elif fault == "duplicate_day":
        archive["days"][1] = copy.deepcopy(archive["days"][0])
    elif fault == "cycle":
        del archive["days"][0]["cycles"]["00"]
    else:
        second["assets"] = copy.deepcopy(second["assets"])
        second["assets"]["reader"]["sha256"] = "0" * 64
    with pytest.raises((ValueError, TypeError, KeyError)):
        table1.compare_dual(*args)


def test_dual_reviewed_replay_delegates_all_bindings(investigate_case, monkeypatch):
    inputs, paths, root, ledger, verification, _, population_recount, deadline = investigate_case
    calls = []
    assets = {"reader": {"bytes": 1, "sha256": "1" * 64}}
    dual = table1.DualReaders(reader=root / "second-reader", assets=assets, table=root / "table")
    review = table1.Review(reviewer="reviewer", review=b"review bytes", digest="9" * 64, evidence={"proof": b"data"})
    monkeypatch.setattr(table1.census_reader, "second_census", lambda *a, **k: {"second": True})

    def weather(*args, **kwargs):
        calls.append(("weather", kwargs))
        return {"dual": True}

    def compare(*args):
        assert args[-1] == assets and args[-2] == {"second": True}
        return b"synthetic report"

    def reviewed(*args, **kwargs):
        calls.append(("review", args, kwargs))
        return {"verifier_head": "d" * 64, "review": review.digest, "raw_recomputed": False}

    monkeypatch.setattr(table1.weather_reader, "replay", weather)
    monkeypatch.setattr(table1, "compare_dual", compare)
    monkeypatch.setattr(population_recount, "replay_review_bound", reviewed)
    result = table1.investigate(
        inputs,
        paths,
        root / "out",
        operator="operator",
        trusted="a" * 64,
        deadline=deadline,
        verification=verification,
        replay=(ledger, "d" * 64),
        dual=dual,
        review=review,
    )
    assert result["reviewed"]["review"] == review.digest
    assert calls[0][1]["second_table"] == dual.table
    args, kwargs = calls[1][1:]
    assert args[7] == ledger and kwargs["verifier_head"] == "d" * 64
    assert kwargs["reviewer"] == review.reviewer and kwargs["review"] == review.review
    assert kwargs["review_digest"] == review.digest and kwargs["review_evidence"] == review.evidence
    assert not (root / "out/verification.jsonl").exists()


def test_review_without_replay_is_refused_before_stages(investigate_case):
    inputs, paths, root, _, verification, _, _, deadline = investigate_case
    review = table1.Review(reviewer="reviewer", review=b"review", digest="9" * 64, evidence={})
    with pytest.raises(ValueError):
        table1.investigate(
            inputs, paths, root / "out", operator="operator", trusted="a" * 64, deadline=deadline, verification=verification, review=review
        )
    assert not (root / "out").exists()


@pytest.mark.parametrize("field", ["verifier_head", "review"])
def test_reviewed_replay_returned_binding_must_match(investigate_case, monkeypatch, field):
    inputs, paths, root, ledger, verification, _, population_recount, deadline = investigate_case
    review = table1.Review(reviewer="reviewer", review=b"review", digest="9" * 64, evidence={})
    result = {"verifier_head": "d" * 64, "review": review.digest}
    result[field] = "0" * 64
    monkeypatch.setattr(population_recount, "replay_review_bound", lambda *args, **kwargs: result)
    with pytest.raises(ValueError):
        table1.investigate(
            inputs,
            paths,
            root / "out",
            operator="operator",
            trusted="a" * 64,
            deadline=deadline,
            verification=verification,
            replay=(ledger, "d" * 64),
            review=review,
        )


def test_compressed_replay_supplies_physical_pin_and_common_deadline(investigate_case, monkeypatch):
    import sys
    from dataclasses import replace

    inputs, *rest = investigate_case
    seen = []

    def compressed(*args, **kwargs):
        seen.append((args, kwargs))
        return {"stage": "target"}

    module = sys.modules["bettong_target_audit"]
    monkeypatch.setattr(module, "audit_gzip", compressed, raising=False)
    pin = table1.CensusGzip(123, "b" * 64)
    result = call_replay((replace(inputs, census_gzip=pin), *rest))
    assert result["replayed_verification_head"] == "d" * 64
    assert len(seen) == 1
    assert seen[0][0][:2] == (inputs.census, inputs.parquet)
    assert seen[0][1] == {"size": 123, "sha256": pin.sha256, "deadline": rest[-1]}


@pytest.mark.parametrize("size,hash_text", [(True, "b" * 64), (0, "b" * 64), (5, "A" * 64), (5, "b" * 63)])
def test_bad_compressed_binding_stops_before_readers(investigate_case, size, hash_text):
    from dataclasses import replace

    inputs, *rest = investigate_case
    with pytest.raises(ValueError):
        call_replay((replace(inputs, census_gzip=table1.CensusGzip(size, hash_text)), *rest))
    assert not (investigate_case[2] / "out").exists()


def test_reader_join_preserves_branch_identity():
    import threading
    import time

    barrier = threading.Barrier(2, timeout=2)

    def arrive(cancel):
        barrier.wait()
        assert not cancel.is_set()

    def station(cancel):
        arrive(cancel)
        return "station"

    def weather(cancel):
        arrive(cancel)
        return "weather"

    assert table1._branches(station, weather, time.monotonic() + 5) == ("station", "weather")


@pytest.mark.parametrize("role", ["station", "weather"])
def test_failed_branch_signals_and_drains_sibling(role):
    import threading
    import time
    from concurrent.futures import CancelledError

    joined = threading.Event()

    def blocked(cancel):
        assert cancel.wait(2)
        joined.set()
        raise CancelledError

    def broken(cancel):
        raise ValueError("broken branch")

    branches = (broken, blocked) if role == "station" else (blocked, broken)
    with pytest.raises(ValueError, match="broken branch"):
        table1._branches(*branches, time.monotonic() + 5)
    assert joined.is_set()


def test_three_branches_share_cancel_and_join_on_caller_thread():
    import threading
    import time

    barrier = threading.Barrier(3, timeout=2)
    caller = threading.get_ident()
    seen = []

    def branch(name):
        def run(cancel):
            seen.append((name, cancel, threading.get_ident()))
            barrier.wait()
            return name

        return run

    assert table1._branches(branch("station"), branch("weather"), time.monotonic() + 5, audits=branch("audit")) == (
        "station",
        "weather",
        "audit",
    )
    assert len({id(item[1]) for item in seen}) == 1
    assert {name for name, _, tid in seen if tid == caller} == {"weather"}
    assert {name for name, _, tid in seen if tid != caller} == {"station", "audit"}


@pytest.mark.parametrize("broken_name", ["station", "weather", "audit"])
def test_three_branch_failure_preserves_root_and_drains_siblings(broken_name):
    import threading
    import time
    from concurrent.futures import CancelledError

    barrier = threading.Barrier(3, timeout=2)
    finished = set()
    lock = threading.Lock()

    def branch(name):
        def run(cancel):
            try:
                barrier.wait()
                if name == broken_name:
                    raise ValueError("root failure")
                assert cancel.wait(2)
                raise CancelledError()
            finally:
                with lock:
                    finished.add(name)

        return run

    with pytest.raises(ValueError, match="root failure"):
        table1._branches(branch("station"), branch("weather"), time.monotonic() + 5, audits=branch("audit"))
    assert finished == {"station", "weather", "audit"}


@pytest.mark.parametrize("fault", ["without-overlap", "without-dual", "compressed"])
def test_audit_overlap_requires_supported_configuration(investigate_case, fault):
    from dataclasses import replace

    inputs, paths, root, _, _, _, _, deadline = investigate_case
    dual = table1.DualReaders(reader=root / "reader", assets={}, table=root / "table")
    if fault == "compressed":
        inputs = replace(inputs, census_gzip=table1.CensusGzip(5, "b" * 64))
    with pytest.raises(ValueError):
        table1.investigate(
            inputs,
            paths,
            root / "out",
            operator="operator",
            trusted="a" * 64,
            deadline=deadline,
            dual=None if fault == "without-dual" else dual,
            overlap=fault != "without-overlap",
            overlap_audits=True,
        )
    assert not (root / "out").exists()


def test_overlapped_audit_failure_cannot_write_report_or_ledger(investigate_case, monkeypatch):
    inputs, paths, root, _, _, _, _, deadline = investigate_case
    dual = table1.DualReaders(reader=root / "reader", assets={}, table=root / "table")
    monkeypatch.setattr(table1.census_reader, "second_census", lambda *a, **k: {"second": True})

    def fail(*args, **kwargs):
        raise ValueError("audit failed")

    monkeypatch.setattr(table1.candidate_audit, "audit", fail)
    with pytest.raises(ValueError, match="audit failed"):
        table1.investigate(
            inputs,
            paths,
            root / "out",
            operator="operator",
            trusted="a" * 64,
            deadline=deadline,
            dual=dual,
            overlap=True,
            overlap_audits=True,
        )
    assert not (root / "out/raw.json").exists()
    assert not (root / "out/run/lifecycle.jsonl").exists()


def test_audit_overlap_preserves_raw_evidence(investigate_case, monkeypatch):
    inputs, paths, root, ledger, verification, _, _, deadline = investigate_case
    dual = table1.DualReaders(reader=root / "reader", assets={}, table=root / "table")
    monkeypatch.setattr(table1.census_reader, "second_census", lambda *a, **k: {"second": True})
    monkeypatch.setattr(table1, "compare_dual", lambda *args: b"identical synthetic report")
    for enabled in (False, True):
        result = table1.investigate(
            inputs,
            paths,
            root / ("overlap" if enabled else "serial-audits"),
            operator="operator",
            trusted="a" * 64,
            deadline=deadline,
            verification=verification,
            replay=(ledger, "d" * 64),
            dual=dual,
            overlap=True,
            overlap_audits=enabled,
        )
        assert result["replayed_verification_head"] == "d" * 64
    assert (root / "overlap/raw.json").read_bytes() == (root / "serial-audits/raw.json").read_bytes()


@pytest.mark.parametrize("fault", [None, "paper", "mutated", "journal", "reused", "link"])
def test_parallel_readers_join_before_evidence(investigate_case, monkeypatch, fault):
    import threading

    import bettong_target_audit as target

    inputs, paths, root, ledger, verification, calls, _, deadline = investigate_case
    dual = table1.DualReaders(reader=root / "reader", assets={}, table=root / "table")
    receipt = root / "cases.json"
    workspace = root / "temporary"
    journal = b"day\n" * 266
    monkeypatch.setattr(table1, "DAILY_PIN", hashlib.sha256(journal).hexdigest())
    if fault == "reused":
        workspace.mkdir()
    elif fault == "link":
        workspace.symlink_to(root)
    ready = threading.Barrier(4, timeout=5)
    seen = {}

    def read(name):
        def branch(*args, cancel, **kw):
            if name == "weather":
                assert args[6] == workspace / "scratch"
                assert kw["day_log"] == workspace / "weather-days.jsonl"
                kw["day_log"].write_bytes(journal if fault != "journal" else journal.replace(b"day", b"bad"))
            seen[name] = (cancel, args[1])
            ready.wait()
            return {"stage": name}

        return branch

    def prepare(cancel):
        assert threading.current_thread() is threading.main_thread()
        ready.wait()
        assert seen["second"] == (cancel, dual.reader)
        assert seen["primary"] == (cancel, inputs.station_reader)
        assert seen["weather"][0] is cancel
        if fault == "paper":
            raise ValueError("paper mismatch")
        receipt.write_bytes(b"fresh")

    def audit(*args, materialize):
        assert materialize and receipt.read_bytes() == b"fresh"
        if fault == "mutated":
            receipt.write_bytes(b"changed")
        return {"stage": "target"}

    monkeypatch.setattr(target, "audit", audit)
    monkeypatch.setattr(table1.census_reader, "replay", read("primary"))
    monkeypatch.setattr(table1.census_reader, "second_census", read("second"))
    monkeypatch.setattr(table1.weather_reader, "replay", read("weather"))
    monkeypatch.setattr(table1, "compare_dual", lambda *args: b"identical synthetic report")

    def run():
        return table1.investigate(
            inputs,
            paths,
            root / "out",
            operator="operator",
            trusted="a" * 64,
            deadline=deadline,
            verification=verification,
            replay=(ledger, "d" * 64),
            dual=dual,
            overlap=True,
            overlap_audits=True,
            paper_receipt=receipt,
            prepare_paper=prepare,
            record_days=True,
            workspace=workspace,
        )

    if fault in ("link", "reused"):
        with pytest.raises(FileExistsError):
            run()
        assert not calls and not (root / "out").exists()
    elif fault:
        with pytest.raises(ValueError, match="paper mismatch" if fault == "paper" else "evidence disagree"):
            run()
        assert not calls and not (root / "out/raw.json").exists()
    else:
        assert run()["replayed_verification_head"] == "d" * 64
        assert len(calls) == 1
        assert (root / "out/raw.json").read_bytes() == b"identical synthetic report"
        assert (root / "out/weather-days.jsonl").read_bytes() == journal
