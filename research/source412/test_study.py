"""Synthetic tests for the private study diagnostic entry point."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("study_test", Path(__file__).with_name("study.py"))
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)


@pytest.fixture
def harness(monkeypatch, tmp_path):
    import research.source412 as source

    witness = SimpleNamespace(
        investigate=lambda path: {
            "triple_matches": ["57125"],
            "published_minus_report": {"57125": (0, 0, 0, 3), "57127": (26, 15, -121, 0)},
        }
    )
    order = SimpleNamespace(run=lambda data, cohort: print("[]"))
    monkeypatch.setattr(source, "bettong_witness", witness, raising=False)
    monkeypatch.setattr(source, "bettong_order", order, raising=False)
    monkeypatch.setitem(sys.modules, "bettong", SimpleNamespace(__file__=str(tmp_path / "bettong" / "__init__.py"), __version__="4.1.0"))
    monkeypatch.setattr(study.sysconfig, "get_path", lambda _: str(tmp_path))
    fake_sys = SimpleNamespace(
        getswitchinterval=sys.getswitchinterval,
        setswitchinterval=sys.setswitchinterval,
        version_info=(3, 12),
        flags=SimpleNamespace(isolated=1, dont_write_bytecode=1),
        argv=[],
        path=[],
    )
    monkeypatch.setattr(study, "sys", fake_sys)

    def invoke(*args):
        monkeypatch.setattr(sys, "argv", ["study", *map(str, args)])
        return study.main()

    return invoke, witness, order


def test_cli_rejects_missing_and_incompatible_arguments(monkeypatch):
    for args in (
        [],
        ["witness", "--data", "x"],
        ["order", "--data", "x", "--output", "y"],
        ["witness", "--data", "x", "--output", "y", "--cohort", "z"],
        ["witness", "--data", "x", "--output", "y", "--edition", "20260502"],
        ["history", "--data", "x", "--output", "y", "--edition", "20260502"],
        ["history", "--data", "x", "--output", "y", "--evidence", "z"],
    ):
        monkeypatch.setattr(sys, "argv", ["study", *args])
        with pytest.raises(SystemExit) as exc:
            study.main()
        assert exc.value.code == 2


@pytest.mark.parametrize("edition", ["20260502", "20260422"])
def test_historical_study_calls_may_only_after_census_with_same_deadline(edition, harness, tmp_path, monkeypatch, capsys):
    import research.source412 as source

    calls = []

    def census(data, evidence, output, day, *, deadline):
        calls.append((data, evidence, output, day, deadline))
        return {"edition": day}

    def run(data, output, *, deadline):
        assert calls == [(data, tmp_path, output, "20260502", deadline)]
        return {"targets": 94_328}

    monkeypatch.setattr(source, "study_history", SimpleNamespace(census=census), raising=False)
    monkeypatch.setattr(source, "study_may02", SimpleNamespace(run=run), raising=False)
    harness[0]("history", "--data", tmp_path, "--output", tmp_path / "new", "--evidence", tmp_path, "--edition", edition)
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["edition"] == edition
    assert ("fm12" in result) == (edition == "20260502")
    assert len(calls) == 1


def test_witness_success_and_existing_output_refused(harness, tmp_path, capsys):
    invoke, _, _ = harness
    output = tmp_path / "result.json"
    invoke("witness", "--data", tmp_path, "--output", output)
    assert json.loads(output.read_text())["triple_matches"] == ["57125"]
    assert json.loads(capsys.readouterr().out) == {"diagnostic": "witness", "success": True}
    original = output.read_bytes()
    with pytest.raises(FileExistsError):
        invoke("witness", "--data", tmp_path, "--output", output)
    assert output.read_bytes() == original


@pytest.mark.parametrize(
    "result",
    [
        {"triple_matches": ["57125", "57127"], "published_minus_report": {"57125": (0, 0, 0, 3), "57127": (26, 15, -121, 0)}},
        {"triple_matches": ["57125"], "published_minus_report": {"57125": (0, 0, 0, 4), "57127": (26, 15, -121, 0)}},
        {"triple_matches": ["57125"], "published_minus_report": {"57125": (0, 0, 0, 3)}},
    ],
)
def test_witness_bad_matches_or_deltas_refused(harness, tmp_path, result, capsys):
    invoke, witness, _ = harness
    witness.investigate = lambda path: result
    with pytest.raises(ValueError, match="unexpected witness"):
        invoke("witness", "--data", tmp_path, "--output", tmp_path / "out")
    assert '"success":true' not in capsys.readouterr().out


def test_order_wrong_hash_and_wrong_count_refused(harness, tmp_path, monkeypatch, capsys):
    invoke, _, _ = harness
    ref = tmp_path / "reference"
    ref.write_bytes(b"[]\n")
    args = ("order", "--data", tmp_path, "--cohort", tmp_path / "cohort", "--reference", ref)
    monkeypatch.setattr(study, "REFERENCE", "0" * 64)
    with pytest.raises(ValueError, match="pinned reference or line count"):
        invoke(*args, "--output", tmp_path / "bad-hash")
    monkeypatch.setattr(study, "REFERENCE", hashlib.sha256(ref.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="pinned reference or line count"):
        invoke(*args, "--output", tmp_path / "bad-count")
    assert '"success":true' not in capsys.readouterr().out


def test_order_mismatch_refused_even_when_reference_hash_matches(harness, tmp_path, monkeypatch):
    invoke, _, _ = harness
    ref = tmp_path / "reference"
    ref.write_bytes(b"[1]\n")
    monkeypatch.setattr(study, "REFERENCE", hashlib.sha256(ref.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="pinned reference or line count"):
        invoke("order", "--data", tmp_path, "--cohort", tmp_path / "cohort", "--reference", ref, "--output", tmp_path / "output")


def test_order_hash_and_content_independently_at_required_count(harness, tmp_path, monkeypatch):
    invoke, _, order = harness
    data = "\n" * 708786
    ref = tmp_path / "reference"
    ref.write_text(data)
    order.run = lambda folder, cohort: sys.stdout.write(data)
    args = ("order", "--data", tmp_path, "--cohort", tmp_path / "cohort", "--reference", ref)
    monkeypatch.setattr(study, "REFERENCE", "0" * 64)
    with pytest.raises(ValueError, match="pinned reference or line count"):
        invoke(*args, "--output", tmp_path / "wrong-hash")
    monkeypatch.setattr(study, "REFERENCE", hashlib.sha256(data.encode()).hexdigest())
    invoke(*args, "--output", tmp_path / "good")
    order.run = lambda folder, cohort: sys.stdout.write("x" + data)
    with pytest.raises(ValueError, match="pinned reference or line count"):
        invoke(*args, "--output", tmp_path / "wrong-content")


@pytest.mark.parametrize("version,location", [("3.0.0", "bettong"), ("4.1.0", "other"), ("4.1.0", "bettong/nested")])
def test_invalid_installation_refused_before_work(harness, tmp_path, monkeypatch, version, location):
    invoke, witness, _ = harness
    calls = []
    witness.investigate = lambda path: calls.append(path)
    monkeypatch.setitem(sys.modules, "bettong", SimpleNamespace(__file__=str(tmp_path / location / "__init__.py"), __version__=version))
    output = tmp_path / "result"
    with pytest.raises(ValueError, match=r"Bettong v4\.1\.0"):
        invoke("witness", "--data", tmp_path, "--output", output)
    assert calls == []
    assert not output.exists()


@pytest.mark.parametrize("mode, title", [("december18", "December 18 Table 1"), ("december21", "December 21 projected Table 1")])
def test_december_plan_authentication_and_dispatch(harness, tmp_path, monkeypatch, capsys, mode, title):
    import research.source412 as source

    invoke, _, _ = harness
    calls = []

    def run(data, evidence, output, plan, *, deadline):
        calls.append((data, evidence, output, plan, deadline))
        return {"status": "synthetic"}

    monkeypatch.setattr(source, f"study_{mode}", SimpleNamespace(run=run), raising=False)
    monkeypatch.setattr(study.time, "monotonic", lambda: 10.0)
    plan = tmp_path / "plan"
    raw = b'{"synthetic":true}'
    plan.write_bytes(raw)
    output, evidence = tmp_path / "output", tmp_path / "evidence"
    args = (mode, "--data", tmp_path, "--output", output, "--evidence", evidence, "--plan", plan)
    with pytest.raises(ValueError, match="unexpected study plan"):
        invoke(*args, "--plan-sha256", "0" * 64)
    assert calls == []
    assert not output.exists()
    invoke(*args, "--plan-sha256", hashlib.sha256(raw).hexdigest())
    assert calls == [(tmp_path, evidence, output, {"synthetic": True}, 3610.0)]
    assert json.loads(capsys.readouterr().out) == {"diagnostic": title, "result": {"status": "synthetic"}}


def test_plan_rejects_fifo_and_symlink_before_dispatch(harness, tmp_path, monkeypatch):
    import os

    import research.source412 as source

    invoke, _, _ = harness
    calls = []
    monkeypatch.setattr(source, "study_december18", SimpleNamespace(run=lambda *a, **k: calls.append(a)), raising=False)
    target = tmp_path / "real-plan"
    target.write_bytes(b"{}")
    link = tmp_path / "link"
    link.symlink_to(target)
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    original_open = Path.open

    def no_blocking_fifo(path, *args, **kwargs):
        if path == fifo:
            raise AssertionError("FIFO must not be opened as a regular file")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", no_blocking_fifo)
    for plan in (fifo, link):
        output = tmp_path / (plan.name + "-output")
        with pytest.raises((ValueError, OSError)):
            invoke(
                "december18",
                "--data",
                tmp_path,
                "--output",
                output,
                "--evidence",
                tmp_path,
                "--plan",
                plan,
                "--plan-sha256",
                hashlib.sha256(b"{}").hexdigest(),
            )
        assert calls == []
        assert not output.exists()


@pytest.mark.parametrize("kind", ["wrong", "symlink"])
def test_bad_order_reference_refused_before_execution(harness, tmp_path, monkeypatch, kind):
    invoke, _, order = harness
    calls = []
    order.run = lambda *args: calls.append(args)
    real = tmp_path / "reference"
    real.write_bytes(b"not the pinned reference\n")
    reference = real
    if kind == "symlink":
        monkeypatch.setattr(study, "REFERENCE", hashlib.sha256(real.read_bytes()).hexdigest())
        reference = tmp_path / "link"
        reference.symlink_to(real)
    output = tmp_path / "output"
    with pytest.raises((ValueError, OSError)):
        invoke("order", "--data", tmp_path, "--cohort", tmp_path / "cohort", "--reference", reference, "--output", output)
    assert calls == []
    assert not output.exists()


@pytest.fixture
def december_wrapper(monkeypatch, tmp_path):
    import bettong.ledger as ledger_module
    import research.source412.study_december18 as wrapper

    evidence = tmp_path / "evidence"
    plan = {
        "reader": str(evidence / "second03/reader"),
        "assets": {
            "reader": {"bytes": 1, "sha256": "02a0ffdfa60a4111d4193adab78a009395227daef0c192df68b2fcf1627b6bde"},
            "source": {"bytes": 1, "sha256": "a" * 64},
            "feeder": {"bytes": 1, "sha256": "b" * 64},
        },
        "operator": {"role": "operator", "agent_id": "agent", "session_id": "session"},
        "trusted": "f" * 64,
        "raw_sha256": "d" * 64,
        "weather_sha256": "e" * 64,
    }
    inventory = []
    monkeypatch.setattr(wrapper, "_check_manifest", lambda *a: None)
    monkeypatch.setattr(wrapper, "_inventory", lambda *a, **k: inventory.append(k["authenticate"]) or {"source": "identity"})
    monkeypatch.setattr(wrapper.time, "monotonic", lambda: 10.0)
    monkeypatch.setattr(wrapper, "_RESULT_SHA256", hashlib.sha256(b"result\n").hexdigest())

    class Ledger:
        def __init__(self, path):
            self.path = path

        def events(self):
            return [{"hash": "lifecycle", "outputs": {"head": "candidate"}}]

        def head(self):
            return {"hash": "candidate"}

    monkeypatch.setattr(ledger_module, "Ledger", Ledger)
    monkeypatch.setitem(sys.modules, "bettong_census_replay", SimpleNamespace(ARCHIVE_NAME="synthetic"))

    def investigate(inputs, receipts, output, **kwargs):
        output.mkdir()
        (output / "raw.json").write_text(json.dumps({"dual_weather_sha256": "e" * 64}))
        dest = output / "run/projection"
        dest.mkdir(parents=True)
        (dest / "results.jsonl").write_bytes(b"result\n")
        return {"raw_sha256": "d" * 64, "lifecycle_head": "lifecycle"}

    monkeypatch.setitem(
        sys.modules, "bettong_table1", SimpleNamespace(DualReaders=lambda *a: a, Inputs=lambda *a: a, investigate=investigate)
    )
    return wrapper, evidence, plan, inventory


@pytest.mark.parametrize("fault", ["missing-asset", "bad-hash", "bad-operator"])
def test_malformed_plan_fails_before_inventory(december_wrapper, tmp_path, fault):
    wrapper, evidence, plan, inventory = december_wrapper
    if fault == "missing-asset":
        del plan["assets"]["source"]
    elif fault == "bad-hash":
        plan["raw_sha256"] = "bad"
    else:
        plan["operator"]["role"] = "verifier"
    with pytest.raises((ValueError, TypeError)):
        wrapper.run(tmp_path, evidence, tmp_path / "output", plan, deadline=100)
    assert inventory == []


def test_december_wrapper_checks_candidate_metadata(december_wrapper, tmp_path):
    wrapper, evidence, plan, inventory = december_wrapper
    result = wrapper.run(tmp_path, evidence, tmp_path / "output", plan, deadline=100)
    assert inventory == [True, False]
    assert result["candidate"] == "candidate"
    assert result["lifecycle_head"] == "lifecycle"
    assert result["dual_weather_sha256"] == plan["weather_sha256"]
    assert result["sources"] == 1


@pytest.mark.parametrize("fail", [False, True])
def test_integrated_role_checks_paper_before_table1_and_shares_deadline(december_wrapper, tmp_path, monkeypatch, fail):
    wrapper, evidence, plan, inventory = december_wrapper
    target = tmp_path / "attempt"
    events = []
    adapter = sys.modules["bettong_table1"]
    original = adapter.investigate

    def paper(data, root, output, deadline):
        assert (data, root, output, deadline) == (tmp_path, evidence, target, 100)
        events.append("paper")
        output.mkdir()
        if fail:
            raise ValueError("paper mismatch")
        return {"rows": 708786}

    def table(inputs, receipts, output, **kwargs):
        assert output == target / "table1"
        assert kwargs["deadline"] == 100 and kwargs["overlap_audits"] is True
        assert kwargs["paper_receipt"] == target / "cases.json"
        events.append("table1")
        return original(inputs, receipts, output, **kwargs)

    monkeypatch.setattr(wrapper, "_paper_cases", paper)
    monkeypatch.setattr(adapter, "investigate", table)
    if fail:
        with pytest.raises(ValueError, match="paper mismatch"):
            wrapper.run(tmp_path, evidence, target, plan, deadline=100, include_paper=True)
        assert events == ["paper"] and inventory == [True]
        assert not (target / "table1").exists()
    else:
        result = wrapper.run(tmp_path, evidence, target, plan, deadline=100, include_paper=True)
        assert events == ["paper", "table1"] and inventory == [True, False]
        assert result["cases"] == {"rows": 708786}


@pytest.fixture
def role_handoff(monkeypatch, tmp_path):
    import bettong.ledger as ledger_module
    import research.source412.study_december18 as wrapper

    run = tmp_path / "run"
    (run / "projection").mkdir(parents=True)
    lifecycle = run / "lifecycle.jsonl"
    candidate_ledger = run / "projection/history.jsonl"
    replay_ledger = tmp_path / "verification.jsonl"
    for path in (lifecycle, candidate_ledger, replay_ledger):
        path.write_bytes(b"{}\n")
    candidate, lifecycle_head, verification_head = "a" * 64, "b" * 64, "c" * 64
    heads = {
        candidate_ledger: {"seq": 3, "hash": candidate},
        lifecycle: {"seq": 3, "hash": lifecycle_head},
        replay_ledger: {"seq": 1, "hash": verification_head},
    }

    class Ledger:
        def __init__(self, path):
            self.path = Path(path)

        def head(self):
            return heads[self.path]

        def events(self):
            if self.path == lifecycle:
                return [heads["operator"]]
            return [heads["event"]]

    monkeypatch.setattr(ledger_module, "Ledger", Ledger)
    operator = ledger_module.Actor("operator", "operator-agent", "operator-session")
    verifier = ledger_module.Actor("verifier", "verifier-agent", "verifier-session")
    heads["operator"] = {
        "hash": lifecycle_head,
        "actor": operator.to_dict(),
        "inputs": {"manifest": "f" * 64},
        "outputs": {"head": candidate},
        "status": "ok",
        "action": "candidate",
    }
    heads["event"] = {
        "hash": verification_head,
        "actor": verifier.to_dict(),
        "inputs": {"candidate_head": candidate, "lifecycle_head": lifecycle_head, "manifest": "f" * 64},
        "status": "ok",
        "action": "bound_recount",
    }
    handoff = {"run": str(run), "candidate": candidate, "lifecycle_head": lifecycle_head, "verifier": verifier.to_dict()}
    return wrapper, operator, verifier, handoff, replay_ledger, verification_head, heads


@pytest.mark.parametrize("key", ["actor", "inputs", "outputs"])
def test_unrelated_operator_event_rejected(role_handoff, key):
    wrapper, operator, _, handoff, _, _, heads = role_handoff
    heads["operator"][key] = {"manifest": "0" * 64}
    with pytest.raises(ValueError, match="operator event"):
        wrapper._roles({"trusted": "f" * 64, "handoff": handoff}, operator)


def test_manifest_binds_operator_session(monkeypatch):
    import research.source412.study_december18 as wrapper
    from bettong.canonical import digest_of

    monkeypatch.setitem(sys.modules, "bettong_table1", SimpleNamespace(_read=lambda receipts: receipts))
    operator = {"role": "operator", "agent_id": "operator", "session_id": "first"}
    hashes = {"raw": "a" * 64, "census": hashlib.sha256(b"census").hexdigest()}
    plan = {
        "operator": operator,
        "raw_sha256": hashes["raw"],
        "trusted": digest_of(
            dict(
                schema="bettong.population-evidence/1",
                investigation="source412-table1",
                operator=operator,
                contract=wrapper._CONTRACT,
                evidence=hashes,
            )
        ),
    }
    wrapper._check_manifest(plan, {"census": b"census"})
    with pytest.raises(ValueError, match="manifest"):
        wrapper._check_manifest(plan, {"census": b"census"}, True)
    integrated = {
        **plan,
        "trusted": digest_of(
            dict(
                schema="bettong.population-evidence/1",
                investigation="source412-table1",
                operator=operator,
                contract=wrapper._CONTRACT,
                evidence={**hashes, "paper": wrapper._PAPER},
            )
        ),
    }
    wrapper._check_manifest(integrated, {"census": b"census"}, True)
    with pytest.raises(ValueError, match="manifest"):
        wrapper._check_manifest(integrated, {"census": b"census"})
    operator["session_id"] = "second"
    with pytest.raises(ValueError, match="manifest"):
        wrapper._check_manifest(plan, {"census": b"census"})


def test_roles_optional_handoff_and_replay(role_handoff):
    wrapper, operator, verifier, handoff, ledger, pin, _ = role_handoff
    assert wrapper._roles({"trusted": "f" * 64}, operator) == (None, None)
    expected = (verifier, Path(handoff["run"]), handoff["candidate"], handoff["lifecycle_head"])
    assert wrapper._roles({"trusted": "f" * 64, "handoff": handoff}, operator) == (expected, None)
    assert wrapper._roles({"trusted": "f" * 64, "handoff": {**handoff, "ledger": str(ledger), "verification_head": pin}}, operator) == (
        expected,
        (ledger, pin),
    )


@pytest.mark.parametrize(
    "fault",
    [
        "missing-candidate",
        "missing-lifecycle",
        "missing-verifier",
        "extra",
        "relative-run",
        "absent-run",
        "noncanonical-run",
        "bad-hash",
        "uppercase-hash",
        "candidate-stale",
        "lifecycle-stale",
        "candidate-seq",
        "lifecycle-seq",
        "same-agent",
        "same-session",
        "wrong-role",
        "ledger-only",
        "head-only",
        "replay-stale",
        "replay-seq",
    ],
)
def test_roles_reject_invalid_or_stale_handoffs(role_handoff, tmp_path, fault):
    wrapper, operator, _, handoff, ledger, pin, heads = role_handoff
    if fault.startswith("missing-"):
        handoff.pop({"missing-candidate": "candidate", "missing-lifecycle": "lifecycle_head", "missing-verifier": "verifier"}[fault])
    elif fault == "extra":
        handoff["extra"] = True
    elif fault == "relative-run":
        handoff["run"] = "relative"
    elif fault == "absent-run":
        handoff["run"] = str(tmp_path / "absent")
    elif fault == "noncanonical-run":
        alias = tmp_path / "alias"
        alias.symlink_to(handoff["run"], target_is_directory=True)
        handoff["run"] = str(alias)
    elif fault in ("bad-hash", "uppercase-hash"):
        handoff["candidate"] = "bad" if fault == "bad-hash" else "A" * 64
    elif fault in ("candidate-stale", "candidate-seq", "lifecycle-stale", "lifecycle-seq"):
        path = Path(handoff["run"]) / ("projection/history.jsonl" if fault.startswith("candidate") else "lifecycle.jsonl")
        heads[path] = {"seq": 2 if fault.endswith("seq") else 3, "hash": "d" * 64 if fault.endswith("stale") else heads[path]["hash"]}
    elif fault in ("same-agent", "same-session", "wrong-role"):
        handoff["verifier"] = {
            **handoff["verifier"],
            **{
                "same-agent": {"agent_id": operator.agent_id},
                "same-session": {"session_id": operator.session_id},
                "wrong-role": {"role": "operator"},
            }[fault],
        }
    else:
        if fault != "head-only":
            handoff["ledger"] = str(ledger)
        if fault != "ledger-only":
            handoff["verification_head"] = pin
        if fault in ("replay-stale", "replay-seq"):
            heads[ledger] = {"seq": 2 if fault == "replay-seq" else 1, "hash": "d" * 64 if fault == "replay-stale" else pin}
    with pytest.raises((ValueError, TypeError, OSError)):
        wrapper._roles({"trusted": "f" * 64, "handoff": handoff}, operator)


@pytest.mark.parametrize("workers", [True, False, None, 0, 1, 3, 7, 4.0, "4"])
def test_validate_rejects_invalid_worker_counts(december_wrapper, workers):
    wrapper, _, plan, _ = december_wrapper
    plan.update(handoff={}, workers=workers)
    with pytest.raises(ValueError):
        wrapper._validate(plan)


@pytest.mark.parametrize("workers", [4, 5, 6])
def test_validate_accepts_supported_worker_counts(december_wrapper, workers):
    wrapper, _, plan, _ = december_wrapper
    plan.update(handoff={}, workers=workers)
    assert wrapper._validate(plan).role == "operator"


@pytest.mark.parametrize("field", ["hash", "actor", "candidate_head", "lifecycle_head", "manifest", "status", "action"])
def test_roles_reject_mismatched_verification_event(role_handoff, field):
    wrapper, operator, _, handoff, ledger, pin, heads = role_handoff
    event = heads["event"]
    if field in event["inputs"]:
        event["inputs"][field] = "d" * 64
    elif field == "actor":
        event["actor"] = {**event["actor"], "agent_id": "other"}
    else:
        event[field] = "d" * 64 if field == "hash" else "unexpected"
    handoff.update(ledger=str(ledger), verification_head=pin)
    with pytest.raises(ValueError):
        wrapper._roles({"trusted": "f" * 64, "handoff": handoff}, operator)


@pytest.mark.parametrize("name", ["projection/history.jsonl", "lifecycle.jsonl", "verification"])
def test_roles_reject_oversized_ledger(role_handoff, name):
    wrapper, operator, _, handoff, ledger, pin, _ = role_handoff
    path = ledger if name == "verification" else Path(handoff["run"]) / name
    path.write_bytes(b"x" * 65537)
    handoff.update(ledger=str(ledger), verification_head=pin)
    with pytest.raises(ValueError):
        wrapper._roles({"trusted": "f" * 64, "handoff": handoff}, operator)


@pytest.mark.parametrize("phase", ["witness", "order"])
def test_parallel_paper_stops_after_reader_failure(tmp_path, monkeypatch, phase):
    from concurrent.futures import CancelledError
    from threading import Event

    from research.source412 import study as cases
    from research.source412 import study_december18 as wrapper
    from research.source412 import study_paper as paper

    cancel = Event()
    output = tmp_path / "result"
    output.mkdir(mode=0o700)
    calls = []

    def case(name, *args, **kwargs):
        calls.append(name)
        if name == phase:
            cancel.set()

    monkeypatch.setattr(paper, "ROOT", tmp_path)
    monkeypatch.setattr(paper, "PRIVATE", tmp_path)
    monkeypatch.setattr(paper, "_digest", lambda _: "1e0e923dba5f5dc6c9c62ac94098b4102c8bc4401b33bad881e83b566136fefc")
    monkeypatch.setattr(paper, "run", lambda *a, **k: pytest.fail("launched controls after failure"))
    monkeypatch.setattr(cases, "_case", case)
    with pytest.raises(CancelledError):
        wrapper._paper_cases(tmp_path / "titanskies-data", tmp_path, output, wrapper.time.monotonic() + 60, cancel=cancel)
    assert calls == (["witness"] if phase == "witness" else ["witness", "order"])
    assert not (output / "cases.json").exists()


def test_shared_deadline(harness, tmp_path, monkeypatch):
    from research.source412 import study_december18 as edition

    invoke, *_ = harness
    plan = tmp_path / "plan"
    plan.write_bytes(b"{}")
    args = (
        "investigation",
        "--data",
        tmp_path,
        "--output",
        tmp_path / "new",
        "--evidence",
        tmp_path,
        "--plan",
        plan,
        "--plan-sha256",
        hashlib.sha256(b"{}").hexdigest(),
        "--deadline-monotonic",
    )
    captured = []
    monkeypatch.setattr(edition, "run", lambda *a, **kw: captured.append(kw))
    now = study.time.monotonic()
    for bad in ("nan", "inf", now - 1, now + 4000):
        with pytest.raises(SystemExit):
            invoke(*args, bad)
    invoke(*args, now + 120)
    assert captured == [{"deadline": now + 120, "include_paper": True}]
    assert not (tmp_path / "new").exists()

    before = sys.getswitchinterval()

    def fail(*a, **kw):
        assert sys.getswitchinterval() <= 0.001
        raise ValueError("aborted investigation")

    monkeypatch.setattr(edition, "run", fail)
    with pytest.raises(ValueError, match="aborted investigation"):
        invoke(*args, now + 120)
    assert sys.getswitchinterval() == before


@pytest.mark.parametrize("kind", ["alias", "evidence", "raw", "data"])
def test_scratch_cannot_enter_protected_trees(december_wrapper, tmp_path, kind):
    wrapper, evidence, plan, inventory = december_wrapper
    data = tmp_path / "input"
    data.mkdir(mode=0o700)
    evidence = tmp_path / "output/evidence"
    plan["reader"] = str(evidence / "second03/reader")
    evidence.mkdir(mode=0o700, parents=True)
    if kind == "alias":
        scratch = evidence.with_name("EVIDENCE")
        if not scratch.exists():
            scratch.symlink_to(evidence)
        assert scratch.samefile(evidence)
    else:
        scratch = {"evidence": evidence / "archive04", "raw": evidence.parent / "source412-impact/raw", "data": data / "retained"}[kind]
        scratch.mkdir(mode=0o700, parents=True)
    plan.update(parallel_readers=True, scratch_root=str(scratch))
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="scratch must be separate|canonical private"):
        wrapper.run(data, evidence, output, plan, deadline=100, include_paper=True)
    assert not inventory and not output.exists() and not list(scratch.iterdir())
