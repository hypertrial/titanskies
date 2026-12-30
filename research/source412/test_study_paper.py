"""Synthetic CLI contract checks for the paper diagnostic."""

import gzip
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("study_paper_cli_test", Path(__file__).with_name("study.py"))
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)


@pytest.fixture
def paper_cli(monkeypatch, tmp_path):
    import research.source412 as source

    data, evidence = tmp_path / "data", tmp_path / "evidence"
    data.mkdir()
    evidence.mkdir()
    order = tmp_path / "order.jsonl"
    order.write_bytes(b"synthetic\n")
    output = tmp_path / "output"
    calls = []

    def run(data_path, evidence_path, output_path, order_path, *, deadline):
        calls.append((data_path, evidence_path, output_path, order_path, deadline))
        return {"qualified": False}

    stub = SimpleNamespace(run=run)
    monkeypatch.setattr(source, "study_paper", stub, raising=False)
    monkeypatch.setitem(sys.modules, "bettong", SimpleNamespace(__file__=str(tmp_path / "bettong" / "__init__.py"), __version__="4.1.0"))
    monkeypatch.setattr(study.sysconfig, "get_path", lambda _: str(tmp_path))
    monkeypatch.setattr(
        study, "sys", SimpleNamespace(version_info=(3, 12), flags=SimpleNamespace(isolated=1, dont_write_bytecode=1), path=[])
    )
    monkeypatch.setattr(study.time, "monotonic", lambda: 10.0)

    def invoke(args):
        monkeypatch.setattr(sys, "argv", ["study", *map(str, args)])
        return study.main()

    args = ["paper", "--data", data, "--evidence", evidence, "--order", order, "--output", output]
    return invoke, args, stub, calls, output


def test_paper_dispatches_paths_deadline_and_result(paper_cli, capsys):
    invoke, args, _, calls, output = paper_cli
    invoke(args)
    assert calls == [(args[2], args[4], output, args[6], 3610.0)]
    message = json.loads(capsys.readouterr().out)
    assert message["result"] == {"qualified": False}
    assert not output.exists()


def test_unselected_extract_row_cannot_drift_between_attempts(monkeypatch, tmp_path):
    from research.source412 import study_paper

    tables = tmp_path / "attribution/tables"
    tables.mkdir(parents=True)
    monkeypatch.setattr(study_paper, "PAPER", tmp_path)
    with gzip.open(tables / "latvia-flags.csv.gz", "wt") as stream:
        stream.write("station\n")
        for sid in range(26000, 26012):
            stream.write(f"{sid}\n")
    root = tmp_path / "extracts"
    root.mkdir()
    names = ["order18.txt", "packet.csv"] + [f"18_GHCNh_LGM000{sid}_2026.psv" for sid in range(26000, 26012)]
    names += [f"{i}.ncep" for i in range(266)] + [f"18-{i}.parquet" for i in range(10)]
    data = b"99,999,unselected\n"
    for name in names:
        (root / name).write_bytes(data)
    expected = json.dumps(dict.fromkeys(names, hashlib.sha256(data).hexdigest()), sort_keys=True).encode("ascii")
    monkeypatch.setattr(study_paper, "EXTRACTS_SHA256", hashlib.sha256(expected).hexdigest())
    assert study_paper._extracts(root) == expected
    (root / "1.ncep").write_bytes(b"99,998,unselected\n")
    with pytest.raises(ValueError, match="unexpected Latvia extract inventory"):
        study_paper._extracts(root)


@pytest.mark.parametrize("option", ["--data", "--evidence", "--order", "--output"])
def test_required_arguments_refused_before_dispatch(paper_cli, capsys, option):
    invoke, args, _, calls, output = paper_cli
    index = args.index(option)
    del args[index : index + 2]
    with pytest.raises(SystemExit):
        invoke(args)
    assert calls == []
    assert capsys.readouterr().out == ""
    assert not output.exists()


@pytest.mark.parametrize("option", ["--reference", "--plan", "--plan-sha256", "--cohort"])
def test_incompatible_arguments_refused_before_dispatch(paper_cli, capsys, option):
    invoke, args, _, calls, output = paper_cli
    with pytest.raises(SystemExit):
        invoke([*args, option, "unrelated"])
    assert calls == []
    assert capsys.readouterr().out == ""
    assert not output.exists()


def test_dispatch_error_does_not_report_success_or_clobber(paper_cli, capsys):
    invoke, args, stub, _, output = paper_cli
    output.mkdir()
    sentinel = output / "sentinel"
    sentinel.write_bytes(b"preserve")

    def fail(*args, **kwargs):
        raise ValueError("invalid input")

    stub.run = fail
    with pytest.raises(ValueError, match="invalid input"):
        invoke(args)
    assert capsys.readouterr().out == ""
    assert sentinel.read_bytes() == b"preserve"


@pytest.mark.parametrize("fault", ["absent", "malformed", "symlink", "wrong-digest"])
def test_paper_rejects_bad_order_without_creating_output(tmp_path, monkeypatch, fault):
    from research.source412 import study_paper

    data, evidence = tmp_path / "titanskies-data", tmp_path / "evidence"
    data.mkdir()
    evidence.mkdir(mode=0o700)
    monkeypatch.setattr(study_paper, "ROOT", tmp_path)
    monkeypatch.setattr(study_paper, "PRIVATE", evidence)
    order, output = tmp_path / "order", evidence / "output"
    if fault == "malformed":
        order.write_bytes(b"not a valid order record\n")
    elif fault == "symlink":
        target = tmp_path / "real"
        target.write_bytes(b"preserved")
        order.symlink_to(target)
    elif fault == "wrong-digest":
        with order.open("xb") as stream:
            stream.truncate(22_186_838)
    with pytest.raises(FileNotFoundError if fault == "absent" else ValueError, match="order"):
        study_paper.run(data, evidence, output, order, deadline=time.monotonic() + 300)
    assert not output.exists()
