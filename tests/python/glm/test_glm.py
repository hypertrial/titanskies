from __future__ import annotations

from pathlib import Path

import netCDF4
import numpy as np
import pytest

from ingest.glm.checker import GlmCounts, check_glm_hierarchy, count_glm
from ingest.glm.contract import load_contract
from ingest.glm.evidence import build_evidence, verify_seal
from ingest.glm.lean import LeanUnavailableError, build_lean_line, check_glm_hierarchy_lean, lean_binary
from ingest.glm.reader import GlmFileData, GlmReadError, read_lcfa

SUPPLIER = {"supplier_checksum": "b" * 32}


def _data(
    *,
    event_id: list[int],
    group_id: list[int],
    flash_id: list[int],
    event_parent: list[int],
    group_parent: list[int],
    scalar_events: int | None = None,
    scalar_groups: int | None = None,
    scalar_flashes: int | None = None,
) -> GlmFileData:
    return GlmFileData(
        event_id=np.array(event_id, dtype=np.int64),
        group_id=np.array(group_id, dtype=np.int64),
        flash_id=np.array(flash_id, dtype=np.int64),
        event_parent_group_id=np.array(event_parent, dtype=np.int64),
        group_parent_flash_id=np.array(group_parent, dtype=np.int64),
        event_count=len(event_id) if scalar_events is None else scalar_events,
        group_count=len(group_id) if scalar_groups is None else scalar_groups,
        flash_count=len(flash_id) if scalar_flashes is None else scalar_flashes,
    )


def _closed() -> GlmFileData:
    # 3 events in 2 groups in 1 flash; flash ID negative (operational form).
    return _data(
        event_id=[101, 102, 103],
        group_id=[11, 12],
        flash_id=[-5],
        event_parent=[11, 11, 12],
        group_parent=[-5, -5],
    )


def _counts(**overrides: int) -> GlmCounts:
    base: dict[str, int] = {
        "events": 3,
        "groups": 2,
        "flashes": 1,
        "scalar_event_count": 3,
        "scalar_group_count": 2,
        "scalar_flash_count": 1,
        "unique_events": 3,
        "unique_groups": 2,
        "unique_flashes": 1,
        "dangling_event_parents": 0,
        "orphan_groups": 0,
        "dangling_group_parents": 0,
        "unused_flashes": 0,
    }
    base.update(overrides)
    return GlmCounts(
        **base,
        first_dangling_event_parent=None,
        first_orphan_group=None,
        first_dangling_group_parent=None,
        first_unused_flash=None,
    )


def test_closed_hierarchy_is_sat() -> None:
    counts = count_glm(_closed())
    assert counts.violations == 0
    result = check_glm_hierarchy(counts, SUPPLIER)
    assert result.status == "SAT"
    assert result.smtlib
    assert check_glm_hierarchy_lean(counts) == "SAT"


def test_empty_file_is_vacuously_sat() -> None:
    counts = count_glm(_data(event_id=[], group_id=[], flash_id=[], event_parent=[], group_parent=[]))
    assert check_glm_hierarchy(counts, SUPPLIER).status == "SAT"
    assert check_glm_hierarchy_lean(counts) == "SAT"


@pytest.mark.parametrize(
    "data",
    [
        _data(event_id=[1], group_id=[7], flash_id=[-1], event_parent=[8], group_parent=[-1]),  # dangling event parent
        _data(event_id=[1], group_id=[7, 9], flash_id=[-1], event_parent=[7], group_parent=[-1, -1]),  # orphan group
        _data(event_id=[1], group_id=[7], flash_id=[-1], event_parent=[7], group_parent=[-2]),  # dangling group parent
        _data(event_id=[1], group_id=[7], flash_id=[-1, -2], event_parent=[7], group_parent=[-1]),  # unused flash
        _data(event_id=[1, 1], group_id=[7], flash_id=[-1], event_parent=[7, 7], group_parent=[-1]),  # duplicate event id
        _data(event_id=[1], group_id=[7], flash_id=[-1], event_parent=[7], group_parent=[-1], scalar_events=2),  # scalar mismatch
    ],
)
def test_broken_hierarchies_are_unsat_and_lean_agrees(data: GlmFileData) -> None:
    counts = count_glm(data)
    assert counts.violations > 0
    assert check_glm_hierarchy(counts, SUPPLIER).status == "UNSAT"
    assert check_glm_hierarchy_lean(counts) == "UNSAT"


