"""Bettong investigation of the GLM hierarchy claim (`glm/v1`): one GOES-19 GLM-L2-LCFA file is one unit.

The claim is the one `check_glm_hierarchy` decides: ten rules over 13 exact integers per file, read by `read_lcfa` and
counted by `count_glm`. Here the checker decides the rules with Python integers and names each broken rule in a
subclaim. Its derivation is SMT-LIB with the same ten differences, which Z3 decides again. A contradiction is UNSAT only
with a supplier checksum that equals the file's MD5; without one it is UNKNOWN, and its payload still encodes it.

Values are rationals, as Bettong requires, so the checksum is one value: "1" when the MD5 equals the listed checksum,
invalid when it differs, missing when none is listed. The three scalar counts are the reported observation; the ten
array counts are one record.

Run from the repository root, because the Lean command is relative to it:
    python -m ingest.glm.investigation <verb> ...
The data root and the raw folder come from TITANSKIES_GLM_HIERARCHY_DATA_DIR and TITANSKIES_GLM_HIERARCHY_RAW_DIR.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

import h5py
import netCDF4
import numpy as np
from bettong.cli import lab_main
from bettong.evidence import ClaimResult
from bettong.exact import format_rational
from bettong.leanbridge import LeanBridge
from bettong.pipeline import Adapters
from bettong.regression import NegativeControl
from bettong.solver import Verdict
from bettong.testing import SyntheticCase

from ingest.glm.checker import GlmCounts, count_glm
from ingest.glm.lean import build_lean_line
from ingest.glm.reader import GlmFileData, read_lcfa

REPO_ROOT = Path(__file__).resolve().parents[2]
SLUG = "glm-hierarchy"
CLAIM = "hierarchy"
DATA_ENV = "TITANSKIES_GLM_HIERARCHY_DATA_DIR"
RAW_ENV = "TITANSKIES_GLM_HIERARCHY_RAW_DIR"
SOURCE_ID = "glm-lcfa"
GOLDEN_FILE = "golden-lcfa.nc"
GOLDEN_REF = f"investigations/{SLUG}/golden.nc"
LEAN_COMMAND = ("lean/.lake/build/bin/titanskies_glm",)
LEAN_TIMEOUT = 60
SCALARS = ("scalar_event_count", "scalar_group_count", "scalar_flash_count")
COUNTS = (
    "events",
    "groups",
    "flashes",
    "unique_events",
    "unique_groups",
    "unique_flashes",
    "dangling_event_parents",
    "orphan_groups",
    "dangling_group_parents",
    "unused_flashes",
)
REQUIRED = 8  # the eight variables read_lcfa needs: five ID arrays and three scalars
_ID_VARIABLES = ("event_id", "group_id", "flash_id", "event_parent_group_id", "group_parent_flash_id")
_SCALAR_VARIABLES = ("event_count", "group_count", "flash_count")
_HEADLINE = {"SAT": "compatible", "UNSAT": "contradictory", "UNKNOWN": "inconclusive", "UNAVAILABLE": "unavailable"}
_LEAN_VERDICT = {"SAT": Verdict.SAT, "UNSAT": Verdict.UNSAT, "error": Verdict.ERROR}
COLUMNS = [
    "unit_ref",
    "claim_id",
    "verdict",
    *(f"reported.{name}" for name in SCALARS),
    *(f"recomputed.{name}" for name in COUNTS),
]
ZERO_SHA256 = "0" * 64
CONTROL_FILE = "control.nc"
_SHA256 = re.compile(r"[0-9a-f]{64}")
_MD5 = re.compile(r"[0-9a-f]{32}")
_LIMITATION = (
    "This repeats results already known for files examined before. Agreement is internal to each file: its IDs, parent "
    "references and counts agree with each other. It does not show that any lightning occurred. Duplicate IDs and orphan "
    "groups are counted by the lab's own code (count_glm) before Bettong sees them; Bettong checks those counts, not the IDs."
)


def build_contract(units: Sequence[Mapping[str, Any]], golden_sha256: str, *, total_bytes: int) -> dict[str, Any]:
    """Return the unfrozen contract for these units: each has file, sha256 and supplier_checksum (32 hex, or null).

    The golden file goes under extensions.x_golden_units, because the reader finds every file by its hash in the
    contract, and the golden file is not a unit of the frame. Budgets follow BETTONG_AGENT.md for D units and one
    golden unit, with three fetches, three passes, two reproductions and three replays, the Lean calls counted twice.
    total_bytes is the size of the raw files together. Raises ValueError for a repeated or unsafe file name, or a
    malformed hash or checksum. Writes nothing.
    """
    files = [unit["file"] for unit in units]
    if len(set(files)) != len(files) or any(Path(name).name != name for name in files):
        raise ValueError("unit file names must be distinct plain file names")
    for unit in units:
        checksum = unit.get("supplier_checksum")
        if not _SHA256.fullmatch(unit["sha256"]) or (checksum is not None and not _MD5.fullmatch(checksum)):
            raise ValueError(f"unit {unit['file']!r} has a malformed sha256 or supplier checksum")
    if not _SHA256.fullmatch(golden_sha256):
        raise ValueError("golden_sha256 is malformed")
    decided, golden = len(units), 1
    solver_calls = 2 * (3 * (3 * decided + 2 * golden) + 2 * (2 * decided + golden) + 3 * decided)
    unit_list = [{"file": unit["file"], "sha256": unit["sha256"], "supplier_checksum": unit.get("supplier_checksum")} for unit in units]
    return {
        "schema": "bettong.contract/1",
        "investigation": SLUG,
        "version": 1,
        "question": "Does each listed GOES-19 GLM-L2-LCFA file satisfy the ten hierarchy rules of glm/v1?",
        "mode": "exploratory",
        "populations": [
            {
                "id": "glm-files",
                "description": "The GOES-19 GLM-L2-LCFA files listed under x_units.",
                "predicate": "listed under extensions.x_units",
            }
        ],
        "claims": [
            {
                "id": CLAIM,
                "description": "The event, group and flash hierarchy of each file is closed.",
                "population_id": "glm-files",
            }
        ],
        "tolerances": [],
        "rules": [],
        "solver": {
            "engine": "z3",
            "timeout_seconds": 10,
            "independent": {
                "required": True,
                "engine": "lean",
                "command": list(LEAN_COMMAND),
                "timeout_seconds": LEAN_TIMEOUT,
            },
        },
        "regression": {"golden_ref": GOLDEN_REF, "golden_sha256": golden_sha256, "expected": {CLAIM: "SAT"}},
        "budgets": {
            "max_total_bytes": 3 * total_bytes,
            "max_objects": 3 * decided,
            "max_runtime_seconds": 600 * (decided + golden),
            "max_solver_calls": solver_calls,
        },
        "policy": {"allowed_hosts": [], "publish": True, "requires_verifier_attestation": True},
        "promotion": {"min_coverage": "1", "max_inconclusive": 0, "require_independent_replication": True},
        "publication": {"csv_columns": COLUMNS, "allow_preliminary": False},
        "extensions": {
            "x_units": unit_list,
            "x_golden_units": [{"file": GOLDEN_FILE, "sha256": golden_sha256, "supplier_checksum": None}],
        },
    }


def _listed(contract: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    """Return the contract's files by SHA-256: the units, then the golden file."""
    extensions = contract["extensions"]
    return {unit["sha256"]: unit for unit in [*extensions["x_units"], *extensions.get("x_golden_units", [])]}


