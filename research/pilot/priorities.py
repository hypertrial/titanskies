"""Documented decision scores, separate from the scientific classification."""

from typing import Any

from .engine import signal
from .sampling import TARGETS

# Prior assessment of scientific reach and cost. These cannot establish realized impact.
REACH = {
    "winds": (5, "Vectors feed numerical weather prediction. Summary use remains unknown."),
    "imagery": (5, "Radiometric conversion supports multiple downstream retrievals."),
    "landsat": (4, "Quality filters determine which land observations remain usable."),
    "lightning": (5, "Flash products support storm monitoring."),
    "fire": (4, "Fire power summaries may inform interpretation. Individual pixel effects remain unproven."),
    "clouds": (4, "Cloud screening influences other environmental retrievals."),
    "imerg": (5, "Temporal rainfall totals support hydrology."),
    "viirs": (5, "Fire records support monitoring across multiple platforms."),
}
FEASIBILITY = {"winds": 5, "imagery": 3, "landsat": 3, "lightning": 3, "fire": 5, "clouds": 4, "imerg": 2, "viirs": 3}
PRIMARY = {
    "imerg": "imerg.monthly_diagnostic",
    "viirs": "viirs.mask_records",
    "landsat": "landsat.pixel.preserved",
    "winds": "winds.vector_count",
    "clouds": "cloud.total",
    "imagery": "imagery.transform",
    "fire": "fire_power_zero_minimum",
    "lightning": "event_parent_link",
}


def compared(record: dict) -> bool:
    return (
        record["state"] == "done"
        and record["phase"] != "expansion"
        and any(
            c["rule"] == PRIMARY.get(record["product"])
            and c.get("agreement")
            and c["status"] in ("consistent", "exploratory", "contradiction")
            for c in record["checks"]
        )
    )


def assess(records: list[dict[str, Any]]) -> dict[str, Any]:
    result = {}
    for product, target in TARGETS.items():
        rows = [r for r in records if r["product"] == product and r["state"] == "done" and r["phase"] != "expansion"]
        usable = [r for r in rows if compared(r)]
        if len(rows) < 0.8 * target or not usable:
            continue
        hits = {
            phase: {c["rule"] for r in rows if r["phase"] == phase for c in r["checks"] if signal(c)} for phase in ("screen", "holdout")
        }
        replicated = sorted(hits["screen"] & hits["holdout"])
        proofs = sum(any(c["status"] == "contradiction" for c in r["checks"]) for r in rows)
        independent = sum(all(c["agreement"] for c in r["checks"]) for r in usable)
        reach, why = REACH[product]

        def score(n: int, text: str) -> dict[str, Any]:
            return dict(score=n, reason=text)

        impact = score(0, "No verified downstream change.")
        if proofs:
            impact = (
                score(2, "Individual quality flags conflict. Effects on downstream decisions remain unverified.")
                if product == "landsat"
                else score(1, "Summary conflict only.")
            )
        result[product] = dict(
            impact=impact,
            verification=score(
                5 if proofs else 4 if independent >= 0.8 * target else 2,
                f"{len(usable)}/{len(rows)} processed units had a comparable primary result. "
                f"Readers agreed on all checks for {independent} of those. {proofs} units had a conditional contradiction.",
            ),
            reproducibility=score(
                4 if replicated else 1 if hits["screen"] else 0,
                "Repeated screening signals in withheld blocks: " + (", ".join(replicated) or "none") + ".",
            ),
            reach=score(reach, why),
            feasibility=score(FEASIBILITY[product], f"{len(rows)} units completed. Cost rating reflects cadence, access and source size."),
        )
    return result
