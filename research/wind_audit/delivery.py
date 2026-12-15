"""Produce a local, self-contained wind investigation report."""

from __future__ import annotations

import base64
import html
import io
import json
import textwrap
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages


def _plot(title: str, xlabel: str, ylabel: str, xs: list, ys: list, *, bars: bool = False) -> Any:
    fig, ax = plt.subplots(figsize=(10, 4.6), constrained_layout=True)
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    if xs:
        if bars:
            if len(xs) > 7:
                fig.set_size_inches(10, max(5, len(xs) * 0.30 + 1.6))
                ax.barh(xs, ys, color=["#b85533" if "confirm" in str(x) else "#286a8d" for x in xs])
                ax.set_xlabel(ylabel)
                ax.set_ylabel("")
                ax.invert_yaxis()
            else:
                ax.bar(xs, ys, color="#286a8d")
                ax.tick_params(axis="x", labelrotation=22)
        else:
            ax.plot(xs, ys, ".-", color="#286a8d", markersize=3)
            ax.tick_params(axis="x", labelrotation=45)
    else:
        ax.text(0.5, 0.5, "No comparable data available", transform=ax.transAxes, ha="center", va="center")
    if len(xs) > 15 and not bars:
        ax.xaxis.set_major_locator(plt.MaxNLocator(10))
    ax.grid(axis="x" if bars and len(xs) > 7 else "y", alpha=0.2)
    return fig


