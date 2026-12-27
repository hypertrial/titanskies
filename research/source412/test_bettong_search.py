"""The durable candidate must reference the actual files at their agreed paths."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
from bettong import population_run
from bettong.errors import BettongError
from bettong.ledger import Ledger

spec = importlib.util.spec_from_file_location("study", Path(__file__).with_name("bettong_search.py"))
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)


def fixture(path):
    outputs = {}
    for name in ("candidate", "target"):
        data = f"1\t{name}\t{name}\t1\t2\t3\n".encode()
        for side in "ab":
            key = f"{name}-{side}"
            (path / f"subset4-{key}.tsv").write_bytes(data)
            outputs[key] = dict(rows=1, sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    source = json.dumps(dict(mode="subset4", outputs=outputs)).encode()
    (path / "subset4-receipt.json").write_bytes(source)
    return hashlib.sha256(source).hexdigest()


@pytest.mark.parametrize("fault", ["unlink", "replace", "overwrite", "none"])
def test_result_binding(tmp_path, monkeypatch, fault):
    pin = fixture(tmp_path)
    dest = tmp_path / "out"
    original = population_run._write_metadata

    def inject(stage_fd, filename, data):
        original(stage_fd, filename, data)
        if filename == "result.json":
            (stage,) = tmp_path.glob(".out.stage-*")
            file = stage / "results.jsonl"
            if fault in ("unlink", "replace"):
                file.unlink()
            if fault in ("replace", "overwrite"):
                file.write_bytes(b"modified")

    monkeypatch.setattr(population_run, "_write_metadata", inject)
    if fault == "none":
        study.run(tmp_path, dest, "subset4", pin, "synthetic")
    else:
        with pytest.raises((BettongError, OSError, ValueError)):
            study.run(tmp_path, dest, "subset4", pin, "synthetic")
    expected = ["freeze", "agreement"]
    if fault == "none":
        expected.append("candidate")
    root = dest if fault == "none" else next(tmp_path.glob(".out.stage-*"))
    assert [r["action"] for r in Ledger(root / "history.jsonl").events()] == expected


@pytest.mark.parametrize("name", ["contract.json", "result.json"])
@pytest.mark.parametrize("fault", ["unlink", "replace", "overwrite"])
def test_metadata_damage_at_result_write_prevents_candidate(tmp_path, monkeypatch, name, fault):
    pin = fixture(tmp_path)
    dest = tmp_path / "out"
    original = population_run._write_metadata
    injected = []

    def inject(stage_fd, filename, data):
        original(stage_fd, filename, data)
        if filename != "result.json":
            return
        (stage,) = tmp_path.glob(".out.stage-*")
        victim = stage / name
        assert victim.is_file()
        injected.append(victim)
        if fault == "unlink":
            victim.unlink()
        elif fault == "replace":
            replacement = stage / "substitute.tmp"
            replacement.write_bytes(b'{"substituted":true}\n')
            replacement.replace(victim)
        else:
            victim.write_bytes(b'{"overwritten":true}\n')

    monkeypatch.setattr(population_run, "_write_metadata", inject)
    with pytest.raises((BettongError, OSError, ValueError)):
        study.run(tmp_path, dest, "subset4", pin, "synthetic")
    (stage,) = tmp_path.glob(".out.stage-*")
    assert injected == [stage / name]
    assert not dest.exists()
    assert [r["action"] for r in Ledger(stage / "history.jsonl").events()] == ["freeze", "agreement"]


@pytest.mark.parametrize("kind", ["oversized", "fifo"])
def test_invalid_receipt_before_freeze(tmp_path, kind):
    import os

    pin = fixture(tmp_path)
    receipt = tmp_path / "subset4-receipt.json"
    receipt.unlink()
    if kind == "fifo":
        os.mkfifo(receipt)
    else:
        receipt.write_bytes(b" " * 1048577)
    with pytest.raises(ValueError, match="invalid projection receipt"):
        study.run(tmp_path, tmp_path / "out", "subset4", pin, "synthetic")
    assert not (tmp_path / "out").exists()


def test_changed_and_restored_input_blocks_commit(tmp_path, monkeypatch):
    pin = fixture(tmp_path)
    dest = tmp_path / "out"
    original = population_run._write_metadata

    def inject(stage_fd, filename, data):
        original(stage_fd, filename, data)
        if filename == "result.json":
            source = tmp_path / "subset4-target-a.tsv"
            raw = source.read_bytes()
            source.write_bytes(b"damage")
            source.write_bytes(raw)
            import os

            os.utime(source, (0, 0))

    monkeypatch.setattr(population_run, "_write_metadata", inject)
    with pytest.raises((BettongError, OSError, ValueError)):
        study.run(tmp_path, dest, "subset4", pin, "synthetic")
    (stage,) = tmp_path.glob(".out.stage-*")
    assert not dest.exists()
    assert [r["action"] for r in Ledger(stage / "history.jsonl").events()] == ["freeze", "agreement"]


def test_separate_edition_cannot_borrow_the_original_contract(tmp_path):
    pin = fixture(tmp_path)
    out = tmp_path / "out"
    for mode, weather in (("edition21", None), ("subset4", tmp_path), ("../full3", None)):
        with pytest.raises(ValueError):
            study.run(tmp_path, out, mode, pin, "synthetic", weather)
    assert not out.exists()


@pytest.mark.parametrize("fault", ["overwrite", "restore", "replace", "unlink"])
def test_provenance_receipt_changes_before_publication_refused(tmp_path, monkeypatch, fault):
    pin = fixture(tmp_path)
    dest = tmp_path / "out"
    receipt = tmp_path / "subset4-receipt.json"
    original = population_run._write_metadata
    injected = []

    def inject(stage_fd, filename, data):
        original(stage_fd, filename, data)
        if filename != "result.json":
            return
        old = receipt.read_bytes()
        injected.append(True)
        if fault == "unlink":
            receipt.unlink()
        elif fault == "replace":
            replacement = tmp_path / "replacement"
            replacement.write_bytes(old)
            replacement.replace(receipt)
        else:
            receipt.write_bytes(b"damaged")
            if fault == "restore":
                receipt.write_bytes(old)

    monkeypatch.setattr(population_run, "_write_metadata", inject)
    with pytest.raises((BettongError, OSError, ValueError)):
        study.run(tmp_path, dest, "subset4", pin, "synthetic")
    assert injected and not dest.exists()
    (stage,) = tmp_path.glob(".out.stage-*")
    assert [r["action"] for r in Ledger(stage / "history.jsonl").events()] == ["freeze", "agreement"]


@pytest.mark.parametrize("mode,count", [("full3", 708786), ("edition21", 716724)])
def test_historical_paths_and_contract_are_bound_before_dispatch(tmp_path, monkeypatch, mode, count):
    fixture(tmp_path)
    item = json.loads((tmp_path / "subset4-receipt.json").read_bytes())
    item["mode"] = mode
    for name, pin in item["outputs"].items():
        pin["rows"] = count if name.startswith("target") else 36727646
        pin["size"] = pin["rows"] * 100
    raw = json.dumps(item).encode()
    receipt = tmp_path / (mode + "-receipt.json")
    receipt.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    weather = tmp_path / "weather" if mode == "edition21" else None
    calls = []

    def capture(spec, investigation, actor, destination, targets, candidates, *, provenance_path):
        calls.append((spec, investigation, targets, candidates, provenance_path))
        return "a" * 64

    monkeypatch.setattr(study, "run_search", capture)
    study.run(tmp_path, tmp_path / "out", mode, digest, "synthetic", weather)
    ((plan, investigation, targets, candidates, provenance_path),) = calls
    assert provenance_path == receipt and plan.provenance == digest
    assert plan.targets.rows == count and plan.candidates.rows == 36727646
    assert plan.shifts == (-1440, 0, 1440)
    assert investigation == ("source412-table1-dec21" if weather else "source412-table1")
    assert targets == (tmp_path / ("edition21-target-a.tsv" if weather else "full2-target-a.tsv"), tmp_path / f"{mode}-target-b.tsv")
    base = weather or tmp_path
    assert candidates == (base / "full3-audit-candidate-a.tsv", base / "full3-candidate-b.tsv")
