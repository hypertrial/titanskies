"""Tests for ingest/glm/investigation.py: the Bettong investigation of the GLM hierarchy claim.

The module needs the `verification` and `research` extras (bettong, h5py); without them this file skips. The Lean
checker must be built (make lean-build). As in test_glm.py, a missing binary fails the suite, it does not skip.
Every file is invented and written under tmp_path; nothing reads the real data or the network.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("bettong")
pytest.importorskip("h5py")
netCDF4 = pytest.importorskip("netCDF4")

from bettong import RunState, Store, build_replay_kit, load_contract, verify_replay_kit  # noqa: E402
from bettong.canonical import canonical_json_bytes  # noqa: E402
from bettong.regression import run_negative_controls  # noqa: E402
from bettong.solver import run_solver  # noqa: E402
from bettong.testing import exploratory_contract  # noqa: E402

from ingest.glm import investigation as inv  # noqa: E402
from ingest.glm.checker import check_glm_hierarchy, count_glm  # noqa: E402
from ingest.glm.investigation import synthetic_lcfa  # noqa: E402
from ingest.glm.lean import check_glm_hierarchy_lean  # noqa: E402
from ingest.glm.reader import GlmFileData, read_lcfa  # noqa: E402
from tests.python.glm.test_glm import _write_lcfa  # noqa: E402

RULES = (
    "scalar_events_minus_events",
    "scalar_groups_minus_groups",
    "scalar_flashes_minus_flashes",
    "duplicate_events",
    "duplicate_groups",
    "duplicate_flashes",
    "dangling_event_parents",
    "orphan_groups",
    "dangling_group_parents",
    "unused_flashes",
)
COUNT_NAMES = (*inv.SCALARS, *inv.COUNTS)  # the 13 exact integers of one file
CHECKSUM_REASON = {
    "valid": "equals the supplier checksum",
    "missing": "no supplier checksum is listed",
    "wrong": "file MD5 differs from the supplier checksum",
}
HEADLINES = {"SAT": "compatible", "UNSAT": "contradictory", "UNKNOWN": "inconclusive", "UNAVAILABLE": "unavailable"}
REVISION = "test-revision"
WRONG_MD5 = "0" * 32
EXTREME_MAX, EXTREME_MIN = 2**63 - 1, -(2**63)
CONSISTENT = synthetic_lcfa()
CONTRADICTED = synthetic_lcfa(event_parent=(11, 11, 99))  # event 99 dangles, which also leaves group 12 an orphan
THIRD = synthetic_lcfa(event_id=(301, 302), group_id=(31,), flash_id=(-7,), event_parent=(31, 31), group_parent=(-7,))
FILES: dict[str, GlmFileData | bytes] = {"consistent.nc": CONSISTENT, "contradicted.nc": CONTRADICTED}
COLUMNS = [
    "unit_ref",
    "claim_id",
    "verdict",
    *(f"reported.{name}" for name in (*inv.SCALARS, "supplier_checksum")),
    *(f"recomputed.{name}" for name in inv.COUNTS),
]
SEVERAL_FAULTS = synthetic_lcfa(
    scalars=(4, 2, 2), event_id=(101, 101, 103), event_parent=(11, 11, 99), group_parent=(-5, -7), flash_id=(-5, -6)
)
# Counted by hand: 4 scalar events against 3 events; event parent 99 dangles; group 12 is orphaned; group parent -7
# dangles; flash -6 is unused. Every other count matches.
SEVERAL_LITERAL = {
    "scalar_event_count": 4,
    "scalar_group_count": 2,
    "scalar_flash_count": 2,
    "events": 3,
    "groups": 2,
    "flashes": 2,
    "unique_events": 2,
    "unique_groups": 2,
    "unique_flashes": 2,
    "dangling_event_parents": 1,
    "orphan_groups": 1,
    "dangling_group_parents": 1,
    "unused_flashes": 1,
}
# (data, the rules it breaks). The first rows are the old check's own cases; the rest break one rule each, then several.
CASES = [
    pytest.param(CONSISTENT, frozenset(), id="consistent"),
    pytest.param(synthetic_lcfa(event_id=(), group_id=(), flash_id=(), event_parent=(), group_parent=()), frozenset(), id="empty"),
    pytest.param(
        synthetic_lcfa(event_id=(-101, -102, -103), group_id=(-11, -12), event_parent=(-11, -11, -12)),
        frozenset(),
        id="negative IDs",
    ),
    pytest.param(
        synthetic_lcfa(
            event_id=(EXTREME_MAX, EXTREME_MIN, 0),
            group_id=(EXTREME_MAX, EXTREME_MIN),
            flash_id=(0,),
            event_parent=(EXTREME_MAX, EXTREME_MAX, EXTREME_MIN),
            group_parent=(0, 0),
        ),
        frozenset(),
        id="64-bit extremes",
    ),
    pytest.param(
        synthetic_lcfa(
            event_id=(EXTREME_MIN, EXTREME_MAX, EXTREME_MAX),
            group_id=(EXTREME_MAX, EXTREME_MIN),
            flash_id=(0,),
            event_parent=(EXTREME_MAX, EXTREME_MAX, EXTREME_MIN),
            group_parent=(0, 0),
        ),
        frozenset({"duplicate_events"}),
        id="64-bit extremes, duplicate event",
    ),
    pytest.param(synthetic_lcfa(scalars=(4, 2, 1)), {"scalar_events_minus_events"}, id="scalar event count"),
    pytest.param(synthetic_lcfa(scalars=(3, 3, 1)), {"scalar_groups_minus_groups"}, id="scalar group count"),
    pytest.param(synthetic_lcfa(scalars=(3, 2, 2)), {"scalar_flashes_minus_flashes"}, id="scalar flash count"),
    pytest.param(synthetic_lcfa(event_id=(101, 101, 103)), {"duplicate_events"}, id="duplicate event ID"),
    pytest.param(synthetic_lcfa(group_id=(11, 11, 12), group_parent=(-5, -5, -5)), {"duplicate_groups"}, id="duplicate group ID"),
    pytest.param(synthetic_lcfa(flash_id=(-5, -5)), {"duplicate_flashes"}, id="duplicate flash ID"),
    pytest.param(
        synthetic_lcfa(event_id=(101, 102, 103, 104), event_parent=(11, 11, 12, 99)),
        {"dangling_event_parents"},
        id="dangling event parent",
    ),
    pytest.param(synthetic_lcfa(group_id=(11, 12, 13), group_parent=(-5, -5, -5)), {"orphan_groups"}, id="orphan group"),
    pytest.param(synthetic_lcfa(group_parent=(-5, -7)), {"dangling_group_parents"}, id="dangling group parent"),
    pytest.param(synthetic_lcfa(flash_id=(-5, -6)), {"unused_flashes"}, id="unused flash"),
    pytest.param(
        SEVERAL_FAULTS,
        {
            "scalar_events_minus_events",
            "duplicate_events",
            "dangling_event_parents",
            "orphan_groups",
            "dangling_group_parents",
            "unused_flashes",
        },
        id="several faults",
    ),
]


@pytest.fixture(autouse=True)
def _repo_cwd(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Lean command is relative to the repository root, so every test runs from there."""
    monkeypatch.chdir(inv.REPO_ROOT)


