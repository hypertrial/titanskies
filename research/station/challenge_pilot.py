"""Replay pinned input captures and audit prospective discrimination, without outcomes."""

import argparse
import hashlib
import json
from pathlib import Path

from . import decision_pilot
from .sigma_blind import canonical

PROTOCOL = Path(__file__).resolve().parents[2] / "docs/research/source412/prospective-challenge.md"
MODELS = ("named_primary", "donor_primary")


def audit(report: dict) -> dict:
    """Bound paired score differences, retaining unresolved keys in a wider bound."""
    counts = report["counts"]
    paired = counts.get("paired", 0)
    unresolved = counts.get("singleton", 0) + counts.get("incomplete_or_conflict", 0)
    vectors = report["paired"]
    if paired != len(vectors) or paired <= 0:
        raise ValueError("empty or inconsistent paired inventory")
    keys = [(r["stamp"], r["sid"]) for r in vectors]
    if len(set(keys)) != paired:
        raise ValueError("duplicate station-minute")
    comparisons = {}
    for i, name in enumerate(MODELS, 1):
        difference = sum(r["values"][0] != r["values"][i] for r in vectors)
        if counts.get(name, 0) != difference:
            raise ValueError("disagreement count mismatch")
        comparisons[name] = {
            "paired_disagreements": difference,
            "paired_denominator": paired,
            "paired_ceiling_below_10_points": difference * 10 < paired,
            "full_enumerated_max_differences": difference + unresolved,
            "full_enumerated_denominator": paired + unresolved,
        }
    return {
        "paired": paired,
        "unresolved": unresolved,
        "comparisons": comparisons,
        "nominal_stations": report["eligible_stations"],
        "nominal_header_families": len(report["eligible_header_families"]),
        "nominal_weeks": report["eligible_weeks"],
        "power_estimated": False,
        "confirmatory_admission": False,
        "admission_reason": (
            "Input replay cannot establish cutoff, timestamp trust, custody, independence, ancestry, power or a complete cohort."
        ),
    }


def run(captures: list[tuple[str, str, str]], output: Path) -> None:
    # decision_pilot creates its own output exclusively and replays all pinned inputs.
    output.mkdir(parents=True, exist_ok=False)
    decision_pilot.run(captures, output / "pooled")
    source = (output / "pooled" / "report.json").read_bytes()
    results = audit(json.loads(source))
    results.update(
        {
            "format": "source412-challenge-input-audit-v1",
            "pooled_report_sha256": hashlib.sha256(source).hexdigest(),
            "protocol_sha256": hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
            "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "outcomes_accessed": False,
        }
    )
    (output / "audit.json").write_bytes(canonical(results))
    print(json.dumps(results, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", nargs=3, action="append", required=True, metavar=("SEALED", "PIN", "RAW"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.capture, args.output)


if __name__ == "__main__":
    main()