def test_unsat_is_gated_without_supplier() -> None:
    counts = _counts(dangling_event_parents=1)
    result = check_glm_hierarchy(counts, None)
    assert result.status == "UNKNOWN"
    assert "provenance gate" in result.detail
    assert result.smtlib


def test_build_lean_line_format() -> None:
    assert build_lean_line(_counts()) == "GLM1 3 2 1 3 2 1 3 2 1 0 0 0 0"


def test_missing_lean_binary_fails_not_skips(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TITANSKIES_GLM_LEAN_BIN", str(tmp_path / "no-such-binary"))
    with pytest.raises(LeanUnavailableError):
        check_glm_hierarchy_lean(_counts())


def test_lean_binary_is_present_for_this_suite() -> None:
    assert lean_binary().exists(), "build the Lean checker (titanskies_glm) first"


def test_contract_fields_and_hash() -> None:
    contract = load_contract()
    assert contract.version == "glm/v1"
    assert contract.product_id == "GOES19-GLM-L2-LCFA"
    assert contract.satellite == "GOES-19"
    assert contract.rule_set_version == "glm-lcfa-1"


def test_evidence_is_sealed_and_verifies() -> None:
    contract = load_contract()
    result = check_glm_hierarchy(_counts(dangling_event_parents=1), SUPPLIER)
    record = build_evidence(
        contract,
        result,
        source={"file": "OR_GLM-L2-LCFA_G19_TEST.nc", "sha256": "c" * 64},
        git_revision="test-revision",
        provenance=SUPPLIER,
    )
    assert record["kind"] == "glm-evidence"
    assert record["result"]["status"] == "UNSAT"
    assert verify_seal(record)
    tampered = dict(record)
    tampered["result"] = {**record["result"], "status": "SAT"}
    assert not verify_seal(tampered)


def _write_lcfa(path: Path, data: GlmFileData, *, omit: str | None = None) -> None:
    with netCDF4.Dataset(str(path), "w") as ds:
        ds.createDimension("number_of_events", len(data.event_id))
        ds.createDimension("number_of_groups", len(data.group_id))
        ds.createDimension("number_of_flashes", len(data.flash_id))
        arrays: dict[str, np.ndarray] = {
            "event_id": data.event_id,
            "group_id": data.group_id,
            "flash_id": data.flash_id,
            "event_parent_group_id": data.event_parent_group_id,
            "group_parent_flash_id": data.group_parent_flash_id,
        }
        for name, values in arrays.items():
            if name == omit:
                continue
            dim = {"event_id": "number_of_events", "group_id": "number_of_groups", "flash_id": "number_of_flashes"}.get(
                name,
                "number_of_events" if name == "event_parent_group_id" else "number_of_groups",
            )
            variable = ds.createVariable(name, "i8", (dim,))
            variable[...] = values
        for name, value in (
            ("event_count", data.event_count),
            ("group_count", data.group_count),
            ("flash_count", data.flash_count),
        ):
            if name == omit:
                continue
            variable = ds.createVariable(name, "i4", ())
            variable.assignValue(value)


def test_reader_round_trip_and_missing_variable(tmp_path: Path) -> None:
    path = tmp_path / "lcfa.nc"
    _write_lcfa(path, _closed())
    data = read_lcfa(path)
    assert data.event_count == 3
    assert count_glm(data).violations == 0
    bad_path = tmp_path / "bad.nc"
    _write_lcfa(bad_path, _closed(), omit="group_id")
    with pytest.raises(GlmReadError, match="group_id"):
        read_lcfa(bad_path)