def _digest(path: Path, algorithm: str) -> str:
    return hashlib.new(algorithm, path.read_bytes()).hexdigest()


def _raw(folder: Path, name: str, data: GlmFileData | bytes, *, omit: str | None = None) -> Path:
    """Write one invented file, as LCFA arrays or raw bytes, and return its path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        _write_lcfa(path, data, omit=omit)
    return path


def _stored(tmp_path: Path, raw: Path) -> tuple[Path, str]:
    """Copy a file into the store under its SHA-256, which is how Bettong hands a file to the reader."""
    sha256 = _digest(raw, "sha256")
    store = tmp_path / "store"
    store.mkdir(exist_ok=True)
    (store / sha256).write_bytes(raw.read_bytes())
    return store / sha256, sha256


def _listed(state: str, own_md5: str) -> str | None:
    """The supplier checksum the contract lists: the file's own MD5, another one, or none."""
    return {"valid": own_md5, "wrong": WRONG_MD5, "missing": None}[state]


def _unit_contract(*units: tuple[str, str, str | None]) -> dict[str, Any]:
    """A contract with only its units, as the reader and the recount read it: (file, SHA-256, supplier checksum)."""
    listed = [{"file": name, "sha256": sha, "supplier_checksum": checksum} for name, sha, checksum in units]
    return {"extensions": {"x_units": listed, "x_golden_units": []}}


def _claim(store: Path, contract: dict[str, Any]) -> Any:
    """One file's claim, from the reader and the checker in the order the pipeline calls them."""
    observations = inv.GlmReader().decode(store, contract)
    reported = next(item for item in observations if item["kind"] == "reported")
    records = [item for item in observations if item["kind"] == "record"]
    return inv.GlmChecker().check(records, reported, contract)


def _recount(store: Path, sha256: str, contract: dict[str, Any]) -> dict[str, int]:
    return inv.GlmRecount().recompute([{"sha256": sha256, "path": str(store)}], contract)


