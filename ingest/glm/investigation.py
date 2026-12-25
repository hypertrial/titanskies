"""Bettong investigation of the GLM hierarchy claim (`glm/v1`): one GOES-19 GLM-L2-LCFA file is one unit.

The claim is the one `check_glm_hierarchy` decides: ten rules over 13 exact integers per file, read by `read_lcfa` and
counted by `count_glm`. The checker decides the rules with Python integers, names each broken rule in a subclaim, and
gives the same ten differences as SMT-LIB for Z3 to decide again. A contradiction is UNSAT only with a supplier checksum
that equals the file's MD5; without one it is UNKNOWN, and its payload still encodes it.

Values are rationals, as Bettong requires, so the MD5 is one value: "1" when it equals the listed checksum, invalid when
it differs, missing when none is listed. The contract is data: frozen in the run folder, and copied to shared/.

Needs both extras: `research` (h5py) and `verification` (bettong). Run from the repository root, because the Lean command
is relative to it:
    python -m ingest.glm.investigation <verb> ...
TITANSKIES_GLM_HIERARCHY_RUN_DIR names the run folder (contract, ledger, publication), which must be outside this
repository, TITANSKIES_GLM_HIERARCHY_DATA_DIR the data root, also outside, and TITANSKIES_GLM_HIERARCHY_RAW_DIR the raw files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import h5py
import numpy as np
from bettong.cli import lab_main
from bettong.evidence import ClaimResult
from bettong.leanbridge import LeanBridge
from bettong.pipeline import Adapters
from bettong.regression import NegativeControl
from bettong.solver import Verdict

from ingest.glm.checker import GlmCounts, count_glm
from ingest.glm.lean import build_lean_line
from ingest.glm.reader import GlmFileData, GlmReadError, read_lcfa

REPO_ROOT = Path(__file__).resolve().parents[2]
SLUG = "glm-hierarchy"
CLAIM = "hierarchy"
DATA_ENV = "TITANSKIES_GLM_HIERARCHY_DATA_DIR"
RAW_ENV = "TITANSKIES_GLM_HIERARCHY_RAW_DIR"
RUN_ENV = "TITANSKIES_GLM_HIERARCHY_RUN_DIR"
SOURCE_ID = "glm-lcfa"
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
_ID_VARIABLES = ("event_id", "group_id", "flash_id", "event_parent_group_id", "group_parent_flash_id")
_SCALAR_VARIABLES = ("event_count", "group_count", "flash_count")
_HEADLINE = {"SAT": "compatible", "UNSAT": "contradictory", "UNKNOWN": "inconclusive", "UNAVAILABLE": "unavailable"}
_LEAN_VERDICT = {"SAT": Verdict.SAT, "UNSAT": Verdict.UNSAT}
_MISSING_MARK = "missing required GLM variables: "  # read_lcfa's message, before the names
_LIMITATION = (
    "This repeats results already known for files examined before. Agreement is internal to each file: its IDs, parent "
    "references and counts agree with each other. It does not show that any lightning occurred. All 13 counts come from "
    "the lab's own count_glm; the independent recount confirms the verdict totals, not each published count."
)
ZERO_SHA256 = "0" * 64
CONTROL_FILE = "control.nc"


def _listed(contract: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    """Return the contract's files by SHA-256: the units, then the golden file."""
    extensions = contract["extensions"]
    return {unit["sha256"]: unit for unit in [*extensions["x_units"], *extensions["x_golden_units"]]}


def _count(number: int) -> dict[str, Any]:
    text = str(number)
    return {"raw": text, "value": text, "status": "ok", "reason": ""}


def _checksum(state: str, listed: str | None) -> dict[str, Any]:
    """Return the MD5 as one value: "1" when valid; invalid when different; missing when none is listed."""
    if state == "valid":
        return {"raw": listed, "value": "1", "status": "ok", "reason": ""}
    status, reason = (
        ("invalid", "file MD5 differs from the supplier checksum")
        if state == "different"
        else ("missing", "no supplier checksum is listed")
    )
    return {"raw": listed, "value": None, "status": status, "reason": f"{reason}, so a contradiction cannot be verified"}


