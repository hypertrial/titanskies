"""Small, disconnected GLM editions. All actors and NetCDF files here are synthetic."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("bettong")
pytest.importorskip("netCDF4")
pytest.importorskip("h5py")

from ingest.glm import investigation as lab  # noqa: E402
from ingest.glm import prepare  # noqa: E402
from tests.python.glm.test_glm import _write_lcfa  # noqa: E402


def _unit(path: Path) -> dict[str, str]:
    content = path.read_bytes()
    return {"file": path.name, "sha256": hashlib.sha256(content).hexdigest(), "supplier_checksum": hashlib.md5(content).hexdigest()}


def _example(folder: Path) -> None:
    """Fixed answers for three invented files, including one without a required array."""
    folder.mkdir()
    tables = lab.table_specs()
    fields = []
    for table in tables:
        del table["description"]
        table.update(date_field=None, undated_because="No dates in the fixture.")
        table.setdefault("row_unit", None)
        for field in table["fields"]:
            del field["meaning"]
            for key in ("unit", "whole", "min", "max"):
                field.setdefault(key, None)
            if field["id"] != "row_id":
                fields.append(f"{table['id']}.{field['id']}")
    documents = {"glm-protocol": {"from": "2026-12-25", "to": None}, "glm-format": {"from": "2026-12-30", "to": None}}
    claim = {"id": "hierarchy", "check": "lab", "fields": fields, "undated_because": "No dates."}
    answer = {
        "row_id": "arrays",
        "events": "3",
        "groups": "2",
        "flashes": "1",
        "unique_events": "3",
        "unique_groups": "2",
        "unique_flashes": "1",
        "dangling_event_parents": "0",
        "orphan_groups": "0",
        "dangling_group_parents": "0",
        "unused_flashes": "0",
    }
    cases = []
    checksums = {}
    for name, count, verdict in (("fits", 3, "SAT"), ("wrong", 4, "UNSAT"), ("absent", 3, "UNAVAILABLE")):
        path = folder / f"{name}.nc"
        absent = name == "absent"
        _write_lcfa(path, lab.synthetic_lcfa(scalars=(count, 2, 1)), omit="event_id" if absent else None)
        unit = _unit(path)
        checksums[path.name] = {"sha256": unit["sha256"], "supplier_md5": unit["supplier_checksum"]}
        reported = {"scalar_event_count": str(count), "scalar_group_count": "2", "scalar_flash_count": "1"}
        if absent:
            reported = dict.fromkeys(reported, "")
        reported["supplier_checksum"] = "valid"
        cases.append(
            {
                "id": name,
                "claim": "hierarchy",
                "unit_ref": path.name,
                "files": [{"name": path.name, "sha256": unit["sha256"], "origin": "invented"}],
                "rows": {"scalars": [reported], "arrays": [] if absent else [answer]},
                "verdict": verdict,
            }
        )
    example = {
        "schema": "bettong.example/1",
        "author": {"agent_id": "test-author", "session_id": "test-example"},
        "documents": documents,
        "copies_confirmed": list(documents),
        "rule": {"tables": tables, "claims": [claim]},
        "rests_on": {"hierarchy": {"lab": {"reading": [{"document": name, "place": "GLM"} for name in documents]}}},
        "objections": [],
        "cases": cases,
    }
    (folder / "example.json").write_text(json.dumps(example))
    (folder / "checksums.json").write_text(json.dumps(checksums))


def _build(base: Path, names: list[str]) -> Path:
    raw, example, golden = base / "raw", base / "example", base / "golden.nc"
    registry = base / "registry.json"
    raw.mkdir()
    _example(example)
    _write_lcfa(golden, lab.synthetic_lcfa(event_id=(7, 8, 9)))
    _write_lcfa(raw / "consistent.nc", lab.synthetic_lcfa(event_id=(1, 2, 3)))
    _write_lcfa(raw / "contradicted.nc", lab.synthetic_lcfa(group_parent=(-5, -6)))
    source = {
        "id": lab.SOURCE_ID,
        "owner": "invented",
        "endpoint_hosts": [],
        "terms_url": "invented",
        "attribution": "invented",
        "credentials": {"type": "none", "ref": ""},
        "freshness": "static",
        "last_reviewed": {"actor": "operator", "at": "2026-01-01T00:00:00Z"},
    }
    registry.write_text(json.dumps({"schema": "bettong.data-sources/1", "sources": [source]}))
    old = {
        "extensions": {"x_units": [_unit(raw / name) for name in names], "x_golden_units": [_unit(golden)]},
        "question": "Are these synthetic files consistent?",
        "populations": [{"id": "glm-files", "description": "Invented files", "predicate": "listed"}],
        "budgets": {"max_total_bytes": 10000000, "max_objects": 100, "max_runtime_seconds": 600, "max_solver_calls": 200},
    }
    run = base / "run"
    prepare._write_edition(run, old, golden, registry, example, example / "checksums.json")
    return run / "contracts" / f"{lab.SLUG}-contract-v2.json"


def _step(verb: str, *extra: str, actor: str = "operator", error: str | None = None) -> dict[str, Any]:
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "ingest.glm.investigation",
        verb,
        "--agent-id",
        actor,
        "--session-id",
        "test-" + actor,
        "--git-revision",
        "synthetic",
        "--workers",
        "1",
        "--json",
        *extra,
    ]
    result = subprocess.run(cmd, cwd=lab.REPO_ROOT, text=True, capture_output=True, timeout=90)
    assert result.stdout, result.stderr
    envelope = json.loads(result.stdout)
    assert (result.returncode == 0) == (error is None), (envelope["errors"], result.stderr)
    assert [e["code"] for e in envelope["errors"]] == ([error] if error else []), envelope["errors"]
    return envelope["data"]


def test_synthetic_publication_recovery_and_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = tmp_path / "run"
    monkeypatch.setenv(lab.RUN_ENV, str(run))
    monkeypatch.setenv(lab.DATA_ENV, str(tmp_path / "data"))
    monkeypatch.setenv(lab.RAW_ENV, str(tmp_path / "raw"))
    contract = _build(tmp_path, ["consistent.nc", "contradicted.nc"])
    subprocess.run(
        [
            str(Path(sys.executable).with_name("bettong")),
            "example",
            "--contract",
            str(contract),
            "--example",
            str(contract.parent / "example/example.json"),
            "--role",
            "scaffolder",
            "--agent-id",
            "test-author",
            "--session-id",
            "test-example",
        ],
        check=True,
        timeout=60,
    )
    _step("freeze", actor="freezer")
    raw = tmp_path / "raw/consistent.nc"
    saved = raw.rename(raw.with_suffix(".missing"))
    _step("fetch", error="file_missing")
    saved.rename(raw)
    _step("fetch")
    _step("audit", "--window", "synthetic")
    # Start a new process and session at the audit boundary.
    _step("qualify", actor="resume")
    _step("candidate", actor="resume", error="contradictions_unreviewed")
    _review(tmp_path / "sheets", "reviewer")
    _step("candidate", actor="resume")
    _step("attest", actor="resume", error="same_session")
    assert not list((run / "publication").iterdir())
    _step("attest", actor="verifier")
    _step("promote", actor="resume")
    kit = _step("kit", "--out", str(tmp_path / "kit"), "--solver", "lab")
    assert kit["fully_replayed"] and kit["verified"] == 2 and kit["status"] == "promoted"
    assert _step("replay")["phases"][0]["data"]["verified"] == 2

    from bettong.errors import ValidationError
    from bettong.replaykit import verify_replay_kit

    manifest = tmp_path / "kit/manifest.json"
    manifest.write_bytes(manifest.read_bytes() + b" ")
    with pytest.raises(ValidationError) as failure:
        verify_replay_kit(manifest.parent, workers=1, trusted_digest=kit["claim_digest"])
    assert failure.value.code == "kit_digest_mismatch"
    original = {p: p.read_bytes() for p in (run / "publication").iterdir()}
    _step("correct", "--reason", "Correct synthetic window")
    _step("fetch")
    _step("audit", "--window", "corrected")
    _step("qualify")
    _review(tmp_path / "updated", "updated-reviewer")
    _step("candidate")
    _step("attest", actor="second-verifier")
    _step("promote")
    assert all(p.read_bytes() == value for p, value in original.items())
    assert len(list((run / "publication").glob("*-retired.json"))) == 1
    second = _step("kit", "--out", str(tmp_path / "corrected-kit"), "--solver", "lab")
    assert second["fully_replayed"] and second["claim_digest"] != kit["claim_digest"]


def _review(sheets: Path, reviewer: str) -> None:

    _step("review", "--list", str(sheets), actor=reviewer)
    (sheet,) = sheets.glob("*.json")
    entry = json.loads(sheet.read_bytes())["entry"]
    assert entry["unit"] == "contradicted.nc"
    finding = {
        "entry": entry["entry"],
        "finding": "rule-holds",
        "because": "Group 12 points to missing flash -6 in the synthetic file.",
        "cites": [
            {
                "document": "glm-protocol",
                "place": "The Model and the Claim",
                "quote": "For one file, SAT exactly when all of the following hold:",
            }
        ],
    }
    answers = sheets / "answers.json"
    answers.write_text(json.dumps([finding]))
    _step("review", "--findings", str(answers), actor=reviewer)