def _single_headline(verdict: str) -> dict[str, int]:
    """The independent recount of one file with this verdict: its headline is 1, the rest are 0."""
    counts = dict.fromkeys(HEADLINES.values(), 0)
    counts[HEADLINES[verdict]] = 1
    return {"expected": 1, **counts}


def _unsat_rules(claim: Any) -> set[str]:
    return {item["id"] for item in claim["subclaims"] if item["verdict"] == "UNSAT" and item["id"] in RULES}


@pytest.mark.parametrize("state", ["valid", "missing", "wrong"])
@pytest.mark.parametrize(("data", "broken"), CASES)
def test_new_path_agrees_with_the_old_check(tmp_path: Path, data: GlmFileData, broken: frozenset[str], state: str) -> None:
    raw = _raw(tmp_path / "raw", "unit.nc", data)
    store, sha256 = _stored(tmp_path, raw)
    contract = _unit_contract(("unit.nc", sha256, _listed(state, _digest(raw, "md5"))))
    claim = _claim(store, contract)
    counts = count_glm(read_lcfa(raw))
    # The old gate accepts any hex digest, so a wrong one is passed as no checksum: it is not a verified one.
    provenance = {"supplier_checksum": _digest(raw, "md5")} if state == "valid" else None
    old = check_glm_hierarchy(counts, provenance)
    decision = "UNSAT" if broken else "SAT"  # the arithmetic, whatever the checksum
    assert claim["verdict"] == old.status
    values = {**claim["reported"], **claim["recomputed"]}
    assert {name: int(values[name]) for name in COUNT_NAMES} == {name: getattr(counts, name) for name in COUNT_NAMES}
    assert _unsat_rules(claim) == set(broken)
    assert claim["population"] == {"expected": 1, "observed": 1}
    checksum = next(item for item in claim["subclaims"] if item["id"] == "supplier_checksum")
    assert claim["reported"]["supplier_checksum"] == ("1" if state == "valid" else None)
    assert checksum["verdict"] == ("SAT" if state == "valid" else "UNKNOWN")
    assert CHECKSUM_REASON[state] in checksum["detail"]  # shown even when the verdict is SAT
    assert claim["verdict"] == ("SAT" if not broken else "UNSAT" if state == "valid" else "UNKNOWN")
    assert run_solver(claim["derivation"]["payload"], 10).verdict.value == decision
    assert check_glm_hierarchy(counts, {"supplier_checksum": _digest(raw, "md5")}).status == decision
    assert inv.LEAN.decide(claim).verdict.value == decision == check_glm_hierarchy_lean(counts)
    assert _recount(store, sha256, contract) == _single_headline(claim["verdict"])


def test_formatter_counts_rows_without_a_valid_checksum() -> None:
    rows: list[dict[str, Any]] = [
        {"verdict": "SAT", "reported.supplier_checksum": "1"},
        {"verdict": "UNKNOWN", "reported.supplier_checksum": "unavailable"},
    ]
    result = inv.GlmFormatter().derive_fields(rows)["result"]
    assert result is not None and result.endswith("Of all files, 1 had no listed supplier checksum or a different MD5.")


def _literal(claim: Any) -> dict[str, int]:
    return {name: int(value) for name, value in {**claim["reported"], **claim["recomputed"]}.items() if name in COUNT_NAMES}


def test_several_faults_have_the_counts_worked_out_by_hand(tmp_path: Path) -> None:
    raw = _raw(tmp_path / "raw", "unit.nc", SEVERAL_FAULTS)
    store, sha256 = _stored(tmp_path, raw)
    counts = count_glm(read_lcfa(raw))
    assert {name: getattr(counts, name) for name in COUNT_NAMES} == SEVERAL_LITERAL
    assert _literal(_claim(store, _unit_contract(("unit.nc", sha256, None)))) == SEVERAL_LITERAL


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


def test_narrow_typed_filled_and_scaled_arrays_are_read_raw(tmp_path: Path) -> None:
    raw = _realistic(tmp_path / "raw" / "unit.nc")
    store, sha256 = _stored(tmp_path, raw)
    contract = _unit_contract(("unit.nc", sha256, None))
    assert {name: getattr(count_glm(read_lcfa(raw)), name) for name in COUNT_NAMES} == REALISTIC_LITERAL
    claim = _claim(store, contract)
    assert claim["verdict"] == "SAT"
    assert _literal(claim) == REALISTIC_LITERAL
    assert _recount(store, sha256, contract) == _single_headline("SAT")