def _observations(
    unit_ref: str, sha256: str, checksum: dict[str, Any], counts: GlmCounts | None = None, reason: str = ""
) -> list[dict[str, Any]]:
    """Return a file's observations: the reported scalars and checksum, then the one record if it was read.

    A file that was not read has every scalar missing, with the reason, and no record.
    """

    def item(kind: str, ref: str, values: dict[str, Any]) -> dict[str, Any]:
        return {
            "unit_ref": unit_ref,
            "claim_id": CLAIM,
            "kind": kind,
            "source_sha256": sha256,
            "ref": ref,
            "values": values,
        }

    if counts is None:
        missing = {name: {"raw": None, "value": None, "status": "missing", "reason": reason} for name in SCALARS}
        return [item("reported", "scalars", {**missing, "supplier_checksum": checksum})]
    scalars = {name: _count(getattr(counts, name)) for name in SCALARS}
    arrays = {name: _count(getattr(counts, name)) for name in COUNTS}
    return [item("reported", "scalars", {**scalars, "supplier_checksum": checksum}), item("record", "arrays", arrays)]


def _reason(error: Exception) -> str:
    """Return the error type, and the names of the missing variables when that is the cause. Never a path."""
    text = str(error)
    return type(error).__name__ + (f": {text.split(_MISSING_MARK, 1)[1]}" if _MISSING_MARK in text else "")


class GlmReader:
    """Reads one file, found by its SHA-256 in the contract: its counts from read_lcfa and count_glm, and its MD5."""

    def expected_units(self, contract: dict[str, Any]) -> list[str]:
        return [unit["file"] for unit in contract["extensions"]["x_units"]]

    def decode(self, raw_path: Path, contract: dict[str, Any]) -> list[dict[str, Any]]:
        sha256 = raw_path.name  # the store names each file by its SHA-256
        unit = _listed(contract)[sha256]
        listed = unit["supplier_checksum"]
        with raw_path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "md5").hexdigest()
        state = "missing" if listed is None else "valid" if digest == listed else "different"
        checksum = _checksum(state, listed)
        try:
            data = read_lcfa(raw_path)
        except (GlmReadError, OSError, RuntimeError, IndexError) as error:  # unreadable or empty: UNAVAILABLE, with the reason
            return _observations(unit["file"], sha256, checksum, reason=_reason(error))
        return _observations(unit["file"], sha256, checksum, count_glm(data))


def _smtlib(diffs: Mapping[str, int]) -> str:
    """Return the ten differences as SMT-LIB, each equal to its value and to zero, as check_glm_hierarchy asserts."""
    lines = ["(set-logic QF_LIA)", *(f"(declare-const {name} Int)" for name in diffs)]
    for name, value in diffs.items():
        literal = f"(- {-value})" if value < 0 else str(value)
        lines += [f"(assert (= {name} {literal}))", f"(assert (= {name} 0))"]
    return "\n".join([*lines, "(check-sat)"])


class GlmChecker:
    """Decides the ten rules of check_glm_hierarchy from exact integers, and names each rule in a subclaim.

    A file with no record is UNAVAILABLE, with its reason. Otherwise the verdict is SAT when every rule holds,
    UNSAT when one fails and the checksum is valid, and UNKNOWN when one fails and it is not.
    """

    def check(self, observations: list[dict[str, Any]], reported: dict[str, Any], contract: dict[str, Any]) -> ClaimResult:
        values = reported["values"]
        reported_values = {name: values[name]["value"] for name in (*SCALARS, "supplier_checksum")}
        if not observations:  # decode gave no record: the file was not read, and its reason is on the scalars
            return {
                "unit_ref": reported["unit_ref"],
                "claim_id": reported["claim_id"],
                "verdict": Verdict.UNAVAILABLE.value,
                "reported": reported_values,
                "recomputed": dict.fromkeys(COUNTS),
                "subclaims": [{"id": "read", "verdict": Verdict.UNAVAILABLE.value, "detail": values[SCALARS[0]]["reason"]}],
                "assumptions": [],
                "tolerances_applied": [],
                "derivation": {"kind": "smtlib", "payload": ""},
                "population": {"expected": 0, "observed": 0},
            }
        (only,) = observations  # two records fail here, as malformed input should
        record = only["values"]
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
        consistent = all(diff == 0 for diff in diffs.values())
        verdict = Verdict.SAT if consistent else Verdict.UNSAT if valid else Verdict.UNKNOWN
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
            "reported": reported_values,
            "recomputed": {name: record[name]["value"] for name in COUNTS},
            "subclaims": subclaims,
            "assumptions": [],
            "tolerances_applied": [],
            "derivation": {"kind": "smtlib", "payload": _smtlib(diffs)},
            "population": {"expected": 1, "observed": 1},
        }