def render(out: Path, summary: dict, rows: list[dict]) -> None:
    """Write visual and printable artifacts without network dependencies."""
    out.mkdir(parents=True, exist_ok=True)
    done = [r for r in rows if r.get("state") == "done"]
    eligible = [
        r
        for r in done
        if r.get("latest") is True
        and r.get("agreement") is True
        and isinstance(r.get("stored"), (int, float))
        and r["stored"] > 0
        and isinstance(r.get("reported"), (int, float))
        and r.get("cohort") != "pilot_extra"
    ]
    groups: dict[tuple[str, str, str, str, str], list] = defaultdict(list)
    for row in eligible:
        groups[
            (
                str(row.get("sat") or "unknown"),
                str(row.get("phase") or "unknown"),
                str(row.get("product") or "unknown"),
                str(row.get("sector") or "unknown"),
                str(row.get("cohort") or "unknown"),
            )
        ].append(row)
    buckets: dict[tuple[str, str, str], list] = defaultdict(list)
    for row in eligible:
        buckets[(str(row.get("sat") or "unknown"), str(row.get("phase") or "unknown"), str(row.get("cohort") or "unknown"))].append(row)

    def label(key: tuple) -> str:
        return " / ".join(key)

    keys = sorted(buckets)

    def frac(rs: list, key: str) -> float:
        return sum((r.get(key) or 0) > 0 for r in rs) / len(rs) * 100

    # Each label names the phase and cohort so discovery cannot be mistaken for confirmation.
    figures = [
        _plot(
            "Count Surplus by Satellite, Phase and Period",
            "Satellite / Phase / Period",
            "Eligible Files with Surplus (%)",
            [label(k) for k in keys],
            [100 * sum(r["reported"] > r["stored"] for r in buckets[k]) / len(buckets[k]) for k in keys],
            bars=True,
        ),
        _plot(
            "Comparable Files by Satellite, Phase and Period",
            "Satellite / Phase / Period",
            "Files",
            [label(k) for k in keys],
            [len(buckets[k]) for k in keys],
            bars=True,
        ),
        _plot(
            "Duplicate Locations by Satellite, Phase and Period",
            "Satellite / Phase / Period",
            "Files with Duplicates (%)",
            [label(k) for k in keys if any(r.get("duplicate_groups") is not None for r in buckets[k])],
            [
                frac([r for r in buckets[k] if r.get("duplicate_groups") is not None], "duplicate_groups")
                for k in keys
                if any(r.get("duplicate_groups") is not None for r in buckets[k])
            ],
            bars=True,
        ),
        _plot(
            "Conflicting Winds by Satellite, Phase and Period",
            "Satellite / Phase / Period",
            "Files with Conflicts (%)",
            [label(k) for k in keys if any(r.get("conflicts") is not None for r in buckets[k])],
            [
                frac([r for r in buckets[k] if r.get("conflicts") is not None], "conflicts")
                for k in keys
                if any(r.get("conflicts") is not None for r in buckets[k])
            ],
            bars=True,
        ),
    ]
    quality = Counter(str(r.get("qc_reported") or "unavailable") for r in eligible)
    figures.append(
        _plot(
            "Reported Quality Distribution Check",
            "Assessment",
            "Eligible Files",
            sorted(quality),
            [quality[k] for k in sorted(quality)],
            bars=True,
        )
    )
    spatial = summary.get("spatial", [])
    geography, ax = plt.subplots(figsize=(10, 5), constrained_layout=True)
    ax.set_title("Conflicting Groups Before October 3 by Five-Degree Cell")
    ax.set_xlabel("Longitude (Degrees East)")
    ax.set_ylabel("Latitude (Degrees North)")
    if spatial:
        colors = ax.scatter(
            [5 * r["lon_bin"] + 2.5 for r in spatial],
            [5 * r["lat_bin"] + 2.5 for r in spatial],
            c=[r["conflicts"] for r in spatial],
            marker="s",
            cmap="magma_r",
        )
        geography.colorbar(colors, label="Conflicting Groups")
    else:
        ax.text(0.5, 0.5, "No conflicting groups mapped", transform=ax.transAxes, ha="center")
    ax.grid(alpha=0.2)
    figures.append(geography)
    effects = [x for x in summary.get("effects", []) if isinstance(x.get("difference"), (int, float))]
    figures.append(
        _plot(
            "Matched Effects",
            "Satellite / Phase / Metric / Pairs",
            "Difference (Fraction)",
            [f"{x.get('sat')} / {x.get('phase')} / {x.get('metric')} / {x.get('pairs')}" for x in effects],
            [x["difference"] for x in effects],
            bars=True,
        )
    )
    availability = {
        "Count Comparable": len(eligible),
        "Duplicate Check": sum(r.get("duplicate_groups") is not None for r in eligible),
        "Conflict Check": sum(r.get("conflicts") is not None for r in eligible),
        "Radiosonde RMSE": sum(r.get("sonde_rmse") is not None for r in eligible),
        "Grid Sensitivity": sum(r.get("grid_max") is not None for r in eligible),
    }
    figures.append(_plot("Available Checks", "Check", "Eligible Files", list(availability), list(availability.values()), bars=True))
    with PdfPages(out / "Figures.pdf") as pdf:
        for fig in figures:
            pdf.savefig(fig)
    images = []
    for fig in figures:
        buffer = io.BytesIO()
        fig.savefig(buffer, format="png", dpi=110)
        images.append(base64.b64encode(buffer.getvalue()).decode("ascii"))
        plt.close(fig)
    limitations = [str(x) for x in summary.get("limitations", [])]
    status = "Complete" if summary.get("complete") else "Partial"
    phases = Counter(str(r.get("phase") or "unknown") for r in rows)
    statements = []
    for k in keys:
        items = buckets[k]
        surplus = sum(r["reported"] > r["stored"] for r in items)
        checked = [r for r in items if r.get("conflicts") is not None]
        conflicts = sum(r["conflicts"] > 0 for r in checked)
        statements.append(
            f"{label(k)}: surplus in {surplus:,} of {len(items):,} eligible files; "
            f"conflicts in {conflicts:,} of {len(checked):,} checked files"
        )
    highlights = []
    for phase in ("confirm", "screen"):
        for period in ("before", "after"):
            subset = [r for r in eligible if r["phase"] == phase and r["cohort"] == period]
            if not subset:
                continue
            surplus = sum(r["reported"] > r["stored"] for r in subset)
            duplicates = sum((r.get("duplicate_groups") or 0) > 0 for r in subset)
            stage = "Reserved dates" if phase == "confirm" else "Screening dates"
            highlights.append(
                f"{stage} {period} October 3, 2024 showed a count surplus in {surplus:,} of {len(subset):,} files. "
                f"{duplicates:,} files contained duplicate groups."
            )
    for phase in ("screen", "confirm"):
        conflicts_in_phase = [r for r in summary.get("conflict_examples", []) if r["phase"] == phase]
        if conflicts_in_phase:
            maximum = max(r["max_difference_m_s"] for r in conflicts_in_phase)
            times = len({r["start"] for r in conflicts_in_phase})
            phase_label = "reserved" if phase == "confirm" else "screening"
            start_label = "one scan time" if times == 1 else f"{times} scan times"
            count = sum(r["conflicts"] for r in conflicts_in_phase)
            highlights.append(
                f"We found {count:,} groups with different winds at identical positions and pressures in "
                f"{len(conflicts_in_phase)} {phase_label} "
                f"files spanning {start_label}. The largest vector difference was {maximum:.3f} m/s."
            )
    grids = [r for r in summary.get("grid_effects", []) if r[0] == "confirm" and r[1] == "before"]
    if grids:
        _, _, total, maximum, changed, _ = grids[0]
        highlights.append(
            f"In {changed:,} of {total:,} reserved pre-release files with duplicates, keeping the first vector changed "
            f"at least one 0.5° cell average by 1 m/s or more. The largest simulated change was {maximum:.2f} m/s."
        )
    overview = (
        f"The study is {status.lower()}. {len(done):,} files analyzed, "
        f"{len(eligible):,} eligible for the primary comparison. " + " ".join(highlights)
    )
    conclusion = ""
    paired = [r for r in summary.get("effects", []) if r.get("phase") == "confirm" and r.get("difference") is not None]
    if paired and all(
        any(r["metric"] == metric and sign * r["difference"] > 0 for r in paired) for metric, sign in (("surplus", 1), ("duplicates", -1))
    ):
        conclusion = (
            "The timing supports a count taken before duplicate removal. The order of operations remains unconfirmed. "
            "Use the published rows for vector counts and check how duplicate records weight grid averages. "
        )
    caution = conclusion + (
        "Count results depend on the interpretation of final-file metadata. "
        "Duplicate and grid comparisons are exploratory and do not establish forecast harm or a software defect."
    )
    esc = html.escape
    phase_text = ", ".join(f"{k}: {v:,}" for k, v in sorted(phases.items()))
    body = "".join(
        f'<figure><img alt="{esc(title)}" src="data:image/png;base64,{img}"><figcaption>{esc(title)}</figcaption></figure>'
        for title, img in zip(
            (
                "Count Surplus by Period",
                "Comparable Files",
                "Duplicate Locations",
                "Conflicting Winds",
                "Quality Distribution",
                "Conflict Locations",
                "Matched Effects",
                "Available Checks",
            ),
            images,
            strict=True,
        )
    )
    effects_html = (
        "".join(
            f"<li>{esc(str(x.get('sat')))} / {esc(str(x.get('phase')))} / {esc(str(x.get('metric')))}: "
            f"difference {esc(str(x.get('difference')))}, interval {esc(str(x.get('lower')))} to "
            f"{esc(str(x.get('upper')))}, {esc(str(x.get('pairs')))} pairs.</li>"
            for x in effects
        )
        or "<li>No matched effects are available.</li>"
    )
    limits_html = (
        "".join(f"<li>{esc(item)}</li>" for item in limitations) or "<li>No limitations were supplied to the report generator.</li>"
    )
    aggregates = []
    for (sat, phase, product, sector, cohort), items in sorted(groups.items()):
        checked = [r for r in items if r.get("conflicts") is not None]
        aggregates.append(
            {
                "sat": sat,
                "phase": phase,
                "product": product,
                "sector": sector,
                "cohort": cohort,
                "eligible": len(items),
                "surplus": sum(r["reported"] > r["stored"] for r in items),
                "conflict_checked": len(checked),
                "conflicts": sum(r["conflicts"] > 0 for r in checked),
                "formal": sum(r.get("formal") is True for r in items),
            }
        )
    data = json.dumps(aggregates, ensure_ascii=True).replace("<", "\\u003c")
    controls = "".join(
        f'<label>{title} <select id="{key}"><option value="">All</option>'
        + "".join(f'<option value="{esc(v, quote=True)}">{esc(v)}</option>' for v in sorted({a[key] for a in aggregates}))
        + "</select></label> "
        for key, title in (("sat", "Satellite"), ("phase", "Phase"), ("product", "Product"), ("sector", "Sector"))
    )
    interactive = (
        f'<section><h2>Filter Eligible Files</h2>{controls}<p id="filtered" style="white-space:pre-line" aria-live="polite">Select filters to explore counts.</p></section>'  # noqa: E501
        + "<script>const data="
        + data
        + ";"
        + """
const keys=['sat','phase','product','sector'];
function update(){const matches=data.filter(r=>keys.every(k=>!document.getElementById(k).value || r[k]===document.getElementById(k).value));
document.getElementById('filtered').textContent=matches.map(r=>
`${r.sat} / ${r.phase} / ${r.product} / ${r.sector} / ${r.cohort}: ${r.eligible} eligible; `+
`${r.surplus} surplus; ${r.conflicts} of ${r.conflict_checked} checked have conflicts; `+
`${r.formal} conditional formal candidates.`).join('\\n') || 'No eligible files match.'}
keys.forEach(k=>document.getElementById(k).addEventListener('change',update));update();</script>"""
    )
    phase_details = "".join(f"<li>{esc(s)}</li>" for s in statements)
    (out / "index.html").write_text(
        f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Atmospheric Wind Investigation</title><style>body{{font:16px system-ui;max-width:1050px;margin:auto;padding:1rem;color:#142b3a}}img{{max-width:100%;height:auto}}figure{{margin:1rem 0}}details{{padding:.8rem;background:#eef4f6;margin:.6rem 0}}#filtered{{max-height:15rem;overflow:auto}}select{{font:inherit}}figcaption{{font-weight:600}}</style><h1>Atmospheric Wind Investigation</h1><p><strong>{esc(overview)}</strong></p><p>{esc(caution)}</p><p>Study phases include {esc(phase_text)}. Confirmation is reported separately from discovery and screening.</p><details open><summary>Coverage and Limitations</summary><ul>{limits_html}</ul></details><details><summary>Results by Phase</summary><ul>{phase_details}</ul></details>{interactive}<details><summary>Matched Effects and Uncertainty</summary><ul>{effects_html}</ul></details><main>{body}</main></html>""",  # noqa: E501
        encoding="utf-8",
    )
    fig = plt.figure(figsize=(8.5, 11), facecolor="#ffffff")
    fig.text(0.075, 0.94, "TitanSkies   /   GOES Derived Motion Winds", color="#266e78", fontsize=11, weight="bold")
    fig.text(0.075, 0.89, "Atmospheric Wind Integrity", color="#102f43", fontsize=23, weight="bold")
    fig.text(
        0.075,
        0.848,
        f"{status} coverage   •   {len(done):,} files analyzed   •   {len(eligible):,} comparable files",
        color="#40576a",
        fontsize=10,
    )
    top = 0.798
    for heading, paragraphs in (
        ("What Changed", highlights[:4]),
        ("Individual Winds and Grid Averages", highlights[4:]),
        ("Interpretation", [caution]),
        ("Coverage and Limitations", limitations[:6]),
    ):
        if not paragraphs:
            continue
        fig.text(0.075, top, heading, color="#145962", fontsize=12, weight="bold", va="top")
        top -= 0.028
        for paragraph in paragraphs:
            wrapped = textwrap.fill(paragraph, width=99)
            fig.text(0.075, top, wrapped, va="top", fontsize=9, color="#19354b", linespacing=1.25)
            top -= 0.0154 * (wrapped.count("\n") + 1) + 0.006
        top -= 0.014
    fig.text(0.075, 0.034, "Local research   /   See the technical report for assumptions and time windows.", fontsize=8, color="#557283")
    fig.savefig(out / "Decision Summary.pdf")
    plt.close(fig)
    names = [r["name"] for r in summary.get("conflict_examples", [])[:3]] + [r["name"] for r in summary.get("extremes", [])[:2]]
    names = [name for name in names if name in summary.get("examples", [])]
    examples = "\n".join(f"- {x}" for x in list(dict.fromkeys(names + summary.get("examples", [])))[:7]) or "- No examples supplied."
    (out / "NOAA Briefing - Unsent.md").write_text(
        "# Atmospheric Wind Investigation\n\nDRAFT — UNSENT\n\n"
        + overview
        + "\n\n"
        + caution
        + "\n\n## Questions\n\n1. Are published vector counts computed before or after duplicate removal?"
        + "\n2. What eligibility and quality rules apply to the reported counts?"
        + "\n3. Which processing versions and release dates apply to these examples?"
        + "\n4. How is the retained vector selected when speed or direction differs at the same key?"
        + "\n5. How are fractions rounded, and are layers assigned before removal?"
        + "\n6. Is a matched diagnostic or distributed record available for independent replay?\n\n## Example Files\n\n"
        + examples
        + "\n\n## Limitations\n\n"
        + "\n".join("- " + x for x in limitations)
        + "\n",
        encoding="utf-8",
    )