def test_empty_scalar_is_unavailable_to_the_reader_and_the_recount(tmp_path: Path) -> None:
    raw = _realistic(tmp_path / "raw" / "unit.nc", empty_event_count=True)
    store, sha256 = _stored(tmp_path, raw)
    contract = _unit_contract(("unit.nc", sha256, None))
    claim = _claim(store, contract)
    assert claim["verdict"] == "UNAVAILABLE"
    assert claim["subclaims"][0]["detail"] == "IndexError"
    assert claim["population"] == {"expected": 0, "observed": 0}
    assert _recount(store, sha256, contract) == _single_headline("UNAVAILABLE")


def test_fetch_with_a_contract_takes_that_contracts_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lab = Lab(tmp_path, monkeypatch, capsys, FILES)
    v1 = lab.contract_path
    _raw(lab.raw, "third.nc", THIRD)
    lab.write_contract(2, ["consistent.nc", "third.nc"])  # v2 is the newest version, so the flag is what picks v1
    assert lab.step("freeze", "1", "--contract", str(v1))[0] == 0
    code, envelope = lab.step("fetch", "1", "--contract", str(v1))
    assert code == 0, envelope["errors"]
    store = Store(lab.data, readonly=True)
    try:
        digests = RunState.load(store.root / "state" / f"{load_contract(v1)['content_sha256']}.json").digests
        fetched = {source["sha256"] for source in store.get_asset(digests["sources"])}
    finally:
        store.close()
    assert fetched == {_digest(lab.raw / name, "sha256") for name in ("consistent.nc", "contradicted.nc")}


def test_checksum_gaps_reach_the_csv_and_the_result_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    files: dict[str, GlmFileData | bytes] = {
        "no-checksum.nc": synthetic_lcfa(event_id=(401, 402, 403)),
        "wrong-checksum.nc": synthetic_lcfa(
            scalars=(2, 1, 1), event_id=(501, 502), group_id=(21,), flash_id=(-8,), event_parent=(21, 21), group_parent=(-8,)
        ),
        "contradicted.nc": CONTRADICTED,
    }
    lab = Lab(tmp_path, monkeypatch, capsys, files, checksums={"no-checksum.nc": "missing", "wrong-checksum.nc": "wrong"})
    edition = lab.publish()
    evidence = lab.run / "publication" / f"{inv.SLUG}-{edition['claim_digest'][:16]}-evidence.csv"
    with evidence.open(newline="", encoding="utf-8") as handle:
        rows = {row["unit_ref"]: row["reported.supplier_checksum"] for row in csv.DictReader(handle)}
    assert rows == {"no-checksum.nc": "unavailable", "wrong-checksum.nc": "unavailable", "contradicted.nc": "1"}
    assert edition["result"].endswith("Of all files, 2 had no listed supplier checksum or a different MD5.")


def _damaged(kind: str, tmp_path: Path) -> Path:
    if kind == "missing variable":
        return _raw(tmp_path / "raw", "unit.nc", CONSISTENT, omit="group_id")
    if kind == "truncated":
        whole = _raw(tmp_path / "whole", "unit.nc", CONSISTENT)
        return _raw(tmp_path / "raw", "unit.nc", whole.read_bytes()[: whole.stat().st_size // 2])
    if kind == "damaged data":  # the file opens, and its own checksum then fails on the changed ID
        path = tmp_path / "damaged.nc"
        with netCDF4.Dataset(str(path), "w") as dataset:
            dataset.createDimension("number_of_events", 3)
            dataset.createVariable("event_id", "i8", ("number_of_events",), fletcher32=True)[...] = np.array([700001, 700002, 700003])
            for name in ("group_id", "flash_id", "event_parent_group_id", "group_parent_flash_id"):
                dataset.createVariable(name, "i8", ("number_of_events",))[...] = np.array([1, 2, 3])
            for name in ("event_count", "group_count", "flash_count"):
                dataset.createVariable(name, "i4").assignValue(3)
        content = path.read_bytes()
        assert content.count(np.int64(700002).tobytes()) == 1
        return _raw(tmp_path / "raw", "unit.nc", content.replace(np.int64(700002).tobytes(), np.int64(700009).tobytes()))
    return _raw(tmp_path / "raw", "unit.nc", b"not a NetCDF file\n")


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        ("missing variable", "GlmReadError: group_id"),
        ("truncated", "GlmReadError"),
        ("not NetCDF", "GlmReadError"),
        ("damaged data", "RuntimeError"),
    ],
)
def test_unreadable_file_is_unavailable_with_a_reason_and_no_path(tmp_path: Path, kind: str, reason: str) -> None:
    store, sha256 = _stored(tmp_path, _damaged(kind, tmp_path))
    contract = _unit_contract(("unit.nc", sha256, None))
    claim = _claim(store, contract)
    assert claim["verdict"] == "UNAVAILABLE"
    read = claim["subclaims"][0]
    assert read["id"] == "read"
    assert read["detail"].startswith(reason)
    assert "/" not in read["detail"] and str(tmp_path) not in read["detail"]
    assert all(claim["reported"][name] is None for name in inv.SCALARS)
    assert claim["population"] == {"expected": 0, "observed": 0}
    assert _recount(store, sha256, contract) == _single_headline("UNAVAILABLE")


