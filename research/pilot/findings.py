"""Human-readable, observation-level findings. Always separate targeted expansion."""

from collections import Counter
from pathlib import Path
from textwrap import wrap

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages


def findings(records: list[dict]) -> list[str]:
    def checks(rule: str) -> list[dict]:
        return [c for r in records if r["state"] == "done" for c in r["checks"] if c["rule"] == rule and c.get("agreement")]

    lines = []
    winds = [
        c
        for c in checks("winds.vector_count")
        if c["status"] in ("consistent", "exploratory") and c.get("reported") is not None and "total_records" in c.get("details", {})
    ]
    if winds:
        excess = [c["reported"] - c["details"]["total_records"] for c in winds if c["reported"] > c["details"]["total_records"]]
        lines.append(
            f"Winds. In {len(excess):,} of {len(winds):,} files the reported layer total exceeded all stored vectors. "
            "Earlier processing may count vectors discarded before publication."
        )
    fire = checks("fire_power_zero_minimum")
    if fire:
        n = sum(c["status"] == "contradiction" for c in fire)
        m = sum(c["status"] in ("contradiction", "consistent") for c in fire)
        if m:
            lines.append(
                f"Fire. {n:,} of {m:,} comparable scans reported zero despite a positive power grid. "
                f"{len(fire) - m:,} others were inconclusive. The stricter guide excludes zero."
            )
        else:
            lines.append(f"Fire. No scans were comparable among {len(fire):,} agreed checks.")
    dates = timing(records)
    if dates:
        from datetime import datetime

        from research.protocol import CUTS

        parts = []
        for after in (False, True):
            cases = [result for name, day, result in dates if (datetime.fromisoformat(day) >= CUTS[name[:3]]) == after]
            if cases:
                parts.append(f"{cases.count('contradiction')} of {len(cases)} {'after' if after else 'before'}")
        lines.append(
            "Zero minima by scan start: " + ", ".join(parts) + " the scheduled May 21 cutoffs. Timing alone cannot establish cause."
        )
    images = [c for c in checks("imagery.transform") if c["status"] in ("consistent", "exploratory")]
    if images:
        pixels = sum(c.get("details", {}).get("empirical_interval_pixels", 0) for c in images)
        outside = sum(c.get("details", {}).get("outside_empirical_interval", 0) for c in images)
        if pixels:
            lines.append(
                f"Imagery. {outside:,} of {pixels:,} interior pixels fell outside the modeled packing intervals. "
                "This tests conversion only."
            )
    links = [c for c in checks("event_parent_link") + checks("group_parent_link") if c["status"] in ("consistent", "exploratory")]
    if links:
        lines.append(
            f"Lightning. {sum(c['status'] == 'exploratory' for c in links)} of {len(links)} link checks flagged missing parents "
            "or childless groups or flashes. Energy and timing diagnostics remain preliminary."
        )
    classes = [
        c
        for r in records
        if r.get("state") == "done"
        for c in r.get("checks", [])
        if c.get("rule", "").startswith("cloud.count.") and c.get("agreement") and c["status"] in ("consistent", "exploratory")
    ]
    if classes:
        pixels = sum(c.get("calculated") or 0 for c in classes)
        lines.append(
            f"Clouds. {sum(c['status'] == 'consistent' for c in classes)} of {len(classes)} category totals matched across "
            f"{pixels:,} classified pixels."
        )
    for label, rule in (
        ("Landsat", "landsat.pixel.preserved"),
        ("IMERG", "imerg.monthly_diagnostic"),
        ("VIIRS", "viirs.mask_records"),
    ):
        compared = [c for c in checks(rule) if c["status"] in ("consistent", "exploratory", "contradiction")]
        if compared:
            counts = Counter(c["status"] for c in compared)
            lines.append(
                f"{label}. {len(compared):,} comparable checks, including {counts['contradiction']:,} contradictions and "
                f"{counts['exploratory']:,} exploratory results."
            )
    return lines


