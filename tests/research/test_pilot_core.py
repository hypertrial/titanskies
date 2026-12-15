import json

import pytest
from research.pilot import engine, runner, sampling, study, transfer
from research.protocol import sha


def test_source_allowlist_rejects_spoofing_and_paths():
    for url in (
        "http://noaa-goes19.s3.amazonaws.com/x",
        "https://noaa-goes19.s3.amazonaws.com.evil.example/x",
        "https://noaa-goes19.s3.amazonaws.com/../secret",
        "https://noaa-goes19.s3.amazonaws.com/x#fragment",
        "https://user@noaa-goes19.s3.amazonaws.com/x",
    ):
        with pytest.raises(transfer.Blocked):
            transfer.authorize(url)
    assert transfer.authorize("https://noaa-goes19.s3.amazonaws.com/x") is None
    with pytest.raises(ValueError):
        transfer.source_path(__import__("pathlib").Path("/tmp"), "../outside")


def test_transfer_cap_counts_reservations_across_restart(tmp_path):
    transfer.initialize(tmp_path)
    transfer.reserve(tmp_path, 7, 10)
    with pytest.raises(transfer.Blocked):
        transfer.reserve(tmp_path, 4, 10)
    transfer.initialize(tmp_path)
    with transfer.connect(tmp_path) as db:
        assert transfer.usage(db) == 7
    transfer.reserve(tmp_path, 3, 10)


def test_failed_eviction_keeps_ledger_consistent(tmp_path, monkeypatch):
    transfer.initialize(tmp_path)
    monkeypatch.setattr(transfer.storage, "safe", lambda *args: True)
    monkeypatch.setattr(transfer, "RETAIN", 4)
    name = "OR_routine.nc"
    path = transfer.source_path(tmp_path, name)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"abc")
    with transfer.connect(tmp_path) as db:
        db.execute("insert into files values(?,?,?,0,1,1)", (name, sha(path), 3))
    with pytest.raises(transfer.Blocked):
        transfer.room(tmp_path, 5)
    with transfer.connect(tmp_path) as db:
        resident = db.execute("select resident from files where name=?", (name,)).fetchone()[0]
    assert bool(resident) == path.exists()


def test_outcome_seal_detects_tampering(tmp_path):
    transfer.initialize(tmp_path)
    record = dict(id="one", product="winds", phase="screen", stratum="G18/season", state="done", names=[], checks=[])
    runner.save(tmp_path, "v1", record)
    assert runner.ledger(tmp_path, "v1")["one"] == record
    with transfer.connect(tmp_path) as db:
        db.execute("update outcomes set payload=?", (json.dumps(dict(record, state="failed")),))
    with pytest.raises(ValueError, match="Corrupt"):
        runner.ledger(tmp_path, "v1")


def test_frozen_protocol_rejects_modified_contents(tmp_path):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({"protocol": study.PROTOCOL, "units": []}))
    (tmp_path / "plan.sha256").write_text(sha(path))
    assert study.read(tmp_path)["units"] == []
    path.write_text(json.dumps({"protocol": study.PROTOCOL, "units": ["added"]}))
    with pytest.raises(ValueError, match="changed"):
        study.read(tmp_path)


def test_candidate_requires_independent_agreement():
    finding = dict(
        rule="fire_power_zero_minimum", status="candidate", reason="test", reported=0, calculated=3.0, details={"eligible_count": 2}
    )
    assert engine.combine([finding], [finding])[0]["status"] == "contradiction"
    altered = dict(finding, details={"eligible_count": 1})
    assert engine.combine([finding], [altered])[0]["status"] == "inconclusive"
    unproven = dict(finding, rule="other")
    assert engine.combine([unproven], [unproven])[0]["status"] == "inconclusive"