def test_unlisted_file_is_refused_by_reader_and_recount(tmp_path: Path) -> None:
    store, sha256 = _stored(tmp_path, _raw(tmp_path / "raw", "unit.nc", CONSISTENT))
    contract = _unit_contract(("other.nc", "0" * 64, None))
    with pytest.raises(KeyError):
        inv.GlmReader().decode(store, contract)
    with pytest.raises(KeyError):
        _recount(store, sha256, contract)


@pytest.mark.parametrize(
    ("name", "error", "refused"),
    [
        ("count_glm", RuntimeError("a bug in the lab's count"), True),
        ("read_lcfa", TypeError("a bug in the reader"), True),
        ("read_lcfa", OSError("unreadable"), False),
    ],
)
def test_only_a_read_error_makes_a_file_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, error: Exception, refused: bool
) -> None:
    def fail(*_args: Any) -> Any:
        raise error

    monkeypatch.setattr(inv, name, fail)
    store, sha256 = _stored(tmp_path, _raw(tmp_path / "raw", "unit.nc", CONSISTENT))
    contract = _unit_contract(("unit.nc", sha256, None))
    if refused:
        with pytest.raises(type(error)):
            inv.GlmReader().decode(store, contract)
    else:
        assert _claim(store, contract)["verdict"] == "UNAVAILABLE"


def test_the_controls_pass_bettongs_negative_control_gate() -> None:
    results = run_negative_controls(
        lambda records, reported, contract: inv.GlmChecker().check(records, reported, dict(contract)), inv.CONTROLS, {}
    )
    assert [result["name"] for result in results if not result["passed"]] == []


def _rules_broken(control: Any) -> set[str]:
    return _unsat_rules(inv.GlmChecker().check(control.observations, control.reported, {}))


@pytest.mark.parametrize("rule", RULES)
def test_a_control_breaks_only_this_rule(rule: str) -> None:
    assert [control.name for control in inv.CONTROLS if _rules_broken(control) == {rule}]


def _fake_lean(folder: Path, answer: str) -> None:
    """A stand-in for the Lean checker at the contract's relative command, which answers with one line."""
    binary = folder / "lean" / ".lake" / "build" / "bin" / "titanskies_glm"
    binary.parent.mkdir(parents=True)
    binary.write_text(f"#!/bin/sh\necho {answer}\n", encoding="utf-8")
    binary.chmod(0o755)


