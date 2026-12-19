"""GOES-19 GLM-L2-LCFA event/group/flash hierarchy consistency check.

Promoted claim (pinned by Dec 2026 pre-flight on real operational files,
see ``shared/glm-contract-v1.json``): in one 20-second LCFA file the scalar
``event_count``/``group_count``/``flash_count`` equal the ID array lengths,
all three ID arrays are unique, every event's parent group is a group in
the same file, every group is some event's parent, every group's parent
flash is in the same file, and every flash is some group's parent. Files
are closed under grouping. Energies are packed integers at per-variable
scales whose plain sums disagree at quantization level, so they never
enter a verdict.

Provenance gate mirrors Landsat: UNSAT requires a supplier checksum field
(accepted keys in :data:`ingest.landsat.checker.SUPPLIER_CHECKSUM_KEYS`;
for NOAA S3 downloads the distributor-published object ETag qualifies).
Without one a contradiction is UNKNOWN while the SMT-LIB still encodes it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import z3

from ingest.glm.reader import GlmFileData
from ingest.landsat.checker import SUPPLIER_CHECKSUM_KEYS, has_supplier_checksum
from ingest.verification.core import ERROR, SAT, TIMEOUT, UNKNOWN, UNSAT, run_solver

__all__ = [
    "ERROR",
    "SAT",
    "TIMEOUT",
    "UNKNOWN",
    "UNSAT",
    "GlmCounts",
    "GlmResult",
    "check_glm_hierarchy",
    "count_glm",
]


@dataclass(frozen=True)
class GlmCounts:
    events: int
    groups: int
    flashes: int
    scalar_event_count: int
    scalar_group_count: int
    scalar_flash_count: int
    unique_events: int
    unique_groups: int
    unique_flashes: int
    dangling_event_parents: int
    orphan_groups: int
    dangling_group_parents: int
    unused_flashes: int
    first_dangling_event_parent: int | None
    first_orphan_group: int | None
    first_dangling_group_parent: int | None
    first_unused_flash: int | None

    @property
    def violations(self) -> int:
        return (
            abs(self.scalar_event_count - self.events)
            + abs(self.scalar_group_count - self.groups)
            + abs(self.scalar_flash_count - self.flashes)
            + (self.events - self.unique_events)
            + (self.groups - self.unique_groups)
            + (self.flashes - self.unique_flashes)
            + self.dangling_event_parents
            + self.orphan_groups
            + self.dangling_group_parents
            + self.unused_flashes
        )


def _first(values: set[int]) -> int | None:
    return min(values) if values else None


def count_glm(data: GlmFileData) -> GlmCounts:
    """Compute the exact hierarchy counts for one LCFA file's arrays."""
    group_ids = data.group_id
    flash_ids = data.flash_id
    group_set = set(group_ids.tolist())
    flash_set = set(flash_ids.tolist())
    event_parents = data.event_parent_group_id
    group_parents = data.group_parent_flash_id
    parent_group_set = set(event_parents.tolist())
    parent_flash_set = set(group_parents.tolist())
    return GlmCounts(
        events=int(data.event_id.size),
        groups=int(group_ids.size),
        flashes=int(flash_ids.size),
        scalar_event_count=int(data.event_count),
        scalar_group_count=int(data.group_count),
        scalar_flash_count=int(data.flash_count),
        unique_events=int(len(set(data.event_id.tolist()))),
        unique_groups=int(len(group_set)),
        unique_flashes=int(len(flash_set)),
        dangling_event_parents=int(len(parent_group_set - group_set)),
        orphan_groups=int(len(group_set - parent_group_set)),
        dangling_group_parents=int(len(parent_flash_set - flash_set)),
        unused_flashes=int(len(flash_set - parent_flash_set)),
        first_dangling_event_parent=_first(parent_group_set - group_set),
        first_orphan_group=_first(group_set - parent_group_set),
        first_dangling_group_parent=_first(parent_flash_set - flash_set),
        first_unused_flash=_first(flash_set - parent_flash_set),
    )


@dataclass(frozen=True)
class GlmResult:
    status: str
    detail: str
    counts: GlmCounts
    smtlib: str
    solver_name: str | None
    solver_version: str | None
    provenance_verified: bool


def check_glm_hierarchy(
    counts: GlmCounts,
    provenance: Mapping[str, Any] | None = None,
    *,
    timeout_ms: int = 10000,
) -> GlmResult:
    """Decide the hierarchy claim from exact counts (see module docstring)."""
    verified = has_supplier_checksum(provenance)
    solver = z3.Solver()
    terms: list[tuple[str, int]] = [
        ("scalar_events_minus_events", counts.scalar_event_count - counts.events),
        ("scalar_groups_minus_groups", counts.scalar_group_count - counts.groups),
        ("scalar_flashes_minus_flashes", counts.scalar_flash_count - counts.flashes),
        ("duplicate_events", counts.events - counts.unique_events),
        ("duplicate_groups", counts.groups - counts.unique_groups),
        ("duplicate_flashes", counts.flashes - counts.unique_flashes),
        ("dangling_event_parents", counts.dangling_event_parents),
        ("orphan_groups", counts.orphan_groups),
        ("dangling_group_parents", counts.dangling_group_parents),
        ("unused_flashes", counts.unused_flashes),
    ]
    for name, value in terms:
        variable = z3.Int(name)
        solver.add(variable == value)
        solver.add(variable == 0)
    smtlib = solver.to_smt2()
    status, detail = run_solver(solver, timeout_ms)
    version = z3.get_version_string()
    if status == UNSAT and not verified:
        return GlmResult(
            status=UNKNOWN,
            detail=(
                "hierarchy contradiction, but the provenance gate blocks a verified "
                "contradiction: no supplier checksum field (accepted keys: "
                f"{', '.join(SUPPLIER_CHECKSUM_KEYS)}) was supplied"
            ),
            counts=counts,
            smtlib=smtlib,
            solver_name="z3",
            solver_version=version,
            provenance_verified=False,
        )
    return GlmResult(
        status=status,
        detail=detail,
        counts=counts,
        smtlib=smtlib,
        solver_name="z3",
        solver_version=version,
        provenance_verified=verified,
    )
