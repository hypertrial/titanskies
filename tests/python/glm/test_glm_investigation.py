"""Synthetic scientific parity tests for the Bettong 4.1 GLM adapters."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

bettong = pytest.importorskip("bettong")

from ingest.bettong_runtime import require_bettong  # noqa: E402

require_bettong()
pytest.importorskip("h5py")
netCDF4 = pytest.importorskip("netCDF4")

from bettong.solver import run_solver  # noqa: E402

from ingest.glm import investigation as inv  # noqa: E402
from ingest.glm import second_reader  # noqa: E402
from ingest.glm.reader import GlmFileData  # noqa: E402
from tests.python.glm.test_second_reader import _lcfa  # noqa: E402


def _parsed(values: dict[str, str]) -> dict[str, dict[str, str | None]]:
    return {
        name: {"raw": text, "value": text or None, "status": "ok" if text else "missing", "reason": ""} for name, text in values.items()
    }


@pytest.mark.parametrize("bad", [False, True])
@pytest.mark.parametrize("state", ["valid", "missing", "wrong"])
def test_rows_and_decision_agree_with_independent_reader(tmp_path: Path, bad: bool, state: str) -> None:
    raw = tmp_path / "sample.nc"
    _lcfa(raw, bad=bad)
    content = raw.read_bytes()
    sha = hashlib.sha256(content).hexdigest()
    stored = tmp_path / sha
    stored.write_bytes(content)
    supplier = {"valid": hashlib.md5(content).hexdigest(), "missing": None, "wrong": "0" * 32}[state]
    contract = {"extensions": {"x_units": [{"file": "sample.nc", "sha256": sha, "supplier_checksum": supplier}], "x_golden_units": []}}
    decoded = inv.GlmReader().decode(stored, contract)
    actual = {row["table"]: row["values"] for row in decoded}
    scalars, arrays, independent = second_reader.read_file(stored, supplier)
    assert actual == {"scalars": scalars, "arrays": arrays}
    rows = {row["table"]: [{"ref": row["ref"], "values": _parsed(row["values"])}] for row in decoded}
    claim = inv.GlmChecker().check(inv.CLAIM, "sample.nc", rows, contract)
    assert claim["verdict"] == independent
    assert run_solver(claim["derivation"]["payload"], 10).verdict.value == ("UNSAT" if bad else "SAT")
    assert inv.GlmReader().expected_units(contract) == [("hierarchy", "sample.nc")]


def test_contract_and_engine_read_the_actual_row_shape(tmp_path: Path) -> None:
    from bettong.contracts import validate_contract
    from bettong.documents import compile_contract
    from bettong.rules import read_unit
    from bettong.testing import exploratory_contract, unit_rows

    fields = [*(f"scalars.{name}" for name in inv.SCALARS), "scalars.supplier_checksum", *(f"arrays.{name}" for name in inv.COUNTS)]
    contract = exploratory_contract(
        investigation="glm-hierarchy",
        populations=[{"id": "glm-files", "description": "Invented files", "predicate": "listed"}],
        claims=[
            {
                "id": inv.CLAIM,
                "description": "closed",
                "population_id": "glm-files",
                "check": "lab",
                "checker_files": [{"path": "investigation.py", "sha256": "0" * 64}],
                "fields": fields,
                "undated_because": "Each file is checked on its own.",
            }
        ],
        tables=inv.table_specs(),
        regression={"golden_ref": "golden.nc", "golden_sha256": "0" * 64, "expected": {inv.CLAIM: {"sample.nc": "SAT"}}},
    )
    validate_contract(contract)
    raw = tmp_path / "sample.nc"
    _lcfa(raw)
    contents = raw.read_bytes()
    sha = hashlib.sha256(contents).hexdigest()
    stored = tmp_path / sha
    stored.write_bytes(contents)
    contract["extensions"] = {
        "x_units": [{"file": "sample.nc", "sha256": sha, "supplier_checksum": hashlib.md5(contents).hexdigest()}],
        "x_golden_units": [],
    }
    data = read_unit(compile_contract(contract), inv.CLAIM, unit_rows(inv.GlmReader().decode(stored, contract)))
    assert not data.unavailable and not data.reason
    assert inv.GlmChecker().check(inv.CLAIM, "sample.nc", data.rows, contract)["verdict"] == "SAT"
    from bettong.regression import run_negative_controls

    results = run_negative_controls(
        lambda claim, unit, rows, rules: inv.GlmChecker().check(claim, unit, rows, dict(rules)), inv.controls(), contract
    )
    assert [row for row in results if not row["passed"]] == []


@pytest.mark.parametrize(
    "data",
    [
        inv.synthetic_lcfa(scalars=(4, 2, 1)),
        inv.synthetic_lcfa(scalars=(3, 3, 1)),
        inv.synthetic_lcfa(scalars=(3, 2, 2)),
        inv.synthetic_lcfa(event_id=(101, 101, 103)),
        inv.synthetic_lcfa(group_id=(11, 11, 12), group_parent=(-5, -5, -5)),
        inv.synthetic_lcfa(flash_id=(-5, -5)),
        inv.synthetic_lcfa(event_id=(101, 102, 103, 104), event_parent=(11, 11, 12, 99)),
        inv.synthetic_lcfa(group_id=(11, 12, 13), group_parent=(-5, -5, -5)),
        inv.synthetic_lcfa(group_parent=(-5, -7)),
        inv.synthetic_lcfa(flash_id=(-5, -6)),
        inv.synthetic_lcfa(event_id=(), group_id=(), flash_id=(), event_parent=(), group_parent=()),
        inv.synthetic_lcfa(),
    ],
)
def test_thirteen_counts_and_independent_deciders_match(tmp_path: Path, data: GlmFileData) -> None:
    from bettong.leanbridge import LeanBridge

    from ingest.glm.checker import check_glm_hierarchy, count_glm
    from ingest.glm.lean import check_glm_hierarchy_lean
    from ingest.glm.reader import read_lcfa
    from tests.python.glm.test_glm import _write_lcfa

    raw = tmp_path / "sample.nc"
    _write_lcfa(raw, data)
    content = raw.read_bytes()
    sha = hashlib.sha256(content).hexdigest()
    stored = tmp_path / sha
    stored.write_bytes(content)
    supplier = hashlib.md5(content).hexdigest()
    contract = {"extensions": {"x_units": [{"file": raw.name, "sha256": sha, "supplier_checksum": supplier}], "x_golden_units": []}}
    decoded = inv.GlmReader().decode(stored, contract)
    rows = {row["table"]: [{"ref": row["ref"], "values": _parsed(row["values"])}] for row in decoded}
    result = inv.GlmChecker().check(inv.CLAIM, raw.name, rows, contract)
    counts = count_glm(read_lcfa(raw))
    assert all(result["recomputed"][name] is not None for name in inv.COUNTS)
    assert {name: int(result["recomputed"][name] or "") for name in inv.COUNTS} == {name: getattr(counts, name) for name in inv.COUNTS}
    assert [int(rows["scalars"][0]["values"][name]["value"]) for name in inv.SCALARS] == [getattr(counts, name) for name in inv.SCALARS]
    verdict = check_glm_hierarchy(counts, {"supplier_checksum": supplier}).status
    assert result["verdict"] == verdict == check_glm_hierarchy_lean(counts)
    lean_claim = {**result, "reported": {f"scalars.{name}": str(getattr(counts, name)) for name in inv.SCALARS}}
    assert LeanBridge(inv.LEAN_COMMAND, inv.LEAN_TIMEOUT, inv.GlmLean()).decide(lean_claim).verdict.value == verdict
    assert run_solver(result["derivation"]["payload"], 10).verdict.value == verdict
    assert second_reader.read_file(stored, supplier)[2] == verdict


def test_read_errors_are_unavailable_but_counting_errors_propagate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = tmp_path / "broken"
    raw.write_bytes(b"not a NetCDF file")
    contract = {"extensions": {"x_units": [{"file": "broken.nc", "sha256": "broken", "supplier_checksum": None}], "x_golden_units": []}}
    rows = inv.GlmReader().decode(raw, contract)
    assert rows[0]["values"]["scalar_event_count"] == "" and len(rows) == 1
    _lcfa(raw)
    monkeypatch.setattr(inv, "count_glm", lambda _: (_ for _ in ()).throw(RuntimeError("counting failed")))
    with pytest.raises(RuntimeError, match="counting failed"):
        inv.GlmReader().decode(raw, contract)


def test_historical_and_repository_roots_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(inv.RUN_ENV, str(inv.REPO_ROOT.parent / "titanskies-data" / "bettong" / "glm-hierarchy"))
    monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
    with pytest.raises(SystemExit, match="historical GLM roots"):
        inv.main(["doctor"])
    monkeypatch.setenv(inv.RUN_ENV, str(tmp_path / "run"))
    monkeypatch.setenv(inv.DATA_ENV, str(inv.REPO_ROOT / "data"))
    with pytest.raises(SystemExit, match="outside the repository"):
        inv.main(["doctor"])


@pytest.mark.parametrize("protected", ["glm-hierarchy", "glm-hierarchy-data"])
@pytest.mark.parametrize("via", ["run", "data", "option"])
@pytest.mark.parametrize("child", [False, True])
def test_protected_root_case_alias_and_missing_children_do_not_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, protected: str, via: str, child: bool
) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    monkeypatch.setattr(inv, "REPO_ROOT", repository)
    historic = tmp_path / "titanskies-data" / "bettong" / protected
    historic.mkdir(parents=True)
    alias = historic.with_name(historic.name.upper())
    if not alias.exists() or not alias.samefile(historic):
        pytest.skip("requires a case-insensitive filesystem")
    target = alias / "new-child" / "data" if child else alias
    run, data = tmp_path / "run", tmp_path / "safe"
    monkeypatch.setenv(inv.RUN_ENV, str(target if via == "run" else run))
    monkeypatch.setenv(inv.DATA_ENV, str(target if via == "data" else data))
    with pytest.raises(SystemExit, match="historical GLM roots"):
        inv.main(["doctor", "--data-dir", str(target)] if via == "option" else ["doctor"])
    assert not run.exists() and not data.exists() and not list(historic.iterdir())


@pytest.mark.parametrize("name", ["../escape.nc", "/tmp/out.nc", "nested/file.nc", "..", "a\\b", "bad\0name"])
def test_unsafe_source_names_refused_before_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    import json

    run = tmp_path / "run"
    contracts = run / "contracts"
    contracts.mkdir(parents=True)
    contract = {"schema": "bettong.contract/4", "extensions": {"x_units": [{"file": name, "sha256": "0" * 64}], "x_golden_units": []}}
    (contracts / f"{inv.SLUG}-contract-v1.json").write_text(json.dumps(contract))
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
    monkeypatch.setenv(inv.RAW_ENV, str(tmp_path / "raw"))
    with pytest.raises(ValueError, match="plain basenames"):
        inv.main(["fetch", "--agent-id", "operator", "--session-id", "one", "--git-revision", "synthetic"])
    assert not (tmp_path / "data").exists() and sorted(p.name for p in run.iterdir()) == ["contracts"]


def test_symlink_to_external_source_is_refused_before_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    run, raw = tmp_path / "run", tmp_path / "raw"
    contracts = run / "contracts"
    contracts.mkdir(parents=True)
    raw.mkdir()
    outside = tmp_path / "outside.nc"
    outside.write_bytes(b"outside")
    (raw / "unit.nc").symlink_to(outside)
    contract = {"schema": "bettong.contract/4", "extensions": {"x_units": [{"file": "unit.nc", "sha256": "0" * 64}], "x_golden_units": []}}
    (contracts / f"{inv.SLUG}-contract-v1.json").write_text(json.dumps(contract))
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
    monkeypatch.setenv(inv.RAW_ENV, str(raw))
    with pytest.raises(ValueError, match="outside the raw root"):
        inv.main(["fetch", "--agent-id", "operator", "--session-id", "one", "--git-revision", "synthetic"])
    assert not (tmp_path / "data").exists() and sorted(p.name for p in run.iterdir()) == ["contracts"]


def _realistic(path: Path, *, empty_event_count: bool = False) -> Path:
    """Write a consistent file with the types a real one has: narrow IDs with _Unsigned and a _FillValue, and one array
    with a scale factor. All are stored raw, so a reader that scaled them would see other numbers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with netCDF4.Dataset(str(path), "w") as ds:
        for dim, size in (("number_of_events", 3), ("number_of_groups", 2), ("number_of_flashes", 1), ("empty", 0)):
            ds.createDimension(dim, size)

        def raw_array(name: str, typ: str, dim: str, values: list[int], fill: int | None = None, **attrs: Any) -> None:
            variable = ds.createVariable(name, typ, (dim,), fill_value=fill)
            for key, value in attrs.items():
                setattr(variable, key, value)
            variable.set_auto_maskandscale(False)
            variable[...] = values

        raw_array("event_id", "i4", "number_of_events", [101, 102, 103])
        raw_array("group_id", "i4", "number_of_groups", [11, 12], fill=-999)
        raw_array("flash_id", "i2", "number_of_flashes", [-5], _Unsigned="true")
        raw_array("event_parent_group_id", "i4", "number_of_events", [11, 11, 12], scale_factor=2.0)
        raw_array("group_parent_flash_id", "i8", "number_of_groups", [-5, -5])
        for name, value in (("event_count", 3), ("group_count", 2), ("flash_count", 1)):
            if empty_event_count and name == "event_count":
                ds.createVariable(name, "i4", ("empty",))  # opens, and holds no value
                continue
            scalar = ds.createVariable(name, "i4", ())
            scalar.set_auto_maskandscale(False)
            scalar.assignValue(value)
    return path