class Lab:
    """One investigation under tmp_path: run folder, data root and raw folder, with its contract, golden file and
    registry. The environment variables are set on each call, so two labs can run one after the other in a test."""

    def __init__(
        self,
        root: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        files: Mapping[str, GlmFileData | bytes],
        outcome: str = "SAT",
        checksums: Mapping[str, str] | None = None,
    ) -> None:
        self.root = root
        self.run = root / "run"
        self.data = root / "data"
        self.raw = root / "raw"
        self.golden = self.run / "investigations" / inv.SLUG / "golden.nc"
        self.monkeypatch, self.capsys = monkeypatch, capsys
        self.checksums = dict(checksums or {})  # per file: "missing" or "wrong"; the rest list their own MD5
        for folder in (self.run / "contracts", self.run / "publication", self.data, self.golden.parent):
            folder.mkdir(parents=True)
        for name, data in files.items():
            _raw(self.raw, name, data)
        _write_lcfa(self.golden, synthetic_lcfa(event_id=(201, 202, 203)))
        registry = {
            "schema": "bettong.data-sources/1",
            "sources": [
                {
                    "id": inv.SOURCE_ID,
                    "owner": "invented owner",
                    "endpoint_hosts": [],
                    "terms_url": "not applicable: invented data",
                    "attribution": "invented files",
                    "credentials": {"type": "none", "ref": ""},
                    "freshness": "static",
                    "last_reviewed": {"actor": "glm-operator", "at": "2026-01-01T00:00:00Z"},
                }
            ],
        }
        (self.run / "contracts" / "data-sources.json").write_bytes(canonical_json_bytes(registry) + b"\n")
        self.write_contract(1, list(files), outcome)
        self.contract_path = self.run / "contracts" / f"{inv.SLUG}-contract-v1.json"

    def write_contract(self, version: int, names: Sequence[str], outcome: str = "SAT") -> Path:
        """Write an unfrozen contract whose units are the named raw files, each listed with its own MD5."""
        golden_sha256 = _digest(self.golden, "sha256")
        units = [
            {
                "file": name,
                "sha256": _digest(self.raw / name, "sha256"),
                "supplier_checksum": _listed(self.checksums.get(name, "valid"), _digest(self.raw / name, "md5")),
            }
            for name in names
        ]
        contract = exploratory_contract(
            investigation=inv.SLUG,
            version=version,
            question="Does each listed invented file satisfy the ten hierarchy rules?",
            populations=[{"id": "glm-files", "description": "Invented files.", "predicate": "listed under x_units"}],
            claims=[{"id": inv.CLAIM, "description": "The hierarchy is closed.", "population_id": "glm-files"}],
            solver={
                "engine": "z3",
                "timeout_seconds": 10,
                "independent": {
                    "required": True,
                    "engine": "lean",
                    "command": list(inv.LEAN_COMMAND),
                    "timeout_seconds": inv.LEAN_TIMEOUT,
                },
            },
            regression={
                "golden_ref": f"investigations/{inv.SLUG}/golden.nc",
                "golden_sha256": golden_sha256,
                "expected": {inv.CLAIM: outcome},
            },
            budgets={"max_total_bytes": 10**9, "max_objects": 1000, "max_runtime_seconds": 3600, "max_solver_calls": 1000},
            policy={"allowed_hosts": [], "publish": True, "requires_verifier_attestation": True},
            promotion={"min_coverage": "1", "max_inconclusive": 0, "require_independent_replication": True},
            publication={"csv_columns": COLUMNS, "allow_preliminary": False},
            extensions={
                "x_units": units,
                "x_golden_units": [{"file": self.golden.name, "sha256": golden_sha256, "supplier_checksum": None}],
            },
        )
        path = self.run / "contracts" / f"{inv.SLUG}-contract-v{version}.json"
        path.write_bytes(canonical_json_bytes(contract) + b"\n")
        return path

    def activate(self) -> None:
        self.monkeypatch.setenv(inv.RUN_ENV, str(self.run))
        self.monkeypatch.setenv(inv.DATA_ENV, str(self.data))
        self.monkeypatch.setenv(inv.RAW_ENV, str(self.raw))

    def call(self, *argv: str) -> tuple[int, dict[str, Any]]:
        """Run one verb through main, and return its exit code and its envelope."""
        self.activate()
        code = inv.main(list(argv))
        return code, json.loads(self.capsys.readouterr().out.strip().splitlines()[-1])

    def step(self, verb: str, round_: str = "1", *extra: str) -> tuple[int, dict[str, Any]]:
        """Run one verb in the session its role needs. A round gets sessions of its own."""
        if verb in ("freeze", "doctor"):
            return self.call(verb, "--agent-id", "glm-operator", "--session-id", f"{verb}-{round_}", *extra)
        if verb == "audit":
            extra = ("--window", "invented window", *extra)
        agent, session = {
            "attest": ("glm-verifier", f"verifier-{round_}"),
            "promote": ("glm-operator", f"publisher-{round_}"),
        }.get(verb, ("glm-operator", f"operator-{round_}"))
        return self.call(verb, "--agent-id", agent, "--session-id", session, "--git-revision", REVISION, *extra)

    def publish(self, round_: str = "1", extra: Sequence[str] = ()) -> dict[str, Any]:
        """Run every phase from freeze to promote, and return the edition. A later round is a correction."""
        verbs = ["freeze", "doctor", "fetch", "audit", "qualify", "candidate", "attest", "promote"]
        if round_ != "1":
            verbs.insert(2, "correct")
        for verb in verbs:
            reason = ("--reason", "invented correction") if verb == "correct" else ()
            code, envelope = self.step(verb, round_, *extra, *reason)
            assert code == 0, (verb, envelope["errors"])
        return self.edition()

    def edition(self) -> dict[str, Any]:
        """The current edition: the publication file that no retirement names."""
        publication = self.run / "publication"
        retired = {path.name.split("-")[2] for path in publication.glob("*-retired.json")}
        current = [
            path for path in publication.glob(f"{inv.SLUG}-*.json") if "retired" not in path.name and path.stem.split("-")[2] not in retired
        ]
        assert len(current) == 1, sorted(path.name for path in publication.iterdir())
        return json.loads(current[0].read_text(encoding="utf-8"))

    def replay_kit(self, kit: Path, contract_path: Path) -> Any:
        """Build a replay kit from the state of this contract, as the lab's own procedure does, and verify it."""
        self.activate()
        contract = load_contract(contract_path)
        store = Store(self.data, readonly=True)
        try:
            digests = RunState.load(store.root / "state" / f"{contract['content_sha256']}.json").digests
            build_replay_kit(
                kit,
                contract=contract,
                audit=store.get_asset(digests["audit"]),
                evidence=[store.get_asset(row["asset"]) for row in store.get_asset(digests["evidence"])],
                manifest=store.get_asset(digests["edition"]),
                attestation=store.get_asset(digests["attestation"]),
            )
        finally:
            store.close()
        return verify_replay_kit(kit, solver=run_solver)