def pages(directory: Path, records: list[dict], summary: dict, labels: dict, ranked: list, unranked: str) -> None:
    core = [r for r in records if r.get("phase") != "expansion"]
    extra = [r for r in records if r.get("phase") == "expansion"]

    def page(pdf: PdfPages, title: str, sections: list[tuple[str, list[str]]]) -> None:
        fig = plt.figure(figsize=(8.5, 11))
        y = 0.0

        def new_page() -> None:
            nonlocal fig, y
            if y:
                fig.text(0.08, 0.03, "Preliminary investigation   /   " + str(summary.get("policy", ""))[:16], size=8, color="#42556b")
                pdf.savefig(fig)
                plt.close(fig)
                fig = plt.figure(figsize=(8.5, 11))
            fig.text(0.08, 0.94, "TITANSKIES    /    LOCAL RESEARCH", fontsize=9, color="#126661", weight="bold")
            fig.text(0.08, 0.895, title, fontsize=19, weight="bold", color="#132f47")
            y = 0.855

        new_page()
        for name, body in sections:
            if y < 0.11:
                new_page()
            fig.text(0.08, y, name, fontsize=12, weight="bold", color="#126661")
            y -= 0.025
            for line in body:
                for part in wrap(line, 94):
                    if y < 0.07:
                        new_page()
                    fig.text(0.08, y, part, fontsize=9.5, color="#132f47")
                    y -= 0.017
                y -= 0.006
            y -= 0.009
        fig.text(0.08, 0.03, "Preliminary investigation   /   " + str(summary.get("policy", ""))[:16], size=8, color="#42556b")
        pdf.savefig(fig)
        plt.close(fig)

    complete = summary.get("complete")
    state = "Complete" if complete else "Partial"
    counts = Counter(r.get("state") for r in core)
    problem = [
        f"{labels[p]} ({summary['targets'][p]})"
        for p in labels
        if p in summary.get("targets", {}) and not any(r.get("product") == p and r.get("state") == "done" for r in core)
    ]
    overview = [
        f"{counts['done']:,} core observations processed. {counts['quarantined']} identity mismatches excluded. "
        f"{sum(r.get('state') == 'done' for r in extra)} additional follow-up observations analyzed separately."
    ]
    if problem:
        overview.append("No real-data results yet for " + ", ".join(problem) + ".")
    ranking = [f"{labels[p]} {score:.2f}/5" for p, score, _ in ranked]
    with PdfPages(directory / "Executive-Summary.pdf") as pdf:
        page(
            pdf,
            "Satellite Verification Pilot",
            [
                (state + " Study", overview),
                ("Core Findings", findings(core)),
                (
                    "Research Priorities",
                    [
                        ", ".join(ranking) or "Unranked",
                        "No downstream forecast error, sensor failure or software defect has been established.",
                    ],
                ),
            ],
        )
    with PdfPages(directory / "Technical-Report.pdf") as pdf:
        coverage = []
        for p, label in labels.items():
            if p not in summary.get("targets", {}):
                continue
            statuses = Counter(r.get("state") for r in core if r.get("product") == p)
            coverage.append(
                f"{label}. {statuses['done']} of {summary['targets'][p]} processed, {statuses['quarantined']} quarantined, "
                f"{statuses['blocked']} blocked and {statuses['failed']} failed."
            )
        page(
            pdf,
            "Coverage and Methods",
            [
                ("Core Observations", coverage),
                (
                    "Interpretation",
                    [
                        "Observations are files, paired inputs, triplets or a regional month. Nearby scans are correlated. "
                        "Rates describe these samples only. Blocked inputs, missing data and quarantine are separate outcomes.",
                        "Winds use stored quality-zero vectors. Layer endpoints and unpublished filtering affect reconstruction. "
                        "Lightning uses the central file and treats neighbor matches as diagnostics. Cloud classes exclude fill.",
                        "Imagery uses matching band and grid, nearest rounding, coefficient uncertainty and interior codes. "
                        "The sample covers 17 and 20 UTC only. It does not establish nighttime performance.",
                        "Fire contradictions require a nonempty reconciled count, two readers and a strictly positive lower bound across "
                        "the whole valid grid. The sign test cannot validate the exact positive minimum. The 75 MW guide limit "
                        "makes a reported zero unavailable under that interpretation.",
                    ],
                ),
                (
                    "Source Access",
                    ["Free sign-in or local source files are required for blocked data. See inputs.json and the frozen protocol."],
                ),
            ],
        )
        for phase, title in (("screen", "Screening"), ("holdout", "Withheld Observations"), ("expansion", "Targeted Follow-Up")):
            rows = [r for r in records if r.get("phase") == phase]
            if rows:
                page(
                    pdf,
                    title,
                    [
                        ("Findings by Product", findings(rows)),
                        (
                            "Coverage",
                            [
                                f"{sum(r.get('state') == 'done' for r in rows)} units completed. "
                                "Screening determines follow-up. These samples do not establish population-wide rates."
                            ],
                        ),
                    ],
                )
        for i in range(0, len(ranked), 3):
            page(
                pdf,
                "Priorities for Further Study",
                [
                    (f"{labels[p]}   {score:.2f}/5", [f"{k.title()} {v['score']}/5. {v['reason']}" for k, v in e.items()])
                    for p, score, e in ranked[i : i + 3]
                ],
            )


def timing(records: list[dict]) -> list[tuple[str, str, str]]:
    from research.protocol import timestamp

    result = []
    for r in records:
        if r.get("product") != "fire" or r.get("state") != "done":
            continue
        for c in r["checks"]:
            if c["rule"] == "fire_power_zero_minimum" and c["status"] in ("contradiction", "consistent") and c.get("agreement"):
                sat, _, sector = r["stratum"].split("/")
                date = timestamp(r["names"][0].split("_s")[1][:14])
                result.append((sat + " " + sector, date.isoformat(), c["status"]))
    return result


def timeline(pdf: PdfPages, records: list[dict]) -> None:
    from datetime import datetime

    import matplotlib.dates as dates

    from research.protocol import CUTS

    rows = timing([r for r in records if r.get("phase") != "expansion"])
    if not rows:
        return
    fig, axes = plt.subplots(nrows=2, figsize=(10, 6), layout="constrained")
    names = sorted({s for s, _, _ in rows})
    for year, ax in zip((2025, 2026), axes, strict=True):
        for i, name in enumerate(names):
            if year == 2025:
                ax.vlines(CUTS[name[:3]], i - 0.42, i + 0.42, linestyle="--", linewidth=1, color="#536176")
            for outcome, delta, colour in (("contradiction", 0.12, "#b0372c"), ("consistent", -0.12, "#156588")):
                times = [
                    datetime.fromisoformat(t)
                    for label, t, status in rows
                    if t.startswith(str(year)) and label == name and outcome == status
                ]
                if times:
                    ax.scatter(times, [i + delta] * len(times), s=24, c=colour, marker="s" if delta > 0 else "o")
        ax.set_yticks(range(len(names)), names)
        ax.xaxis.set_major_formatter(dates.DateFormatter("%b %d"))
        ax.set_title(f"{year} Sample Windows (UTC)")
        ax.grid(axis="x", alpha=0.2)
    fig.suptitle(f"Reported Minimum Fire Power in {len(rows):,} Comparable Core Scans")
    fig.supxlabel(
        "Red squares show zero. Blue dots show positive values. Dashes mark scheduled rollout times. Nearby points overlap.", size=9
    )
    pdf.savefig(fig)
    plt.close(fig)