def test_selection_is_deterministic_and_keeps_groups_together():
    a = dict(name="a", size=1)
    b = dict(name="b", size=1)
    first = sampling.unit("lightning", [a, b], "G18/season", True)
    assert first == sampling.unit("lightning", [a, b], "G18/season", True)
    assert first["phase"] == "holdout"
    assert first["id"] != sampling.unit("lightning", [a], "G18/season", True)["id"]


def test_followup_receipt_tampering_is_rejected(tmp_path):
    unit = {"id": "a", "product": "winds", "phase": "screen"}
    plan = {"units": [unit], "extras": []}
    records = {"a": {"id": "a", "product": "winds", "phase": "screen", "stratum": "G18/season", "state": "done", "checks": []}}
    assert runner.controls(tmp_path, "v1", plan, records, "winds") == []
    receipt = tmp_path / "expansions" / "v1" / "winds.json"
    receipt.write_text(json.dumps([{"id": "modified"}]))
    with pytest.raises(ValueError, match="changed"):
        runner.controls(tmp_path, "v1", plan, records, "winds")


def test_unfinished_screen_does_not_freeze_followup(tmp_path):
    units = [dict(id="one", product="winds", phase="screen")]
    plan = dict(units=units, extras=[])
    assert runner.controls(tmp_path, "v1", plan, {}, "winds") == []
    assert not (tmp_path / "expansions" / "v1" / "winds.json").exists()


def test_completed_empty_response_does_not_spend_byte_allowance(tmp_path, monkeypatch):
    transfer.initialize(tmp_path)

    class Reply:
        status_code = 403
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class Client:
        def get(self, *args, **kwargs):
            return Reply()

    monkeypatch.setattr(transfer.local, "client", Client(), raising=False)
    with pytest.raises(transfer.Blocked):
        transfer.fetch(tmp_path, "https://noaa-goes19.s3.amazonaws.com/x", 100, limit=100)
    with transfer.connect(tmp_path) as db:
        assert transfer.usage(db) == 0


def test_import_does_not_initiate_online_pairing(tmp_path, monkeypatch):
    from research.pilot import catalog

    units = [dict(id=str(i), product="viirs", phase="screen", assets=[]) for i in range(100)]
    done = {u["id"]: dict(state="done") for u in units}
    monkeypatch.setattr(runner, "ledger", lambda *args: done)
    monkeypatch.setattr(runner, "saved_external", lambda *args: units)
    monkeypatch.setattr(runner, "enrich", lambda f, p, e: p)
    monkeypatch.setattr(runner, "controls", lambda *args: [])
    monkeypatch.setattr(catalog, "overlap_units", lambda *args: pytest.fail("Local imports must stay offline"))
    assert runner.run(tmp_path, {"units": []}, "v1", 1, "viirs", tmp_path) == done


def test_local_import_digest_is_checked_before_registration(tmp_path):
    transfer.initialize(tmp_path)
    name = "swath.nc"
    item = dict(name=name, size=128)
    (tmp_path / name).write_bytes(b"\x89HDF\r\n\x1a\n")
    (tmp_path / (name + ".sha256")).write_text("0" * 64)
    with pytest.raises(transfer.Blocked, match="checksum"):
        transfer.obtain(tmp_path, item, import_dir=tmp_path)
    assert not transfer.source_path(tmp_path, name).exists()


def test_disagreement_in_nested_counts_is_detected():
    row = dict(rule="viirs.mask_classes", status="exploratory", details={"counts": {"7": 1024}})
    other = dict(row, details={"counts": {"7": 1025}})
    assert not engine.agree(row, other)


def test_status_does_not_promote_missing_primary_inputs(tmp_path):
    from research.pilot.cli import summarize

    transfer.initialize(tmp_path)
    records = [
        dict(product=p, phase="screen", state="done", error="", checks=[dict(rule="placeholder", agreement=True, status="unavailable")])
        for p, n in sampling.TARGETS.items()
        for _ in range(n)
    ]
    assert not summarize(tmp_path, records, "v1")["complete"]