def test_promoted_edition_replays_from_a_kit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    lab = Lab(tmp_path, monkeypatch, capsys, FILES)
    edition = lab.publish()
    kit = lab.replay_kit(tmp_path / "kit", lab.contract_path)
    assert edition["status"] == "promoted"
    assert kit.fully_replayed
    assert kit.claim_digest == edition["claim_digest"]
    assert kit.status == "promoted"
    code, envelope = lab.step("replay")
    assert code == 0, envelope["errors"]


FAULTS = [
    pytest.param("raw file missing", "fetch", 5, "file_missing", id="raw file missing"),
    pytest.param("raw byte changed", "audit", 1, "adapter_failed", id="raw byte changed"),
    pytest.param("golden outcome wrong", "qualify", 3, "not_qualified", id="golden outcome wrong"),
    pytest.param("recount disagrees", "audit", 2, "replication_mismatch", id="recount disagrees"),
    pytest.param("lean absent", "doctor", 5, "redecider_missing", id="lean absent"),
    pytest.param("lean answers error", "audit", 2, "replication_mismatch", id="lean answers error"),
    pytest.param("negative scalar", "audit", 2, "replication_mismatch", id="negative scalar count"),
    pytest.param("count_glm raises", "audit", 1, "adapter_failed", id="count_glm raises"),
    pytest.param("unreadable file", "qualify", 3, "not_qualified", id="unreadable file"),
]


@pytest.mark.parametrize(("fault", "stop", "exit_code", "code"), FAULTS)
def test_one_injected_fault_stops_the_run_with_its_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fault: str,
    stop: str,
    exit_code: int,
    code: str,
) -> None:
    files = dict(FILES)
    if fault == "negative scalar":
        files["negative.nc"] = synthetic_lcfa(scalars=(-1, 2, 1))
    if fault == "unreadable file":
        files["unreadable.nc"] = b"not a NetCDF file\n"
    lab = Lab(tmp_path, monkeypatch, capsys, files, outcome="UNSAT" if fault == "golden outcome wrong" else "SAT")
    target = lab.raw / "contradicted.nc"
    if fault == "raw file missing":
        target.unlink()
    if fault == "raw byte changed":
        data = target.read_bytes()
        target.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    if fault == "recount disagrees":
        original = inv.GlmRecount.recompute

        def off_by_one(self: inv.GlmRecount, refs: list[dict[str, Any]], contract: dict[str, Any]) -> dict[str, int]:
            counts = original(self, refs, contract)
            return {**counts, "compatible": counts["compatible"] + 1}

        monkeypatch.setattr(inv.GlmRecount, "recompute", off_by_one)
    if fault == "count_glm raises":
        monkeypatch.setattr(inv, "count_glm", _raises_runtime_error)
    if fault == "lean absent":
        (tmp_path / "empty").mkdir()
        monkeypatch.chdir(tmp_path / "empty")
    if fault == "lean answers error":
        _fake_lean(tmp_path / "fake", "error")
        monkeypatch.chdir(tmp_path / "fake")
    failed: tuple[str, int, list[str]] | None = None
    for verb in ("freeze", "doctor", "fetch", "audit", "qualify", "candidate", "attest", "promote"):
        status, envelope = lab.step(verb)
        if status:
            failed = (verb, status, [error["code"] for error in envelope["errors"]])
            break
    assert failed == (stop, exit_code, [code])


def _raises_runtime_error(_data: GlmFileData) -> Any:
    raise RuntimeError("a bug in count_glm")


def test_run_cut_off_after_audit_continues_in_a_new_process_to_the_same_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    expected = Lab(tmp_path / "straight", monkeypatch, capsys, FILES).publish()["claim_digest"]
    cut = Lab(tmp_path / "cut", monkeypatch, capsys, FILES)
    for verb in ("freeze", "doctor", "fetch", "audit"):
        assert cut.step(verb)[0] == 0
    cut.activate()
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "ingest.glm.investigation",
            "qualify",
            "--agent-id",
            "glm-operator",
            "--session-id",
            "operator-new-process",
            "--git-revision",
            REVISION,
        ],
        cwd=inv.REPO_ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1])["status"] == "ok"
    for verb in ("candidate", "attest", "promote"):
        assert cut.step(verb, "2")[0] == 0
    assert cut.edition()["claim_digest"] == expected