REALISTIC_LITERAL = {
    "scalar_event_count": 3, "scalar_group_count": 2, "scalar_flash_count": 1,
    "events": 3, "groups": 2, "flashes": 1, "unique_events": 3, "unique_groups": 2, "unique_flashes": 1,
    "dangling_event_parents": 0, "orphan_groups": 0, "dangling_group_parents": 0, "unused_flashes": 0,
}  # fmt: skip


@pytest.mark.parametrize("empty", [False, True])
def test_raw_narrow_scaled_ids_and_empty_scalar(tmp_path: Path, empty: bool) -> None:
    raw = _realistic(tmp_path / "input.nc", empty_event_count=empty)
    digest = hashlib.sha256(raw.read_bytes()).hexdigest()
    stored = raw.rename(tmp_path / digest)
    unit = {"file": "input.nc", "sha256": digest, "supplier_checksum": None}
    contract = {"extensions": {"x_units": [unit], "x_golden_units": []}}
    decoded = {r["table"]: r["values"] for r in inv.GlmReader().decode(stored, contract)}
    scalars, arrays, verdict = second_reader.read_file(stored, None)
    assert decoded["scalars"] == scalars and decoded.get("arrays") == arrays
    if empty:
        assert verdict == "UNAVAILABLE" and arrays is None
        assert all(scalars[k] == "" for k in inv.SCALARS)
    else:
        assert verdict == "SAT" and arrays is not None
        assert {k: int((scalars | arrays)[k]) for k in REALISTIC_LITERAL} == REALISTIC_LITERAL


def test_preparation_preserves_the_historical_contract_pin() -> None:
    from ingest.glm.prepare import OLD_CONTRACT_SHA256

    document = inv.REPO_ROOT / "shared/glm-hierarchy-contract-v1.json"
    assert hashlib.sha256(document.read_bytes()).hexdigest() == OLD_CONTRACT_SHA256