def _item(unit_ref: str, sha256: str, kind: str, ref: str, values: dict[str, Any]) -> dict[str, Any]:
    return {
        "unit_ref": unit_ref,
        "claim_id": CLAIM,
        "kind": kind,
        "source_sha256": sha256,
        "ref": ref,
        "values": values,
    }


def _count(number: int) -> dict[str, Any]:
    text = format_rational(Fraction(number))
    return {"raw": text, "value": text, "status": "ok", "reason": ""}


def _checksum(state: str, listed: str | None) -> dict[str, Any]:
    """Return the checksum value: "1" when valid, invalid when different, missing when none is listed."""
    if state == "valid":
        return {"raw": listed, "value": "1", "status": "ok", "reason": ""}
    if state == "different":
        return {
            "raw": listed,
            "value": None,
            "status": "invalid",
            "reason": "file MD5 differs from the supplier checksum, so a contradiction cannot be verified",
        }
    return {
        "raw": None,
        "value": None,
        "status": "missing",
        "reason": "no supplier checksum is listed, so a contradiction cannot be verified",
    }


def _observations(unit_ref: str, sha256: str, counts: GlmCounts, checksum: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the reported observation (scalars and checksum) and the one record (the ten array counts)."""
    scalars = {name: _count(getattr(counts, name)) for name in SCALARS}
    reported = _item(unit_ref, sha256, "reported", "scalars", {**scalars, "supplier_checksum": {**checksum}})
    record = _item(unit_ref, sha256, "record", "arrays", {name: _count(getattr(counts, name)) for name in COUNTS})
    return reported, record


def _unreadable(unit_ref: str, sha256: str, reason: str, checksum: Mapping[str, Any]) -> dict[str, Any]:
    """Return the reported observation of a file with no readable record: every scalar is missing, with its reason."""
    missing = {"raw": None, "value": None, "status": "missing", "reason": reason}
    values = {name: dict(missing) for name in SCALARS}
    return _item(unit_ref, sha256, "reported", "scalars", {**values, "supplier_checksum": {**checksum}})


class GlmReader:
    """Reads one file, found by its SHA-256 in the contract: its counts from read_lcfa and count_glm, and its MD5."""

    def expected_units(self, contract: dict[str, Any]) -> list[str]:
        return [unit["file"] for unit in contract["extensions"]["x_units"]]

    def decode(self, raw_path: Path, contract: dict[str, Any]) -> list[dict[str, Any]]:
        sha256 = raw_path.name  # the store names each file by its SHA-256
        unit = _listed(contract).get(sha256)
        if unit is None:
            raise ValueError("a source file's SHA-256 is not listed in the contract")
        listed = unit.get("supplier_checksum")
        with raw_path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "md5").hexdigest()
        state = "missing" if listed is None else ("valid" if digest == listed else "different")
        checksum = _checksum(state, listed)
        try:
            counts = count_glm(read_lcfa(raw_path))
        except Exception as error:  # an unreadable file is UNAVAILABLE with its reason, not a failed phase
            reason = f"{type(error).__name__}: {str(error).replace(str(raw_path), '<file>')}"
            return [_unreadable(unit["file"], sha256, reason, checksum)]
        return list(_observations(unit["file"], sha256, counts, checksum))


def _smt_int(value: int) -> str:
    return f"(- {-value})" if value < 0 else str(value)


def _smtlib(diffs: Mapping[str, int]) -> str:
    """Return the ten differences as SMT-LIB, each equal to its value and to zero, as check_glm_hierarchy asserts."""
    lines = ["(set-logic QF_LIA)", *(f"(declare-const {name} Int)" for name in diffs)]
    for name, value in diffs.items():
        lines += [f"(assert (= {name} {_smt_int(value)}))", f"(assert (= {name} 0))"]
    return "\n".join([*lines, "(check-sat)"])


class GlmChecker:
    """Decides the ten rules of check_glm_hierarchy from exact integers, and names each rule in a subclaim.

    A file with no readable record is UNAVAILABLE, with its reason. Otherwise the verdict is SAT when every rule holds,
    UNSAT when one fails and the checksum is valid, and UNKNOWN when one fails and it is not.
    """

    def check(self, observations: list[dict[str, Any]], reported: dict[str, Any], contract: dict[str, Any]) -> ClaimResult:
        values = reported["values"]
        record = observations[0]["values"] if len(observations) == 1 else None
        if (
            record is None
            or any(values[name]["value"] is None for name in SCALARS)
            or any(record[name]["value"] is None for name in COUNTS)
        ):
            reason = next((values[name]["reason"] for name in SCALARS if values[name]["reason"]), "no readable record")
            return {
                "unit_ref": reported["unit_ref"],
                "claim_id": reported["claim_id"],
                "verdict": Verdict.UNAVAILABLE.value,
                "reported": dict.fromkeys(SCALARS),
                "recomputed": dict.fromkeys(COUNTS),
                "subclaims": [{"id": "read", "verdict": Verdict.UNAVAILABLE.value, "detail": reason}],
                "assumptions": [],
                "tolerances_applied": [],
                "derivation": {"kind": "smtlib", "payload": ""},
                "population": {"expected": 0, "observed": 0},
            }
        n = {name: int(values[name]["value"]) for name in SCALARS} | {name: int(record[name]["value"]) for name in COUNTS}
        diffs = {
            "scalar_events_minus_events": n["scalar_event_count"] - n["events"],
            "scalar_groups_minus_groups": n["scalar_group_count"] - n["groups"],
            "scalar_flashes_minus_flashes": n["scalar_flash_count"] - n["flashes"],
            "duplicate_events": n["events"] - n["unique_events"],
            "duplicate_groups": n["groups"] - n["unique_groups"],
            "duplicate_flashes": n["flashes"] - n["unique_flashes"],
            "dangling_event_parents": n["dangling_event_parents"],
            "orphan_groups": n["orphan_groups"],
            "dangling_group_parents": n["dangling_group_parents"],
            "unused_flashes": n["unused_flashes"],
        }
        checksum = values["supplier_checksum"]
        valid = checksum["status"] == "ok"
        if all(diff == 0 for diff in diffs.values()):
            verdict = Verdict.SAT
        elif valid:
            verdict = Verdict.UNSAT
        else:
            verdict = Verdict.UNKNOWN
        subclaims = [
            {"id": rule, "verdict": (Verdict.SAT if diff == 0 else Verdict.UNSAT).value, "detail": f"difference {diff}"}
            for rule, diff in diffs.items()
        ]
        subclaims.append(
            {
                "id": "supplier_checksum",
                "verdict": (Verdict.SAT if valid else Verdict.UNKNOWN).value,
                "detail": checksum["reason"] or "file MD5 equals the supplier checksum",
            }
        )
        return {
            "unit_ref": reported["unit_ref"],
            "claim_id": reported["claim_id"],
            "verdict": verdict.value,
            "reported": {name: values[name]["value"] for name in SCALARS},
            "recomputed": {name: record[name]["value"] for name in COUNTS},
            "subclaims": subclaims,
            "assumptions": [],
            "tolerances_applied": [],
            "derivation": {"kind": "smtlib", "payload": _smtlib(diffs)},
            "population": {"expected": REQUIRED, "observed": REQUIRED},
        }


def _recount_file(path: Path, listed: str | None) -> str:
    """Return one file's verdict, counted with h5py and sorted arrays, sharing no code with the reader or checker."""
    try:
        with h5py.File(path, "r") as handle:
            if any(name not in handle for name in (*_ID_VARIABLES, *_SCALAR_VARIABLES)):
                return Verdict.UNAVAILABLE.value
            ids = {name: np.asarray(handle[name][...]).astype(np.int64) for name in _ID_VARIABLES}
            scalar_event, scalar_group, scalar_flash = (int(np.asarray(handle[name][()]).reshape(-1)[0]) for name in _SCALAR_VARIABLES)
        with path.open("rb") as raw:
            digest = hashlib.file_digest(raw, "md5").hexdigest()
    except Exception:  # any failure to read is UNAVAILABLE, as the reader makes it
        return Verdict.UNAVAILABLE.value
    events, groups, flashes = ids["event_id"], ids["group_id"], ids["flash_id"]
    unique_events, unique_groups, unique_flashes = np.unique(events), np.unique(groups), np.unique(flashes)  # sorted
    event_parents = np.unique(ids["event_parent_group_id"])
    group_parents = np.unique(ids["group_parent_flash_id"])
    diffs = [
        scalar_event - events.size,
        scalar_group - groups.size,
        scalar_flash - flashes.size,
        events.size - unique_events.size,
        groups.size - unique_groups.size,
        flashes.size - unique_flashes.size,
        int(np.count_nonzero(~np.isin(event_parents, unique_groups))),
        int(np.count_nonzero(~np.isin(unique_groups, event_parents))),
        int(np.count_nonzero(~np.isin(group_parents, unique_flashes))),
        int(np.count_nonzero(~np.isin(unique_flashes, group_parents))),
    ]
    if all(diff == 0 for diff in diffs):
        return Verdict.SAT.value
    return Verdict.UNSAT.value if listed is not None and digest == listed else Verdict.UNKNOWN.value


class GlmRecount:
    """Recounts every file's verdict with h5py, sorted arrays and its own MD5, for the independent replication."""

    def recompute(self, source_refs: list[dict[str, Any]], contract: dict[str, Any]) -> dict[str, int]:
        listed = _listed(contract)
        counts = dict.fromkeys(_HEADLINE.values(), 0)
        for ref in source_refs:
            if ref["sha256"] not in listed:
                raise ValueError("a source file's SHA-256 is not listed in the contract")
            verdict = _recount_file(Path(ref["path"]), listed[ref["sha256"]].get("supplier_checksum"))
            counts[_HEADLINE[verdict]] += 1
        return {"expected": len(contract["extensions"]["x_units"]), **counts}


class GlmLean:
    """Turns the claim into the GLM1 line of lean/GlmMain.lean, and the program's answer into a verdict."""

    def serialize(self, claim: Mapping[str, Any]) -> str:
        counts = GlmCounts(
            **{name: int(claim["reported"][name]) for name in SCALARS},
            **{name: int(claim["recomputed"][name]) for name in COUNTS},
            first_dangling_event_parent=None,
            first_orphan_group=None,
            first_dangling_group_parent=None,
            first_unused_flash=None,
        )
        return build_lean_line(counts) + "\n"

    def parse(self, stdout: str) -> Verdict:
        return _LEAN_VERDICT[stdout.strip().splitlines()[0].strip()]  # any other answer raises, and is ERROR


class GlmFormatter:
    """Plain text only, and the same text for the same rows."""

    def derive_fields(self, evidence_rows: list[dict[str, str]]) -> dict[str, str | None]:
        verdicts = Counter(row["verdict"] for row in evidence_rows)
        result = (
            f"{verdicts['SAT']} consistent (SAT), {verdicts['UNSAT']} contradicted with a matching supplier checksum "
            f"(UNSAT), {verdicts['UNKNOWN']} contradicted without one (UNKNOWN), {verdicts['UNAVAILABLE']} unavailable."
        )
        return {
            "subject": "GOES-19 GLM-L2-LCFA files: whether the event, group and flash hierarchy of each file is closed.",
            "result": result,
            "limitation": _LIMITATION,
        }

    def regenerate_figure(self, out_path: Path, evidence_rows: list[dict[str, str]]) -> None:
        raise NotImplementedError("this lab publishes no figure, so figure_name is never set")


def synthetic_lcfa(
    *,
    event_id: Sequence[int] = (101, 102, 103),
    group_id: Sequence[int] = (11, 12),
    flash_id: Sequence[int] = (-5,),
    event_parent: Sequence[int] = (11, 11, 12),
    group_parent: Sequence[int] = (-5, -5),
    scalars: Sequence[int] | None = None,
) -> GlmFileData:
    """Return invented GLM-L2-LCFA arrays; the scalars default to the array lengths. Consistent unless changed."""
    values = (len(event_id), len(group_id), len(flash_id)) if scalars is None else scalars

    def array(items: Sequence[int]) -> np.ndarray:
        return np.array(items, dtype=np.int64)

    return GlmFileData(
        event_id=array(event_id),
        group_id=array(group_id),
        flash_id=array(flash_id),
        event_parent_group_id=array(event_parent),
        group_parent_flash_id=array(group_parent),
        event_count=values[0],
        group_count=values[1],
        flash_count=values[2],
    )


def write_lcfa(path: Path, data: GlmFileData) -> None:
    """Write data as a NetCDF-4 file with the variable names read_lcfa needs, overwriting path.

    netCDF-C writes no timestamps, so the same data gives the same bytes and SHA-256 on every run (checked).
    """
    with netCDF4.Dataset(str(path), "w", format="NETCDF4") as dataset:
        dataset.createDimension("number_of_events", data.event_id.size)
        dataset.createDimension("number_of_groups", data.group_id.size)
        dataset.createDimension("number_of_flashes", data.flash_id.size)
        arrays = {
            "event_id": ("number_of_events", data.event_id),
            "group_id": ("number_of_groups", data.group_id),
            "flash_id": ("number_of_flashes", data.flash_id),
            "event_parent_group_id": ("number_of_events", data.event_parent_group_id),
            "group_parent_flash_id": ("number_of_groups", data.group_parent_flash_id),
        }
        for name, (dimension, values) in arrays.items():
            variable = dataset.createVariable(name, "i8", (dimension,))
            variable[...] = values
        for name, value in zip(_SCALAR_VARIABLES, (data.event_count, data.group_count, data.flash_count), strict=True):
            dataset.createVariable(name, "i4").assignValue(value)


_VALID = _checksum("valid", "c" * 32)
_DIFFERENT = _checksum("different", "d" * 32)
_MISSING = _checksum("missing", None)


def _control(name: str, data: GlmFileData, checksum: Mapping[str, Any], expected: Verdict) -> NegativeControl:
    reported, record = _observations(CONTROL_FILE, ZERO_SHA256, count_glm(data), checksum)
    return NegativeControl(name, [record], reported, expected)


CONTROLS: tuple[NegativeControl, ...] = (
    _control("wrong scalar count", synthetic_lcfa(scalars=(4, 2, 1)), _VALID, Verdict.UNSAT),
    _control("duplicate event ID", synthetic_lcfa(event_id=(101, 101, 103)), _VALID, Verdict.UNSAT),
    _control("dangling event parent", synthetic_lcfa(event_parent=(11, 11, 99)), _VALID, Verdict.UNSAT),
    _control("orphan group", synthetic_lcfa(group_id=(11, 12, 13), group_parent=(-5, -5, -5)), _VALID, Verdict.UNSAT),
    _control("dangling group parent", synthetic_lcfa(group_parent=(-5, -7)), _VALID, Verdict.UNSAT),
    _control("unused flash", synthetic_lcfa(flash_id=(-5, -6)), _VALID, Verdict.UNSAT),
    _control("contradiction without checksum", synthetic_lcfa(scalars=(4, 2, 1)), _MISSING, Verdict.UNKNOWN),
    _control("contradiction with wrong checksum", synthetic_lcfa(scalars=(4, 2, 1)), _DIFFERENT, Verdict.UNKNOWN),
    _control("consistent", synthetic_lcfa(), _VALID, Verdict.SAT),
)

_STUB_CONTRACT = build_contract([{"file": CONTROL_FILE, "sha256": ZERO_SHA256, "supplier_checksum": None}], ZERO_SHA256, total_bytes=0)


def _case(data: GlmFileData, checksum: Mapping[str, Any]) -> SyntheticCase:
    reported, record = _observations(CONTROL_FILE, ZERO_SHA256, count_glm(data), checksum)
    return SyntheticCase(_STUB_CONTRACT, reported, [record])


# The names and verdicts are those of bettong.testing.SYNTHETIC_EXPECTED, which the demo verb checks.
SYNTHETIC: dict[str, SyntheticCase] = {
    "feasible": _case(synthetic_lcfa(), _VALID),
    "infeasible": _case(synthetic_lcfa(scalars=(4, 2, 1)), _VALID),
    "empty": SyntheticCase(_STUB_CONTRACT, _unreadable(CONTROL_FILE, ZERO_SHA256, "the file is unreadable", _MISSING), []),
}

LEAN = LeanBridge(LEAN_COMMAND, LEAN_TIMEOUT, GlmLean())
ADAPTERS = Adapters(
    reader=GlmReader(),
    checker=GlmChecker(),
    independent=GlmRecount(),
    lean=LEAN,
    formatter=GlmFormatter(),
    controls=CONTROLS,
)


def _requests(repo: Path) -> list[dict[str, str]]:
    """Return one local file request per unit of the newest contract, read from the raw folder named by RAW_ENV.

    Without the variable, or without a contract, there are no requests, and fetch says so.
    """
    raw = os.environ.get(RAW_ENV)
    versions = {
        int(path.stem.rsplit("-v", 1)[1]): path
        for path in repo.glob(f"contracts/{SLUG}-contract-v*.json")
        if path.stem.rsplit("-v", 1)[1].isdigit()
    }
    if not raw or not versions:
        return []
    contract = json.loads(versions[max(versions)].read_text(encoding="utf-8"))
    return [{"source_id": SOURCE_ID, "path": str(Path(raw) / unit["file"])} for unit in contract["extensions"]["x_units"]]


def main(argv: Sequence[str] | None = None, *, repo: Path = REPO_ROOT) -> int:
    """Run the lab's command line on repo (default: this repository), and return its exit code."""
    return lab_main(
        sys.argv[1:] if argv is None else list(argv),
        slug=SLUG,
        data_env=DATA_ENV,
        repo=repo,
        adapters=ADAPTERS,
        requests=_requests(repo),
        synthetic=SYNTHETIC,
    )


if __name__ == "__main__":
    raise SystemExit(main())
