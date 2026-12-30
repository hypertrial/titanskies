"""Isolation and historical-evidence guards for the schema-4 GLM entrypoint."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("bettong")
pytest.importorskip("netCDF4")

from ingest.glm import investigation as inv  # noqa: E402


@pytest.mark.parametrize("setting", ["unset", "repository", "child", "symlink"])
def test_run_root_must_be_isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str) -> None:
    monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
    if setting == "unset":
        monkeypatch.delenv(inv.RUN_ENV, raising=False)
    else:
        link = tmp_path / "link"
        if setting == "symlink":
            link.symlink_to(inv.REPO_ROOT, target_is_directory=True)
        target = {"repository": inv.REPO_ROOT, "child": inv.REPO_ROOT / "investigations", "symlink": link}[setting]
        monkeypatch.setenv(inv.RUN_ENV, str(target))
    with pytest.raises(SystemExit, match="outside the repository"):
        inv.main(["doctor"])
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("via", ["environment", "option", "abbreviated", "symlink"])
def test_data_root_cannot_write_into_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, via: str) -> None:
    monkeypatch.setenv(inv.RUN_ENV, str(tmp_path / "run"))
    target = inv.REPO_ROOT / "data"
    if via == "symlink":
        target = tmp_path / "link"
        target.symlink_to(inv.REPO_ROOT, target_is_directory=True)
    args = ["doctor"]
    if via in {"environment", "symlink"}:
        monkeypatch.setenv(inv.DATA_ENV, str(target))
    else:
        monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
        args += ["--data-dir" if via == "option" else "--data", str(target)]
    with pytest.raises(SystemExit, match="outside the repository"):
        inv.main(args)
    assert not (tmp_path / "run").exists()


def test_old_contract_is_refused_before_any_new_state_is_created(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run, data = tmp_path / "run", tmp_path / "data"
    old = tmp_path / "old-contract.json"
    old.write_text(json.dumps({"schema": "bettong.contract/1"}), encoding="utf-8")
    original = old.read_bytes()
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(data))
    with pytest.raises(SystemExit, match="schema-4"):
        inv.main(["freeze", "--contract", str(old)])
    assert old.read_bytes() == original
    assert not run.exists() and not data.exists()


_SERVICE_PROBE = """
import importlib, pkgutil, sys
import ingest.fire, ingest.glm
names = ["ingest.glm", *(m.name for m in pkgutil.walk_packages(ingest.glm.__path__, "ingest.glm.") if m.name != "ingest.glm.investigation")]
names += ["ingest.fire", *(m.name for m in pkgutil.walk_packages(ingest.fire.__path__, "ingest.fire."))]
for name in names:
    importlib.import_module(name)
print(sorted(m for m in sys.modules if m.split(".")[0] == "bettong"))
"""


def test_service_imports_do_not_load_optional_bettong() -> None:
    probe = subprocess.run([sys.executable, "-B", "-c", _SERVICE_PROBE], cwd=inv.REPO_ROOT, capture_output=True, text=True, check=True)
    assert probe.stdout.strip() == "[]"


def test_service_probe_detects_a_bettong_import() -> None:
    probe = subprocess.run(
        [sys.executable, "-B", "-c", "import bettong\n" + _SERVICE_PROBE],
        cwd=inv.REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "'bettong'" in probe.stdout


@pytest.mark.parametrize("name", ["../outside.nc", "/tmp/outside.nc", "nested/file.nc", "", ".", ".."])
def test_unsafe_unit_name_is_refused_before_state_is_created(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    run, data = tmp_path / "run", tmp_path / "data"
    contract = tmp_path / "contract.json"
    contract.write_text(
        json.dumps({"schema": "bettong.contract/4", "extensions": {"x_units": [{"file": name, "sha256": "a" * 64}], "x_golden_units": []}}),
        encoding="utf-8",
    )
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(data))
    with pytest.raises(ValueError):
        inv.main(["freeze", "--contract", str(contract)])
    assert not run.exists() and not data.exists()


def test_source_symlink_cannot_escape_raw_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    outside = tmp_path / "outside.nc"
    outside.write_bytes(b"invented input")
    (raw / "sample.nc").symlink_to(outside)
    contract = tmp_path / "contract.json"
    contract.write_text(
        json.dumps(
            {"schema": "bettong.contract/4", "extensions": {"x_units": [{"file": "sample.nc", "sha256": "a" * 64}], "x_golden_units": []}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv(inv.RUN_ENV, str(tmp_path / "run"))
    monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
    monkeypatch.setenv(inv.RAW_ENV, str(raw))
    with pytest.raises(ValueError, match="outside the raw root"):
        inv.main(["freeze", "--contract", str(contract)])
    assert outside.read_bytes() == b"invented input"
    assert not (tmp_path / "run").exists() and not (tmp_path / "data").exists()


def test_implicit_old_contract_is_not_migrated_or_overwritten(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = tmp_path / "run"
    contracts = run / "contracts"
    contracts.mkdir(parents=True)
    old = contracts / f"{inv.SLUG}-contract-v1.json"
    original = b'{"schema":"bettong.contract/1","historical":"preserve"}\n'
    old.write_bytes(original)
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
    with pytest.raises(SystemExit, match="schema-4"):
        inv.main(["freeze"])
    assert old.read_bytes() == original
    assert list(contracts.iterdir()) == [old]
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("verb", ["fetch", "audit", "qualify", "candidate", "attest", "promote", "replay"])
def test_lifecycle_cannot_skip_the_frozen_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], verb: str
) -> None:
    run, data = tmp_path / "run", tmp_path / "data"
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(data))
    args = [verb, "--agent-id", "operator", "--session-id", "synthetic", "--git-revision", "synthetic"]
    if verb == "audit":
        args += ["--window", "synthetic"]
    result = inv.main(args)
    envelope = json.loads(capsys.readouterr().out)
    assert result != 0
    assert envelope["status"] == "error"
    assert envelope["errors"][0]["code"] == "contract_missing"
    assert not list(run.glob("publication/*"))


@pytest.mark.parametrize(
    ("verb", "option"), [("freeze", "--contract"), ("promote", "--publication-dir"), ("kit", "--out"), ("review", "--list")]
)
def test_output_override_cannot_write_into_history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, verb: str, option: str) -> None:
    monkeypatch.setattr(inv, "REPO_ROOT", tmp_path / "repo")
    historic = tmp_path / "titanskies-data/bettong/glm-hierarchy"
    historic.mkdir(parents=True)
    run, data = tmp_path / "run", tmp_path / "data"
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(data))
    with pytest.raises(SystemExit, match="historical GLM roots"):
        inv.main([verb, f"{option}={historic / 'new'}"])
    assert not list(historic.iterdir()) and not run.exists() and not data.exists()


@pytest.mark.parametrize("child", ["publication", "investigations", "contracts"])
def test_symlinked_run_child_cannot_write_into_history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, child: str) -> None:
    monkeypatch.setattr(inv, "REPO_ROOT", tmp_path / "repo")
    historic = tmp_path / "titanskies-data/bettong/glm-hierarchy"
    historic.mkdir(parents=True)
    draft = historic / f"{inv.SLUG}-contract-v2.json"
    draft.write_bytes(b"untouchable")
    run = tmp_path / "run"
    run.mkdir()
    (run / child).symlink_to(historic, target_is_directory=True)
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
    with pytest.raises(SystemExit, match="historical GLM roots"):
        inv.main(["freeze"])
    assert list(historic.iterdir()) == [draft] and draft.read_bytes() == b"untouchable"
    assert not (tmp_path / "data").exists()