def _recount_file(path: Path, listed: str | None) -> str:
    """Return one file's verdict, counted with h5py and sorted arrays. It shares no code with the reader or checker."""
    try:
        with h5py.File(path, "r") as handle:
            ids = {name: np.asarray(handle[name][...]).astype(np.int64) for name in _ID_VARIABLES}
            scalar_event, scalar_group, scalar_flash = (int(np.asarray(handle[name][()]).reshape(-1)[0]) for name in _SCALAR_VARIABLES)
        with path.open("rb") as raw:
            digest = hashlib.file_digest(raw, "md5").hexdigest()
    except (OSError, RuntimeError, KeyError, IndexError):  # damaged, a missing variable (KeyError), an empty one (IndexError)
        return Verdict.UNAVAILABLE.value
    events, groups, flashes = ids["event_id"], ids["group_id"], ids["flash_id"]
    unique_events, unique_groups, unique_flashes = np.unique(events), np.unique(groups), np.unique(flashes)
    event_parents, group_parents = np.unique(ids["event_parent_group_id"]), np.unique(ids["group_parent_flash_id"])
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
    """Recounts every file's verdict for the independent replication."""

    def recompute(self, source_refs: list[dict[str, Any]], contract: dict[str, Any]) -> dict[str, int]:
        listed = _listed(contract)
        counts = dict.fromkeys(_HEADLINE.values(), 0)
        for ref in source_refs:
            verdict = _recount_file(Path(ref["path"]), listed[ref["sha256"]]["supplier_checksum"])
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
        return _LEAN_VERDICT[stdout.strip().splitlines()[0].strip()]  # any other answer, such as error, raises: ERROR


class GlmFormatter:
    """Plain text only, and the same text for the same rows."""

    def derive_fields(self, evidence_rows: list[dict[str, str]]) -> dict[str, str | None]:
        verdicts = Counter(row["verdict"] for row in evidence_rows)
        unchecked = sum(row["reported.supplier_checksum"] != "1" for row in evidence_rows)
        result = (
            f"{verdicts['SAT']} consistent (SAT), {verdicts['UNSAT']} contradicted with a matching supplier checksum "
            f"(UNSAT), {verdicts['UNKNOWN']} contradicted without one (UNKNOWN), {verdicts['UNAVAILABLE']} unavailable. "
            f"Of all files, {unchecked} had no listed supplier checksum or a different MD5."
        )
        return {
            "subject": "GOES-19 GLM-L2-LCFA files: whether the event, group and flash hierarchy of each file is closed.",
            "result": result,
            "limitation": _LIMITATION,
        }

    def regenerate_figure(self, out_path: Path, evidence_rows: list[dict[str, str]]) -> None:
        raise NotImplementedError("this lab publishes no figure, so figure_name is never set")


def synthetic_lcfa(
    event_id: Sequence[int] = (101, 102, 103),
    group_id: Sequence[int] = (11, 12),
    flash_id: Sequence[int] = (-5,),
    event_parent: Sequence[int] = (11, 11, 12),
    group_parent: Sequence[int] = (-5, -5),
    scalars: Sequence[int] | None = None,
) -> GlmFileData:
    """Return invented LCFA arrays. The scalars default to the array lengths, so the file is consistent unless changed."""
    e, g, f, ep, gp = (np.array(items, dtype=np.int64) for items in (event_id, group_id, flash_id, event_parent, group_parent))
    s = scalars or (len(event_id), len(group_id), len(flash_id))
    return GlmFileData(
        event_id=e,
        group_id=g,
        flash_id=f,
        event_parent_group_id=ep,
        group_parent_flash_id=gp,
        event_count=s[0],
        group_count=s[1],
        flash_count=s[2],
    )


_VALID = _checksum("valid", "c" * 32)
_DIFFERENT = _checksum("different", "d" * 32)
_MISSING = _checksum("missing", None)


def _control(name: str, data: GlmFileData, checksum: dict[str, Any], expected: Verdict) -> NegativeControl:
    reported, record = _observations(CONTROL_FILE, ZERO_SHA256, checksum, count_glm(data))
    return NegativeControl(name, [record], reported, expected)


