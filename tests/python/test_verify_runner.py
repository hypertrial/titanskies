from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"


def _load(name: str, filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _runner() -> ModuleType:
    return _load("verify_runner", "verify_runner.py")


def _summary(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_dag_reports_failure_and_skips_dependents(tmp_path: Path) -> None:
    runner = _runner()
    nodes = [
        runner.Node("boom", ("sh", "-c", "echo injecting failure >&2; exit 3")),
        runner.Node("fine", ("true",)),
        runner.Node("child", ("true",), deps=("boom",)),
    ]
    summary = tmp_path / "summary.json"
    code = runner.run_dag(nodes, suite="test-failure", log_dir=tmp_path / "logs", summary_path=summary)

    payload = _summary(summary)
    by_name = {stage["name"]: stage for stage in payload["stages"]}
    assert code == 1
    assert payload["success"] is False
    assert by_name["boom"]["status"] == "failed"
    assert by_name["boom"]["exitCode"] == 3
    assert by_name["fine"]["status"] == "passed"
    assert by_name["child"]["status"] == "skipped"
    assert Path(by_name["boom"]["log"]).read_text(encoding="utf-8") == "injecting failure\n"


def test_dag_missing_executable_fails_node_instead_of_crashing(tmp_path: Path) -> None:
    runner = _runner()
    nodes = [runner.Node("nope", (str(tmp_path / "missing-binary"),))]
    summary = tmp_path / "summary.json"
    code = runner.run_dag(nodes, suite="test-missing", log_dir=tmp_path / "logs", summary_path=summary)

    payload = _summary(summary)
    assert code == 1
    assert payload["stages"][0]["status"] == "failed"
    assert payload["stages"][0]["exitCode"] == 127


def test_dag_jobs_one_respects_dependencies_over_declaration_order(tmp_path: Path) -> None:
    runner = _runner()
    marker = tmp_path / "stage order.txt"
    nodes = [
        runner.Node("second", ("sh", "-c", 'printf b >> "$1"', "sh", str(marker)), deps=("first",)),
        runner.Node("first", ("sh", "-c", 'printf a >> "$1"', "sh", str(marker))),
    ]
    code = runner.run_dag(
        nodes,
        suite="test-order",
        jobs=1,
        log_dir=tmp_path / "logs",
        summary_path=tmp_path / "summary.json",
    )

    assert code == 0
    assert marker.read_text(encoding="utf-8") == "ab"


def test_dag_signal_terminates_running_stage_and_records_it(tmp_path: Path) -> None:
    runner = _runner()
    nodes = [runner.Node("sleeper", ("sh", "-c", "sleep 30"))]
    summary = tmp_path / "summary.json"
    timer = threading.Timer(0.5, os.kill, args=(os.getpid(), signal.SIGTERM))
    timer.start()
    try:
        code = runner.run_dag(nodes, suite="test-signal", log_dir=tmp_path / "logs", summary_path=summary)
    finally:
        timer.cancel()

    payload = _summary(summary)
    assert code == 143
    assert payload["stages"][0]["status"] == "terminated"


def test_release_lock_refuses_live_pid_and_reclaims_stale_pid(tmp_path: Path, monkeypatch: object) -> None:
    release = _load("verify_release_under_test", "verify_release.py")
    lock = tmp_path / ".verify-release.lock"
    monkeypatch.setattr(release, "LOCK_PATH", lock)  # type: ignore[attr-defined]

    lock.write_text(f"{os.getpid()}\n", encoding="utf-8")
    assert release.acquire_lock() is False

    child = subprocess.Popen(["true"])
    child.wait()
    lock.write_text(f"{child.pid}\n", encoding="utf-8")
    assert release.acquire_lock() is True
    release.release_lock()
    assert not lock.exists()