def test_correction_to_version_two_supersedes_the_first_edition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lab = Lab(tmp_path, monkeypatch, capsys, FILES)
    first = lab.publish()
    _raw(lab.raw, "third.nc", THIRD)
    v2 = lab.write_contract(2, ["consistent.nc", "third.nc"])  # adds third.nc, drops contradicted.nc
    second = lab.publish("2")  # v2 is the newest version, so no flag is needed
    assert second["claim_digest"] != first["claim_digest"]
    assert any("retired" in path.name for path in (lab.run / "publication").iterdir())
    evidence = (lab.run / "publication" / f"{inv.SLUG}-{second['claim_digest'][:16]}-evidence.csv").read_text()
    assert "third.nc" in evidence and "contradicted.nc" not in evidence
    kit = lab.replay_kit(tmp_path / "kit", v2)
    assert kit.fully_replayed and kit.claim_digest == second["claim_digest"]


@pytest.mark.parametrize(
    "setting",
    ["unset", "repository", "folder in repository", "symlink into repository"],
)
def test_run_folder_must_be_set_and_outside_the_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str) -> None:
    if setting == "unset":
        monkeypatch.delenv(inv.RUN_ENV, raising=False)
    else:
        inside = {
            "repository": inv.REPO_ROOT,
            "folder in repository": inv.REPO_ROOT / "investigations" / inv.SLUG,
            "symlink into repository": tmp_path / "link",
        }[setting]
        if setting == "symlink into repository":
            inside.symlink_to(inv.REPO_ROOT / "ingest")
        monkeypatch.setenv(inv.RUN_ENV, str(inside))
    with pytest.raises(SystemExit, match="outside this repository"):
        inv.main(["doctor", "--agent-id", "glm-operator", "--session-id", "d"])


@pytest.mark.parametrize("via", ["environment", "--data-dir=", "--data", "--da", "other letter case"])
def test_data_root_inside_the_repository_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, via: str) -> None:
    run = tmp_path / "run"
    run.mkdir()
    monkeypatch.setenv(inv.RUN_ENV, str(run))
    monkeypatch.setenv(inv.DATA_ENV, str(tmp_path / "data"))
    target = str(inv.REPO_ROOT / "data")
    argv = ["doctor", "--agent-id", "glm-operator", "--session-id", "d"]
    if via == "environment":
        monkeypatch.setenv(inv.DATA_ENV, target)
    elif via == "other letter case":
        swapped = Path(str(inv.REPO_ROOT).swapcase())
        if not swapped.exists():
            pytest.skip("needs a case-insensitive file system, as on macOS")
        monkeypatch.setenv(inv.DATA_ENV, str(swapped / "data"))
    elif via.endswith("="):
        argv.append(f"{via}{target}")
    else:
        argv += [via, target]
    with pytest.raises(SystemExit, match="outside this repository"):
        inv.main(argv)


_SERVICE_PROBE = """
import importlib, pkgutil, sys
import ingest.fire, ingest.glm
names = ["ingest.glm", *(m.name for m in pkgutil.walk_packages(ingest.glm.__path__, "ingest.glm.") if m.name != "ingest.glm.investigation")]
names += ["ingest.fire", *(m.name for m in pkgutil.walk_packages(ingest.fire.__path__, "ingest.fire."))]
for name in names:
    importlib.import_module(name)
print(sorted(m for m in sys.modules if m.split(".")[0] == "bettong"))
"""


def test_service_modules_do_not_load_bettong() -> None:
    """A fresh interpreter imports every ingest.glm and ingest.fire module but the lab's own: none may load bettong."""
    probe = subprocess.run([sys.executable, "-c", _SERVICE_PROBE], cwd=inv.REPO_ROOT, capture_output=True, text=True, check=True)
    assert probe.stdout.strip() == "[]"


def test_the_probe_would_see_bettong_if_the_lab_imported_it() -> None:
    """The positive control for the probe above: the investigation module does load bettong."""
    loaded = subprocess.run(
        [sys.executable, "-c", "import sys, ingest.glm.investigation; print(any(m.split('.')[0] == 'bettong' for m in sys.modules))"],
        cwd=inv.REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert loaded.stdout.strip() == "True"


def test_shared_contract_is_the_frozen_one() -> None:
    contract = load_contract(inv.REPO_ROOT / "shared" / f"{inv.SLUG}-contract-v1.json")  # verifies its own hash
    assert contract["mode"] == "frozen"
    assert len(contract["extensions"]["x_units"]) == 350
    assert contract["promotion"] == {"min_coverage": "1", "max_inconclusive": 0, "require_independent_replication": True}
