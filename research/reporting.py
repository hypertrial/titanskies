# ruff: noqa: E501
"""Generate an offline report from an explicitly selected research study."""

from __future__ import annotations

import csv
import html
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any


def report(db: Any, study: str, out: Path) -> dict[str, Any]:
    """Create tabular results and a local HTML report without network requests."""
    out.mkdir(parents=True, exist_ok=True)
    cursor = db.execute(
        """select o.satellite, o.product, o.start_utc, c.quantity, c.stat,
        c.status, c.reported, c.calculated, c.count, c.detail, o.sha256, o.url,
        o.discovery, o.operational, o.latest
        from observations o join checks c on c.id=o.id where o.study=?
        order by o.start_utc, o.satellite, o.product, c.quantity, c.stat""",
        [study],
    )
    names = [
        "satellite",
        "product",
        "start_utc",
        "quantity",
        "stat",
        "status",
        "reported",
        "calculated",
        "count",
        "detail",
        "sha256",
        "url",
        "discovery",
        "operational",
        "latest",
    ]
    rows: list[tuple[Any, ...]] = []
    total = discovery_rows = primary_total = 0
    counts: Counter[str] = Counter()
    segments: dict[str, int] = {}
    daily_power: dict[tuple[str, str], dict[str, Any]] = {}
    distributions: dict[str, Counter[str]] = {
        k: Counter() for k in ("satellite", "product", "quantity", "statistic", "unavailable", "discrepancy")
    }
    residual_edges = [-float("inf"), -10000, -1000, -100, -10, -1, 0, 1, 10, 100, 1000, 10000, float("inf")]
    residual_counts = [0] * (len(residual_edges) - 1)
    pages: list[tuple[str, int]] = []
    page_rows: list[tuple[Any, ...]] = []

    def write_detail_page() -> None:
        if not page_rows:
            return
        name = f"detail-{len(pages) + 1:05d}.html"
        body = "".join(
            "<tr>"
            + "".join("<td>" + html.escape(str(value) if value is not None else "Unavailable") + "</td>" for value in row[:10])
            + "</tr>"
            for row in page_rows
        )
        previous = f'<a href="detail-{len(pages):05d}.html">Previous</a> ' if pages else ""
        following = f'<a href="detail-{len(pages) + 2:05d}.html">Next</a>'
        doc = (
            '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Research Checks</title><style>body{font:15px system-ui;background:#07131c;color:#eaf1f3}a{color:#87d4ff}td,th{border-bottom:1px solid #304753;padding:.4em;text-align:left}.scroll{overflow:auto}</style><h1>Research Checks</h1><nav><a href="index.html">Report</a> '
            + previous
            + following
            + '</nav><div class="scroll"><table><thead><tr>'
            + "".join("<th>" + html.escape(x.replace("_", " ").title()) + "</th>" for x in names[:10])
            + "</tr></thead><tbody>"
            + body
            + "</tbody></table></div></html>"
        )
        (out / name).write_text(doc, encoding="utf-8")
        pages.append((name, len(page_rows)))
        page_rows.clear()

    segment_file = None
    segment_writer: Any = None
    previous_month = None
    with (out / "checks.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(names)
        while True:
            batch = cursor.fetchmany(4096)
            if not batch:
                break
            writer.writerows(batch)
            for row in batch:
                row_stamp = str(row[2])
                month = row_stamp[:7] if re.fullmatch(r"\d{4}-\d{2}", row_stamp[:7]) else "unknown"
                if month != previous_month:
                    if segment_file is not None:
                        segment_file.close()
                    segment_file = (out / f"checks-{month}.csv").open("w", newline="", encoding="utf-8")
                    segment_writer = csv.writer(segment_file)
                    segment_writer.writerow(names)
                    previous_month = month
                segment_writer.writerow(row)
                segments[month] = segments.get(month, 0) + 1
                page_rows.append(row)
                if len(page_rows) >= 2000:
                    write_detail_page()
                total += 1
                discovery_rows += bool(row[12])
                if (study != "may-2025" or not row[12]) and row[13] and row[14]:
                    primary_total += 1
                    counts[row[5]] += 1
                    for key, value in (("satellite", row[0]), ("product", row[1]), ("quantity", row[3]), ("statistic", row[4])):
                        distributions[key][str(value)] += 1
                    if row[5] in {"inconclusive", "unavailable", "error"}:
                        distributions["unavailable"][str(row[1])] += 1
                    if row[5] == "contradictory":
                        distributions["discrepancy"][str(row[0])] += 1
                    if row[3] == "power" and row[4] == "minimum":
                        group = str(row[0]) + " " + str(row[1])
                        day = row_stamp[:10]
                        point = daily_power.setdefault(
                            (group, day), {"statuses": set(), "reported_sum": 0.0, "calculated_sum": 0.0, "n": 0}
                        )
                        point["statuses"].add(str(row[5]))
                        if row[5] in {"consistent", "contradictory"} and row[6] is not None and row[7] is not None:
                            reported, calculated = float(row[6]), float(row[7])
                            if math.isfinite(reported) and math.isfinite(calculated):
                                point["reported_sum"] += reported
                                point["calculated_sum"] += calculated
                                point["n"] += 1
                                residual = calculated - reported
                                for pos in range(len(residual_counts)):
                                    if residual_edges[pos] <= residual < residual_edges[pos + 1]:
                                        residual_counts[pos] += 1
                                        break
                if len(rows) < 10000:
                    rows.append(row)
    if segment_file is not None:
        segment_file.close()
    write_detail_page()
    if pages:
        last_page = out / pages[-1][0]
        last_page.write_text(
            last_page.read_text(encoding="utf-8").replace(f'<a href="detail-{len(pages) + 1:05d}.html">Next</a>', ""), encoding="utf-8"
        )
    observations = db.execute("select count(distinct id) from observations where study=?", [study]).fetchall()[0][0]
    payload = [list(map(lambda x: x.isoformat() if hasattr(x, "isoformat") else x, row)) for row in rows]
    data = json.dumps(payload, ensure_ascii=True, default=str).replace("<", "\\u003c")
    headline = html.escape(study)
    summary = "".join(f"<li>{html.escape(str(k))}: {v:,}</li>" for k, v in sorted(counts.items()))
    # ruff: noqa: E501
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Local Research Report</title>
<style>body{{background:#07131c;color:#eaf1f3;font:16px/1.5 system-ui;max-width:1000px;padding:2rem;margin:auto}}p{{color:#b7c8d2}}input,select{{background:#102a38;color:white;padding:.5rem;border:1px solid #486171}}table{{border-collapse:collapse;width:100%;font-size:14px}}td,th{{text-align:left;padding:.5rem;border-bottom:1px solid #36505f}}.scroll{{overflow:auto}}a{{color:#87d4ff}}</style>
<h1>Local Satellite Research</h1><p>Study {headline}. {observations:,} observations and {total:,} quantity checks. The preview table shows at most the first 10,000 checks. Figures use all primary checks, aggregated by UTC day where appropriate. Primary outcome counts include latest operational observations and exclude discovery observations for May 2025. {discovery_rows:,} discovery checks appear in the detailed table. Counts represent checks, so an observation may appear more than once.</p><ul>{summary}</ul>
<p>These are internal-consistency results under the selected study's assumptions. They do not establish that a fire occurred. Empty and inconclusive observations are counted separately.</p>
<label>Filter Results <input id="filter" type="search" placeholder="Satellite, statistic, or status"></label><p id="shown" aria-live="polite"></p><div class="scroll"><table><thead><tr><th>Satellite</th><th>Product</th><th>Time (UTC)</th><th>Quantity</th><th>Statistic</th><th>Status</th><th>Reported</th><th>Calculated</th></tr></thead><tbody id="body"></tbody></table></div><p><a href="checks.csv">Download All Checks</a></p>
<script>const data={data}; const input=document.getElementById('filter');function render(){{const q=input.value.toLowerCase();const a=data.filter(r=>r.slice(0,6).some(x=>String(x).toLowerCase().includes(q)));document.getElementById('shown').textContent='Showing '+Math.min(200,a.length)+' of '+a.length+' checks';const b=document.getElementById('body');b.replaceChildren();for(const r of a.slice(0,200)){{let tr=document.createElement('tr');for(const v of r.slice(0,8)){{let td=document.createElement('td');td.textContent=v===null?'Unavailable':v;tr.append(td)}}b.append(tr)}}}}input.addEventListener('input',render);render()</script></html>"""
    if rows:
        # Static figures remain useful without a running local server.
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import pyplot as plt

        figure, ax = plt.subplots(figsize=(8, 4), constrained_layout=True)
        labels = sorted(counts)
        ax.bar(labels, [counts[label] for label in labels], color="#367899")
        ax.set_ylabel("Number of Checks")
        ax.set_title("Verification Outcomes")
        ax.tick_params(axis="x", labelrotation=20)
        for extension in ("svg", "pdf"):
            figure.savefig(out / f"verification-outcomes.{extension}")
        plt.close(figure)
        chart_extra = ""
        # Means are computed for each satellite/product/UTC day across every
        # comparable scan. They do not imply the comparison of scan minima.
        from datetime import datetime

        for_plot = [(datetime.fromisoformat(day), group, point) for (group, day), point in sorted(daily_power.items()) if point["n"]]
        if for_plot:
            figure, ax = plt.subplots(figsize=(10, 4), constrained_layout=True)
            for group in sorted({r[1] for r in for_plot}):
                subset = [r for r in for_plot if r[1] == group]
                ax.plot(
                    [r[0] for r in subset],  # type: ignore[arg-type]
                    [r[2]["reported_sum"] / r[2]["n"] for r in subset],
                    linestyle="--",
                    label=group + " Reported",
                )
                ax.plot([r[0] for r in subset], [r[2]["calculated_sum"] / r[2]["n"] for r in subset], label=group + " Calculated")  # type: ignore[arg-type]
            ax.set_title("Daily Mean of Comparable Power Minima")
            ax.set_ylabel("Radiative Power (MW)")
            ax.set_xlabel("Observation Day (UTC)")
            ax.legend(fontsize="small")
            for extension in ("svg", "pdf"):
                figure.savefig(out / f"power-minimum.{extension}")
            plt.close(figure)
            chart_extra = '<h2>Daily Mean of Comparable Power Minima</h2><p>Each daily point averages all comparable scan minima within its satellite and product.</p><img src="power-minimum.svg" alt="Daily mean of reported and calculated scan minima" style="max-width:100%"><p><a href="power-minimum.pdf">Download Figure as PDF</a></p>'
        # Produce denominators and residual views only where inputs exist.
        plotted = ""

        def bars(filename: str, title: str, xlabel: str, values: Counter[str]) -> None:
            nonlocal plotted
            if not values:
                return
            fig, axis = plt.subplots(figsize=(9, 4), constrained_layout=True)
            categories = sorted(values)
            axis.bar(categories, [values[k] for k in categories], color="#367899")
            axis.set_title(title)
            axis.set_xlabel(xlabel)
            axis.set_ylabel("Number of Checks")
            axis.tick_params(axis="x", labelrotation=30)
            for ext in ("svg", "pdf"):
                fig.savefig(out / f"{filename}.{ext}")
            plt.close(fig)
            plotted += f'<h2>{html.escape(title)}</h2><img src="{filename}.svg" alt="{html.escape(title)}" style="max-width:100%"><p><a href="{filename}.pdf">Download Figure as PDF</a></p>'

        bars("by-satellite", "Checks by Satellite", "Satellite", distributions["satellite"])
        bars("by-product", "Checks by Product", "Product", distributions["product"])
        bars("by-quantity", "Checks by Quantity", "Quantity", distributions["quantity"])
        bars("by-statistic", "Checks by Statistic", "Statistic", distributions["statistic"])
        bars(
            "inconclusive-by-product",
            "Inconclusive Checks by Product",
            "Product",
            distributions["unavailable"],
        )
        bars(
            "discrepancies-by-satellite",
            "Contradictory Checks by Satellite",
            "Satellite",
            distributions["discrepancy"],
        )
        # Gaps remain masked. Mixed outcomes are distinct from either outcome.
        daily = {key: value["statuses"] for key, value in daily_power.items()}
        if daily:
            import numpy as np
            from matplotlib.colors import BoundaryNorm, ListedColormap

            groups = sorted({key[0] for key in daily})
            from datetime import date, timedelta

            observed_days = sorted({key[1] for key in daily})
            first, last = date.fromisoformat(observed_days[0]), date.fromisoformat(observed_days[-1])
            days = [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]
            grid = np.full((len(groups), len(days)), np.nan)
            for (group, day), outcomes in daily.items():
                has_ok = "consistent" in outcomes
                has_bad = "contradictory" in outcomes
                grid[groups.index(group), days.index(day)] = 2 if has_ok and has_bad else 1 if has_bad else 0 if has_ok else 3
            fig, axis = plt.subplots(figsize=(min(16, max(8, len(days) / 10)), max(3, len(groups))), constrained_layout=True)
            palette = ListedColormap(["#4f97c1", "#e46f60", "#d5ae61", "#89969e"]).with_extremes(bad="#e7e7e7")
            axis.imshow(grid, aspect="auto", interpolation="nearest", cmap=palette, norm=BoundaryNorm([-0.5, 0.5, 1.5, 2.5, 3.5], 4))
            axis.set_yticks(range(len(groups)), groups)
            indices = list(range(0, len(days), max(1, len(days) // 8)))
            axis.set_xticks(indices, [days[k] for k in indices], rotation=30, ha="right")
            axis.set_title("Daily Power Minimum Verification History")
            from matplotlib.patches import Patch

            axis.legend(
                handles=[
                    Patch(color=c, label=t)
                    for c, t in [
                        ("#4f97c1", "Consistent"),
                        ("#e46f60", "Contradictory"),
                        ("#d5ae61", "Mixed"),
                        ("#89969e", "Inconclusive"),
                        ("#e7e7e7", "No Data"),
                    ]
                ],
                loc="upper left",
                bbox_to_anchor=(1, 1),
            )
            for ext in ("svg", "pdf"):
                fig.savefig(out / f"power-history.{ext}")
            plt.close(fig)
            plotted += '<h2>Daily Power Minimum Verification History</h2><img src="power-history.svg" alt="Daily verification history by satellite and product" style="max-width:100%"><p><a href="power-history.pdf">Download Figure as PDF</a></p>'
        if sum(residual_counts):
            fig, axis = plt.subplots(figsize=(10, 4), constrained_layout=True)
            labels = [f"{residual_edges[i]:g} to {residual_edges[i + 1]:g}" for i in range(len(residual_counts))]
            axis.bar(range(len(labels)), residual_counts, color="#367899")
            axis.set_xticks(range(len(labels)), labels, rotation=45, ha="right", fontsize=8)
            axis.set_title("Minimum Power Residuals")
            axis.set_xlabel("Calculated Minus Reported (MW)")
            axis.set_ylabel("Number of Comparable Checks")
            for ext in ("svg", "pdf"):
                fig.savefig(out / f"power-residuals.{ext}")
            plt.close(fig)
            plotted += f'<h2>Minimum Power Residuals</h2><p>All {sum(residual_counts):,} comparable scan minima are grouped into fixed ranges.</p><img src="power-residuals.svg" alt="Distribution of calculated minus reported minimum power" style="max-width:100%"><p><a href="power-residuals.pdf">Download Figure as PDF</a></p>'
        chart = '<h2>Verification Outcomes</h2><img src="verification-outcomes.svg" alt="Bar chart of primary verification outcomes" style="max-width:100%"><p><a href="verification-outcomes.pdf">Download Figure as PDF</a></p>'
        page = page.replace("<label>Filter Results", chart + chart_extra + plotted + "<label>Filter Results")
    if callable(getattr(db, "sql", None)):
        from research.temporal import export_parquet

        daily_path = out / "daily-verification.parquet"
        daily_count = export_parquet(db, study, daily_path)
        page = page.replace(
            '<p><a href="checks.csv">Download All Checks</a></p>',
            f'<p><a href="checks.csv">Download All Checks</a> · '
            f'<a href="daily-verification.parquet">Download {daily_count:,} Daily Outcome Groups</a></p>',
        )
        if study == "may-2025":
            from datetime import UTC, datetime, timedelta

            from research.temporal import block_bootstrap_difference, daily_change_point, placebo_cutoffs

            studies = {}
            for satellite, minute in (("G18", 1), ("G19", 31)):
                cut = datetime(2025, 5, 21, 17, minute, tzinfo=UTC)
                for product in ("ABI-L2-FDCC", "ABI-L2-FDCF"):
                    source = db.execute(
                        """select o.start_utc,c.status from observations o join checks c on o.id=c.id
                        where o.study=? and o.satellite=? and o.product=? and o.latest and o.operational
                        and not o.discovery and o.start_utc>=? and o.start_utc<?
                        and c.quantity='power' and c.stat='minimum' order by o.start_utc""",
                        [study, satellite, product, cut - timedelta(days=14), cut + timedelta(days=14)],
                    ).fetchall()
                    temporal_rows = [{"start_utc": t, "status": status} for t, status in source]
                    studies[satellite + " " + product] = {
                        "cutoff": cut.isoformat(),
                        "comparisons": placebo_cutoffs(temporal_rows, cut),
                        "block_bootstrap": block_bootstrap_difference(temporal_rows, cut),
                        "change_point": daily_change_point(temporal_rows),
                    }
            (out / "temporal-analysis.json").write_text(json.dumps(studies, indent=2) + "\n", encoding="utf-8")
            page = page.replace(
                "<label>Filter Results",
                "<h2>Temporal Analysis</h2><p>UTC-day block bootstrap intervals and daily change-point screens "
                "are exploratory. Discovery observations and unsupported outcomes are excluded from rates. "
                "Observations are clustered within days. See the JSON for denominators and placebo windows.</p>"
                '<p><a href="temporal-analysis.json">Download Temporal Analysis</a></p>'
                "<label>Filter Results",
            )
        # Plot points only as a geographic context, not as cross-satellite matches.
        coordinates = db.execute(
            """select o.satellite, p.lat, p.lon from pixels p join observations o on p.id=o.id
            where o.study=? and o.latest and o.operational and (? <> 'may-2025' or not o.discovery)
            and p.dqf=0 and p.lat between -90 and 90 and p.lon between -180 and 180
            order by o.start_utc, o.satellite limit 10000""",
            [study, study],
        ).fetchall()
        if coordinates:
            import matplotlib

            matplotlib.use("Agg")
            from matplotlib import pyplot as plt

            figure, axis = plt.subplots(figsize=(9, 4), constrained_layout=True)
            for satellite in sorted({r[0] for r in coordinates}):
                coordinate_subset = [r for r in coordinates if r[0] == satellite]
                axis.scatter([r[2] for r in coordinate_subset], [r[1] for r in coordinate_subset], s=3, label=satellite)
            axis.set_xlim(-180, 180)
            axis.set_ylim(-90, 90)
            axis.set_xlabel("Longitude (Degrees)")
            axis.set_ylabel("Latitude (Degrees)")
            axis.set_title("Selected Quality-Zero Pixel Centres")
            axis.legend()
            for extension in ("svg", "pdf"):
                figure.savefig(out / f"pixel-centres.{extension}")
            plt.close(figure)
            page = page.replace(
                "<label>Filter Results",
                "<h2>Selected Pixel Centres</h2><p>First 10,000 available points in time order. "
                "Boundaries, common coverage and viewing geometry are not shown. "
                "This figure does not assess cross-satellite agreement.</p>"
                '<img src="pixel-centres.svg" alt="Longitude and latitude of selected good-quality pixel centres" '
                'style="max-width:100%"><p><a href="pixel-centres.pdf">Download Figure as PDF</a></p>'
                "<label>Filter Results",
            )
    segment_links = " ".join(
        f'<li><a href="checks-{month}.csv">{month}</a> ({count:,} checks)</li>' for month, count in sorted(segments.items())
    )
    details = " ".join(f'<li><a href="{name}">Page {i + 1}</a> ({count:,} checks)</li>' for i, (name, count) in enumerate(pages))
    page = page.replace(
        "<label>Filter Results",
        "<details><summary>Browse All Checks</summary><ul>"
        + details
        + "</ul></details>"
        + "<details><summary>Monthly Check Downloads</summary><ul>"
        + segment_links
        + "</ul></details><label>Filter Results",
    )
    target = out / "index.html"
    target.write_text(page, encoding="utf-8")
    return {
        "path": str(target),
        "observations": observations,
        "checks": total,
        "statuses": dict(counts),
        "discovery_checks": discovery_rows,
        "primary_checks": primary_total,
    }
