"""Printable and offline figures for the rainfall study."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from math import ceil
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages

from .study import CUTS


def _date(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _empty(ax: Any) -> None:
    ax.text(0.5, 0.5, "No comparable observations available", transform=ax.transAxes, ha="center", va="center")
    ax.set_xticks([])
    ax.set_yticks([])


def render(folder: Path, rows: list[dict], summary: dict, pairs: list[dict], ground: dict) -> list[str]:
    """Write eight SVG figures and a multipage PDF from completed results."""
    folder.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "svg.fonttype": "none"})
    legacy = [r for r in rows if r.get("product") == "legacy" and r.get("agreement") and r.get("start")]
    names: list[str] = []
    with PdfPages(folder / "Figures.pdf") as pdf:

        def save(fig: Any, label: str) -> None:
            name = f"figure-{len(names) + 1}.svg"
            fig.text(0.08, 0.015, label, fontsize=8, color="#555555", wrap=True)
            fig.tight_layout(rect=(0, 0.08, 1, 0.98))
            fig.savefig(folder / name)
            pdf.savefig(fig)
            plt.close(fig)
            names.append(name)

        # All means reflect a per-file population and are not rainfall totals.
        fig, ax = plt.subplots(figsize=(10, 4.5))
        sample = sorted(legacy, key=lambda r: r["start"])
        sample = sample[:: max(1, ceil(len(sample) / 1200))]
        if sample:
            for label, key, color in (
                ("Reported Mean", "reported", "#cc4433"),
                ("Wet-Pixel Mean", "wet_mean", "#2166ac"),
                ("All-Good-Pixel Mean", "all_mean", "#398356"),
            ):
                x_dates: list[datetime] = []
                y = []
                for r in sample:
                    value = r.get("mean") if key == "reported" else r.get("metrics", {}).get(key)
                    if value is not None and np.isfinite(value) and value >= 0:
                        x_dates.append(_date(r["start"]))
                        y.append(value)
                ax.scatter(mdates.date2num(x_dates), y, s=5, alpha=0.45, label=label, color=color, rasterized=True)
            ax.legend(ncol=3, fontsize=8)
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
            ax.set_ylabel("Rainfall Rate (mm/h)")
        else:
            _empty(ax)
        ax.set_title("Reported and Calculated Rainfall Means")
        save(fig, f"Up to 1,200 independently agreed scans displayed from {len(legacy):,} available legacy results.")

        fig, ax = plt.subplots(figsize=(10, 4.5))
        nearby = [r for r in legacy if r.get("sat") in CUTS and abs((_date(r["start"]) - CUTS[r["sat"]]).total_seconds()) <= 86400]
        for sat in CUTS:
            group = sorted((r for r in nearby if r["sat"] == sat and r.get("mean") is not None), key=lambda r: r["start"])
            if group:
                ax.plot(
                    [(_date(r["start"]) - CUTS[sat]).total_seconds() / 3600 for r in group],
                    [r["mean"] for r in group],
                    ".",
                    ms=3,
                    label=sat,
                )
        if nearby:
            ax.axvline(0, color="#555555", linestyle="--", linewidth=1)
            ax.set_xlabel("Hours From Satellite-Specific Deployment (UTC)")
            ax.set_ylabel("Reported Mean (mm/h)")
            ax.legend()
        else:
            _empty(ax)
        ax.set_title("Reported Mean Around the May 2025 Deployment")
        save(fig, f"{len(nearby):,} available scans within 24 hours of each deployment. Scan timing does not establish cause.")

        fig, ax = plt.subplots(figsize=(10, 4.5))
        byday: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for r in legacy:
            byday[(r["sat"], r["start"][:10])].append(r)
        for sat in CUTS:
            groups = sorted((day, v) for (s, day), v in byday.items() if s == sat)
            if groups:
                ax.plot(
                    mdates.date2num([_date(day) for day, _ in groups]),
                    [sum(bool(r.get("masked")) for r in v) / len(v) for _, v in groups],
                    ".",
                    ms=3,
                    label=sat,
                )
        if byday:
            ax.set_ylim(-0.05, 1.05)
            ax.set_ylabel("Fraction of Scans With Masked Mean")
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
            ax.legend()
        else:
            _empty(ax)
        ax.set_title("Availability of the Reported Mean Over Time")
        save(fig, "Daily fractions use only available scans. Missing days are not plotted.")

        fig, ax = plt.subplots(figsize=(10, 4.5))
        categories = ("wet_mean", "all_mean", "threshold_mean", "ambiguous", "unavailable")
        labels = ("Wet", "All Good", "Above 1 mm/h", "Tie", "Unavailable")
        counts = Counter(r.get("closest") or "unavailable" for r in legacy)
        ax.bar(labels, [counts[c] for c in categories], color=["#2166ac", "#398356", "#b47b24", "#8c7aa8", "#999999"])
        ax.set_ylabel("Scans")
        ax.set_title("Closest Reconstructed Population")
        save(
            fig,
            f"Closest by absolute difference among {len(legacy):,} agreed scans. This is exploratory evidence, not proof of eligibility.",
        )

        fig, ax = plt.subplots(figsize=(10, 4.5))
        fire = summary.get("controls", {}).get("fire", {})
        rainfall = summary.get("census", {})
        plotted = False
        for i, phase in enumerate(("before", "after")):
            fire_n = sum(
                n for k, n in fire.items() if k.startswith(phase + "_") and k not in (phase + "_unavailable", phase + "_inconclusive")
            )
            fire_bad = fire.get(phase + "_contradictory", 0)
            rain_groups = [rainfall.get(sat, {}).get(phase, {}).get("all", {}) for sat in CUTS]
            rain_n = sum(g.get("agree", 0) for g in rain_groups)
            rain_bad = sum(g.get("masked", 0) for g in rain_groups)
            for offset, count, total, color, label in (
                (-0.2, fire_bad, fire_n, "#cc4433", "Fire Contradiction"),
                (0.2, rain_bad, rain_n, "#2166ac", "Rainfall Mean Masked"),
            ):
                if total:
                    plotted = True
                    height = count / total
                    ax.bar(i + offset, height, 0.4, color=color, label=label if i == 0 else None)
                    ax.text(i + offset, height + 0.025, f"{count:,}/{total:,}", ha="center", fontsize=8)
        if plotted:
            ax.set_xticks([0, 1], ["Before", "After"])
            ax.set_ylim(0, 1.18)
            ax.set_ylabel("Fraction of Comparable Scans")
            ax.legend()
        else:
            _empty(ax)
        ax.set_title("Fire and Rainfall Around the Rollout")
        save(
            fig,
            "Fire uses comparable scans from the earlier study. Rainfall uses available agreed census scans. "
            "Shared timing does not prove a shared cause.",
        )

        fig, ax = plt.subplots(figsize=(10, 4.5))
        matched = [
            p
            for p in pairs
            if p.get("status") == "complete" and p.get("start") and p.get("intensity_mm_per_hour", {}).get("mae") is not None
        ]
        if matched:
            for sat in sorted({p.get("sat", p.get("satellite", "Unknown")) for p in matched}):
                chosen = [p for p in matched if p.get("sat", p.get("satellite", "Unknown")) == sat]
                ax.scatter(
                    mdates.date2num([_date(p["start"]) for p in chosen]),
                    [p["intensity_mm_per_hour"]["mae"] for p in chosen],
                    s=12,
                    label=sat,
                )
            ax.set_ylabel("Mean Absolute Difference (mm/h)")
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
            ax.legend()
        else:
            _empty(ax)
        ax.set_title("Legacy and Enterprise Map Differences")
        save(fig, f"{len(matched):,} matched scans. Common valid interior pixels only. Different algorithms can produce different values.")

        cases = ground.get("cases", [])

        def case_label(case: dict) -> str:
            info = case.get("case", {})
            region = info.get("region", "Unknown").replace("_", " ").title()
            kind = info.get("kind", "Unknown").title()
            date = info.get("time", "")[:10] or "Unknown Date"
            return f"{region}\n{kind} · {date}"

        fig, ax = plt.subplots(figsize=(11, 6))
        vals = [
            (
                case_label(c),
                c.get("comparisons", {}).get("1", {}).get("legacy", {}).get("bias_mm"),
                c.get("comparisons", {}).get("1", {}).get("enterprise", {}).get("bias_mm"),
            )
            for c in cases
        ]
        vals = [v for v in vals if v[1] is not None or v[2] is not None]
        if vals:
            x = np.arange(len(vals))
            ax.bar(x - 0.2, [v[1] if v[1] is not None else np.nan for v in vals], width=0.4, label="Legacy")
            ax.bar(x + 0.2, [v[2] if v[2] is not None else np.nan for v in vals], width=0.4, label="Enterprise")
            ax.set_xticks(x, [v[0] for v in vals], rotation=40, ha="right", fontsize=7)
            ax.axhline(0, color="#555555", linewidth=0.7)
            ax.set_ylabel("Satellite Minus Radar (mm)")
            ax.legend()
        else:
            _empty(ax)
        ax.set_title("One-Hour Satellite and Radar Comparison")
        save(fig, f"{len(vals)} evaluated cases. Bias uses paired valid regional points with radar quality controls.")

        fig, ax = plt.subplots(figsize=(11, 6))
        vals = [
            (
                c.get("comparisons", {}).get("1", {}).get("radar", {}).get("above_guidance"),
                c.get("comparisons", {}).get("1", {}).get("legacy", {}).get("above_guidance"),
                c.get("comparisons", {}).get("1", {}).get("enterprise", {}).get("above_guidance"),
            )
            for c in cases
        ]
        if vals:
            x = np.arange(len(vals))
            for i, name in enumerate(("Radar", "Legacy", "Enterprise")):
                ax.bar(x + (i - 1) * 0.25, [v[i] if v[i] is not None else np.nan for v in vals], width=0.25, label=name)
            ax.set_xticks(x, [case_label(c) for c in cases], rotation=40, ha="right", fontsize=7)
            ax.set_ylabel("Sampled Points Above Guidance")
            ax.legend()
        else:
            _empty(ax)
        ax.set_title("Local Flood-Guidance Sensitivity")
        save(
            fig,
            f"{len(vals)} evaluated cases. Counts use available regional points. This does not establish an operational forecast effect.",
        )
    return names
