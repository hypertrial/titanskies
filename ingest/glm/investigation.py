"""Bettong 4.1 adapters for a new GLM hierarchy investigation edition.

This module does not read or modify the historical v1 ledger or contract. The
new edition must be run with a separately frozen schema-4 contract and data root.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from bettong.evidence import ClaimResult

from ingest.glm.checker import GlmCounts, count_glm
from ingest.glm.lean import build_lean_line
from ingest.glm.reader import GlmFileData, GlmReadError, read_lcfa

CLAIM = "hierarchy"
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


def _safe_name(name: Any) -> str:
    if not isinstance(name, str) or not name or name in {".", ".."} or "/" in name or "\\" in name or "\0" in name:
        raise ValueError("GLM unit filenames must be plain basenames")
    return name


def _within(path: Path, root: Path) -> bool:
    """Check physical ancestors as well as lexical paths, including missing children."""
    path, root = path.resolve(), root.resolve()
    if path.is_relative_to(root):
        return True
    for ancestor in (path, *path.parents):
        try:
            if ancestor.samefile(root):
                return True
        except OSError:
            continue
    return False


def _source_path(root: Path, name: Any) -> Path:
    name = _safe_name(name)
    root = root.resolve()
    path = (root / name).resolve()
    if not _within(path.parent, root) or not _within(root, path.parent):
        raise ValueError("GLM source resolves outside the raw root")
    return path


def _listed(contract: dict[str, Any]) -> dict[str, dict[str, Any]]:
    units = [
        *contract["extensions"]["x_units"],
        *contract["extensions"]["x_golden_units"],
        *contract["extensions"].get("x_example_units", []),
    ]
    for unit in units:
        _safe_name(unit["file"])
    result = {unit["sha256"]: unit for unit in units}
    if len(result) != len(units) or len({unit["file"] for unit in units}) != len(units):
        raise ValueError("duplicate GLM source digest or unit name")
    return result


def _checksum(path: Path, listed: str | None) -> str:
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "md5").hexdigest()
    return "missing" if listed is None else "valid" if digest == listed else "different"


class GlmReader:
    """Produce contract-declared text rows and the fixed claim/unit frame."""

    def expected_units(self, contract: dict[str, Any]) -> list[tuple[str, str]]:
        return [(CLAIM, unit["file"]) for unit in contract["extensions"]["x_units"]]

    def decode(self, raw_path: Path, contract: dict[str, Any]) -> list[dict[str, Any]]:
        unit = _listed(contract)[raw_path.name]
        checksum = _checksum(raw_path, unit["supplier_checksum"])
        try:
            data = read_lcfa(raw_path)
        except (GlmReadError, OSError, RuntimeError, IndexError):
            reported = dict.fromkeys(SCALARS, "")
            arrays = None
        else:
            counts = count_glm(data)
            reported = {name: str(getattr(counts, name)) for name in SCALARS}
            arrays = {"row_id": "arrays", **{name: str(getattr(counts, name)) for name in COUNTS}}
        reported["supplier_checksum"] = checksum
        result = [{"unit_ref": unit["file"], "table": "scalars", "ref": "scalars", "values": reported}]
        if arrays is not None:
            result.append({"unit_ref": unit["file"], "table": "arrays", "ref": "arrays", "values": arrays})
        return result


def _smtlib(diffs: dict[str, int]) -> str:
    lines = ["(set-logic QF_LIA)", *(f"(declare-const {name} Int)" for name in diffs)]
    for name, value in diffs.items():
        literal = f"(- {-value})" if value < 0 else str(value)
        lines.extend((f"(assert (= {name} {literal}))", f"(assert (= {name} 0))"))
    return "\n".join([*lines, "(check-sat)"])


class GlmChecker:
    """Decide closure, retaining UNKNOWN when provenance cannot support a contradiction."""

    def check(self, claim_id: str, unit_ref: str, rows: dict[str, list[dict[str, Any]]], contract: dict[str, Any]) -> ClaimResult:
        if claim_id != CLAIM:
            raise ValueError("unsupported GLM claim")
        scalars = rows["scalars"]
        arrays = rows["arrays"]
        if len(scalars) != 1 or len(arrays) > 1:
            raise ValueError("invalid GLM row cardinality")
        values = scalars[0]["values"]
        if not arrays or any(values[name]["value"] is None for name in SCALARS):
            return {
                "unit_ref": unit_ref,
                "claim_id": claim_id,
                "verdict": "UNAVAILABLE",
                "recomputed": dict.fromkeys(COUNTS),
                "subclaims": [{"id": "read", "verdict": "UNAVAILABLE", "detail": "required GLM values unavailable"}],
                "assumptions": [],
                "derivation": {"kind": "smtlib", "payload": ""},
                "population": {"expected": 0, "observed": 0},
            }
        record = arrays[0]["values"]
        n = {name: int(values[name]["value"]) for name in SCALARS} | {name: int(record[name]["value"]) for name in COUNTS}
        diffs = {
            "scalar_events_minus_events": n["scalar_event_count"] - n["events"],
            "scalar_groups_minus_groups": n["scalar_group_count"] - n["groups"],
            "scalar_flashes_minus_flashes": n["scalar_flash_count"] - n["flashes"],
            "duplicate_events": n["events"] - n["unique_events"],
            "duplicate_groups": n["groups"] - n["unique_groups"],
            "duplicate_flashes": n["flashes"] - n["unique_flashes"],
            **{name: n[name] for name in COUNTS[6:]},
        }
        checksum = values["supplier_checksum"]["value"]
        if checksum not in {"valid", "missing", "different"}:
            raise ValueError("invalid supplier checksum state")
        consistent = all(diff == 0 for diff in diffs.values())
        verdict = "SAT" if consistent else "UNSAT" if checksum == "valid" else "UNKNOWN"
        subclaims = [
            {"id": rule, "verdict": ("SAT" if diff == 0 else "UNSAT"), "detail": f"difference {diff}"} for rule, diff in diffs.items()
        ]
        subclaims.append(
            {
                "id": "supplier_checksum",
                "verdict": ("SAT" if checksum == "valid" else "UNKNOWN"),
                "detail": f"supplier checksum {checksum}",
            }
        )
        return {
            "unit_ref": unit_ref,
            "claim_id": claim_id,
            "verdict": verdict,
            "recomputed": {name: record[name]["value"] for name in COUNTS},
            "subclaims": subclaims,
            "assumptions": [],
            "derivation": {"kind": "smtlib", "payload": _smtlib(diffs)},
            "population": {"expected": 1, "observed": 1},
        }


def table_specs() -> list[dict[str, Any]]:
    """The schema-4 text representation, with one row per table and file."""

    def field(name: str, *, text: bool = False, missing: bool = False) -> dict[str, Any]:
        item: dict[str, Any] = {
            "id": name,
            "meaning": name.replace("_", " "),
            "missing": [""] if missing else [],
            "kind": "text" if text else "number",
        }
        if not text:
            item.update(unit="objects", whole=True)
        return item

    return [
        {
            "id": "scalars",
            "role": "reported",
            "description": "File counts and supplier checksum state.",
            "key": [],
            "fields": [*(field(name, missing=True) for name in SCALARS), field("supplier_checksum", text=True)],
        },
        {
            "id": "arrays",
            "role": "record",
            "description": "Counts of IDs and parent links.",
            "row_unit": "files",
            "key": ["row_id"],
            "fields": [field("row_id", text=True), *(field(name) for name in COUNTS)],
        },
    ]


class GlmLean:
    """Map the schema-4 reported values to the existing GLM Lean checker."""

    def serialize(self, claim: Mapping[str, Any]) -> str:
        counts = GlmCounts(
            **{name: int(claim["reported"][f"scalars.{name}"]) for name in SCALARS},
            **{name: int(claim["recomputed"][name]) for name in COUNTS},
            first_dangling_event_parent=None,
            first_orphan_group=None,
            first_dangling_group_parent=None,
            first_unused_flash=None,
        )
        return build_lean_line(counts) + "\n"

    def parse(self, stdout: str) -> Any:
        from bettong.solver import Verdict

        return {"SAT": Verdict.SAT, "UNSAT": Verdict.UNSAT}[stdout.strip().splitlines()[0].strip()]


class GlmFormatter:
    """Summarize the retained GLM closure claim without implying ground truth."""

    def derive_fields(self, evidence_rows: Any) -> dict[str, str | None]:
        from collections import Counter

        rows = list(evidence_rows)
        verdicts = Counter(row["verdict"] for row in rows)
        unchecked = sum(row["reported.scalars.supplier_checksum"] != "valid" for row in rows)
        return {
            "subject": "GOES-19 GLM-L2-LCFA file event, group and flash hierarchy closure.",
            "result": f"{verdicts['SAT']} consistent, {verdicts['UNSAT']} contradicted with verified supplier checksums, "
            f"{verdicts['UNKNOWN']} inconclusive and {verdicts['UNAVAILABLE']} unavailable. "
            f"{unchecked} files had missing or different supplier checksums.",
            "limitation": "This repeats known results. Agreement is within each file and does not establish that lightning occurred.",
        }

    def regenerate_figure(self, out_path: Path, evidence_rows: Any) -> None:
        raise NotImplementedError("this investigation publishes no figure")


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


def controls() -> tuple[Any, ...]:
    """Negative controls cover every closure rule and both checksum failures."""
    from bettong.regression import NegativeControl
    from bettong.solver import Verdict

    def make(name: str, data: GlmFileData, checksum: str, expected: Any) -> Any:
        counts = count_glm(data)
        reported = {field: str(getattr(counts, field)) for field in SCALARS} | {"supplier_checksum": checksum}
        arrays = {"row_id": "arrays", **{field: str(getattr(counts, field)) for field in COUNTS}}
        rows = {"scalars": [{"ref": "scalars", "values": reported}], "arrays": [{"ref": "arrays", "values": arrays}]}
        return NegativeControl(name, CLAIM, "control.nc", rows, expected)

    return (
        make("wrong scalar count", synthetic_lcfa(scalars=(4, 2, 1)), "valid", Verdict.UNSAT),
        make("scalar groups", synthetic_lcfa(scalars=(3, 3, 1)), "valid", Verdict.UNSAT),
        make("scalar flashes", synthetic_lcfa(scalars=(3, 2, 2)), "valid", Verdict.UNSAT),
        make("duplicate event ID", synthetic_lcfa(event_id=(101, 101, 103)), "valid", Verdict.UNSAT),
        make("duplicate group ID", synthetic_lcfa(group_id=(11, 11, 12), group_parent=(-5, -5, -5)), "valid", Verdict.UNSAT),
        make("duplicate flash ID", synthetic_lcfa(flash_id=(-5, -5)), "valid", Verdict.UNSAT),
        make("dangling event parent", synthetic_lcfa(event_id=(101, 102, 103, 104), event_parent=(11, 11, 12, 99)), "valid", Verdict.UNSAT),
        make("orphan group", synthetic_lcfa(group_id=(11, 12, 13), group_parent=(-5, -5, -5)), "valid", Verdict.UNSAT),
        make("dangling group parent", synthetic_lcfa(group_parent=(-5, -7)), "valid", Verdict.UNSAT),
        make("unused flash", synthetic_lcfa(flash_id=(-5, -6)), "valid", Verdict.UNSAT),
        make("contradiction without checksum", synthetic_lcfa(scalars=(4, 2, 1)), "missing", Verdict.UNKNOWN),
        make("contradiction with wrong checksum", synthetic_lcfa(scalars=(4, 2, 1)), "different", Verdict.UNKNOWN),
        make("consistent", synthetic_lcfa(), "valid", Verdict.SAT),
    )


REPO_ROOT = Path(__file__).resolve().parents[2]
SLUG = "glm-hierarchy"
DATA_ENV = "TITANSKIES_GLM_HIERARCHY_DATA_DIR"
RAW_ENV = "TITANSKIES_GLM_HIERARCHY_RAW_DIR"
RUN_ENV = "TITANSKIES_GLM_HIERARCHY_RUN_DIR"
SOURCE_ID = "glm-lcfa"
LEAN_COMMAND = ("lean/.lake/build/bin/titanskies_glm",)
LEAN_TIMEOUT = 60


def main(argv: Sequence[str] | None = None) -> int:
    """Run only the new schema-4 edition in separate, non-repository roots."""
    import argparse
    import json
    import os
    import sys

    from ingest.bettong_runtime import require_bettong

    require_bettong()
    from bettong.cli import lab_main
    from bettong.leanbridge import LeanBridge
    from bettong.pipeline import Adapters

    arguments = list(sys.argv[1:] if argv is None else argv)
    flags = argparse.ArgumentParser(add_help=False)
    flags.add_argument("--data-dir", default=os.environ.get(DATA_ENV))
    flags.add_argument("--contract")
    flags.add_argument("--publication-dir")
    flags.add_argument("--list")
    flags.add_argument("--out")
    given, _ = flags.parse_known_args(arguments)
    run = Path(os.environ.get(RUN_ENV) or REPO_ROOT).resolve()
    data = Path(given.data_dir).resolve() if given.data_dir else None
    old_roots = [
        REPO_ROOT,
        REPO_ROOT.parent / "titanskies-data" / "bettong" / "glm-hierarchy",
        REPO_ROOT.parent / "titanskies-data" / "bettong" / "glm-hierarchy-data",
    ]

    def check_destination(path: Path) -> None:
        if any(_within(path, root) for root in old_roots):
            raise SystemExit("keep GLM destinations outside the repository and historical GLM roots")

    # The ledger, publication and frozen contract can each follow a different
    # symlink beneath an otherwise safe run directory. Check before dispatch.
    check_destination(run)
    check_destination(run / "investigations" / SLUG / "ledger.jsonl")
    check_destination(Path(given.publication_dir) if given.publication_dir else run / "publication")
    for destination in (data, given.list, given.out):
        if destination:
            check_destination(Path(destination))
    paths = [Path(given.contract)] if given.contract else list((run / "contracts").glob(f"{SLUG}-contract-v*.json"))
    for path in paths:
        check_destination(path)
        if path.is_file():
            contract = json.loads(path.read_text(encoding="utf-8"))
            if contract.get("schema") != "bettong.contract/4":
                raise SystemExit("the new edition requires a schema-4 contract; preserve the historical investigation separately")
            _listed(contract)
            if raw := os.environ.get(RAW_ENV):
                for unit in contract["extensions"]["x_units"]:
                    _source_path(Path(raw), unit["file"])

    def requests(contract: dict[str, Any], _root: Path) -> list[dict[str, str]]:
        raw = os.environ.get(RAW_ENV)
        if not raw:
            return []
        return [{"source_id": SOURCE_ID, "path": str(_source_path(Path(raw), unit["file"]))} for unit in contract["extensions"]["x_units"]]

    adapters = Adapters(
        reader=GlmReader(),
        checker=GlmChecker(),
        lean=LeanBridge(LEAN_COMMAND, LEAN_TIMEOUT, GlmLean()),
        formatter=GlmFormatter(),
        controls=controls(),
    )
    return lab_main(arguments, slug=SLUG, data_env=DATA_ENV, repo=run, adapters=adapters, requests=requests, synthetic={})


if __name__ == "__main__":
    # Use the canonical package module so Bettong checks the same pinned checker files.
    from ingest.glm.investigation import main as entry_point

    raise SystemExit(entry_point())