CONTROLS: tuple[NegativeControl, ...] = (
    _control("wrong scalar count", synthetic_lcfa(scalars=(4, 2, 1)), _VALID, Verdict.UNSAT),
    _control("scalar groups", synthetic_lcfa(scalars=(3, 3, 1)), _VALID, Verdict.UNSAT),
    _control("scalar flashes", synthetic_lcfa(scalars=(3, 2, 2)), _VALID, Verdict.UNSAT),
    _control("duplicate event ID", synthetic_lcfa(event_id=(101, 101, 103)), _VALID, Verdict.UNSAT),
    _control("duplicate group ID", synthetic_lcfa(group_id=(11, 11, 12), group_parent=(-5, -5, -5)), _VALID, Verdict.UNSAT),
    _control("duplicate flash ID", synthetic_lcfa(flash_id=(-5, -5)), _VALID, Verdict.UNSAT),
    _control(
        "dangling event parent",
        synthetic_lcfa(event_id=(101, 102, 103, 104), event_parent=(11, 11, 12, 99)),
        _VALID,
        Verdict.UNSAT,
    ),
    _control("orphan group", synthetic_lcfa(group_id=(11, 12, 13), group_parent=(-5, -5, -5)), _VALID, Verdict.UNSAT),
    _control("dangling group parent", synthetic_lcfa(group_parent=(-5, -7)), _VALID, Verdict.UNSAT),
    _control("unused flash", synthetic_lcfa(flash_id=(-5, -6)), _VALID, Verdict.UNSAT),
    _control("contradiction without checksum", synthetic_lcfa(scalars=(4, 2, 1)), _MISSING, Verdict.UNKNOWN),
    _control("contradiction with wrong checksum", synthetic_lcfa(scalars=(4, 2, 1)), _DIFFERENT, Verdict.UNKNOWN),
    _control("consistent", synthetic_lcfa(), _VALID, Verdict.SAT),
)

LEAN = LeanBridge(LEAN_COMMAND, LEAN_TIMEOUT, GlmLean())
ADAPTERS = Adapters(
    reader=GlmReader(),
    checker=GlmChecker(),
    independent=GlmRecount(),
    lean=LEAN,
    formatter=GlmFormatter(),
    controls=CONTROLS,
)


def _in_repo(path: Path) -> bool:
    """Return True when path is the repository or inside it. samefile, not text, because macOS paths ignore case."""
    return any(p.exists() and p.samefile(REPO_ROOT) for p in (path, *path.parents))


def _requests(run: Path, chosen: str | None) -> list[dict[str, str]]:
    """Return one local file request per unit of the chosen contract, or of the newest, which is Bettong's own default.

    The raw folder is RAW_ENV. Without it or a contract there are no requests, and fetch reports that.
    """
    listed = [Path(chosen)] if chosen else (run / "contracts").glob(f"{SLUG}-contract-v*.json")
    contracts = [path for path in listed if path.is_file()]  # Bettong reports a missing one
    raw = os.environ.get(RAW_ENV)
    if not raw or not contracts:
        return []
    contract = max((json.loads(path.read_text(encoding="utf-8")) for path in contracts), key=lambda loaded: loaded["version"])
    return [{"source_id": SOURCE_ID, "path": str(Path(raw) / unit["file"])} for unit in contract["extensions"]["x_units"]]


def main(argv: Sequence[str] | None = None) -> int:
    """Run the lab's command line on the run folder that RUN_ENV names, and return its exit code.

    The run folder and the data root, from DATA_ENV or --data-dir, must be outside this public repository.
    """
    arguments = sys.argv[1:] if argv is None else list(argv)
    flags = argparse.ArgumentParser(add_help=False)  # reads shortened flags too, as Bettong's own parser does
    flags.add_argument("--data-dir", default=os.environ.get(DATA_ENV))
    flags.add_argument("--contract")
    given, _ = flags.parse_known_args(arguments)
    run = Path(os.environ.get(RUN_ENV) or REPO_ROOT).resolve()
    if _in_repo(run) or (given.data_dir and _in_repo(Path(given.data_dir).resolve())):
        raise SystemExit(f"keep the run folder ({RUN_ENV}) and the data root outside this repository")
    requests = _requests(run, given.contract)
    # synthetic={}: no Bettong synthetic cases fit this lab, so demo refuses with synthetic_mismatch (exit 2).
    return lab_main(arguments, slug=SLUG, data_env=DATA_ENV, repo=run, adapters=ADAPTERS, requests=requests, synthetic={})


if __name__ == "__main__":
    raise SystemExit(main())
