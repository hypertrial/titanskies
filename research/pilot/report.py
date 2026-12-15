"""Offline summaries for the local pilot's observation records."""

from __future__ import annotations

import csv
import html
import json
import math
import shlex
from collections import Counter
from pathlib import Path
from typing import Any

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

PRODUCTS = ("winds", "imagery", "landsat", "lightning", "fire", "clouds", "imerg", "viirs")
LABELS = {
    "winds": "Atmospheric Winds",
    "imagery": "Radiance and Imagery",
    "landsat": "Landsat Quality Flags",
    "lightning": "Lightning",
    "fire": "Fire Detection",
    "clouds": "Cloud Masks",
    "imerg": "IMERG Precipitation",
    "viirs": "VIIRS Fires",
    "overlap": "GOES and VIIRS Comparison",
}


def comparable_core_checks(checks: list[dict], product: str, rule: str) -> list[dict]:
    """Only show numeric comparisons with independent agreement in core figures."""
    return [
        c
        for c in checks
        if c["product"] == product
        and c["rule"] == rule
        and c["phase"] != "expansion"
        and c.get("agreement") is True
        and c.get("status") in ("consistent", "exploratory", "contradiction")
    ]


def report(folder: Path, records: list[dict], summary: dict) -> dict:
    """Write an offline report and flat, typed exports without interpreting anomalies as defects."""
    out, results = folder / "report", folder / "results"
    out.mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)
    observations, checks = [], []
    for r in records:
        obs = {k: r.get(k) for k in ("id", "product", "stratum", "phase", "state", "error")}
        obs.update(names=json.dumps(r.get("names", [])), hashes=json.dumps(r.get("hashes", [])))
        observations.append(obs)
        for c in r.get("checks", []):
            checks.append(
                {
                    **{k: obs[k] for k in ("id", "product", "stratum", "phase")},
                    **{k: c.get(k) for k in ("rule", "status", "reason", "reported", "calculated", "units", "agreement")},
                    "details": json.dumps(c.get("details", {}), sort_keys=True, allow_nan=False),
                }
            )
    schemas = {
        "observations": "id VARCHAR, product VARCHAR, stratum VARCHAR, phase VARCHAR, state VARCHAR, error VARCHAR, names VARCHAR, hashes VARCHAR",  # noqa: E501
        "comparisons": "id VARCHAR, product VARCHAR, stratum VARCHAR, phase VARCHAR, rule VARCHAR, status VARCHAR, reason VARCHAR, reported DOUBLE, calculated DOUBLE, units VARCHAR, agreement BOOLEAN, details VARCHAR",  # noqa: E501
    }

    def numeric(value: Any) -> float | None:
        try:
            result = float(value)
            return result if math.isfinite(result) else None
        except (ValueError, TypeError):
            return None

    db = duckdb.connect(str(results / "pilot.duckdb"))
    try:
        db.execute("BEGIN TRANSACTION")
        for name, table_rows in (("observations", observations), ("comparisons", checks)):
            db.execute(f"DROP TABLE IF EXISTS {name}")
            db.execute(f"CREATE TABLE {name} ({schemas[name]})")
            if table_rows:
                keys = list(table_rows[0])
                db.executemany(
                    f"INSERT INTO {name} VALUES ({','.join('?' for _ in keys)})",
                    [[numeric(row[k]) if k in ("reported", "calculated") else row[k] for k in keys] for row in table_rows],
                )
            for suffix, fmt in (("parquet", "PARQUET"), ("csv", "CSV, HEADER")):
                dest = str(results / f"{name}.{suffix}").replace("'", "''")
                db.execute(f"COPY {name} TO '{dest}' (FORMAT {fmt})")
        db.execute("COMMIT")
    finally:
        db.close()
    findings = results / "findings.csv"
    with findings.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=list(checks[0])
            if checks
            else [
                "id",
                "product",
                "stratum",
                "phase",
                "rule",
                "status",
                "reason",
                "reported",
                "calculated",
                "units",
                "agreement",
                "details",
            ],
        )
        writer.writeheader()
        writer.writerows(c for c in checks if c["status"] in ("contradiction", "candidate", "exploratory"))
    # Scores requiring expert judgment must be supplied with evidence, not inferred from
    # the mere existence of an exploratory check.
    scoring = summary.get("scores", {})
    weights = {"impact": 0.30, "verification": 0.25, "reproducibility": 0.20, "reach": 0.15, "feasibility": 0.10}
    ranked = []
    for product in PRODUCTS:
        evidence = scoring.get(product, {})
        if any(r.get("product") == product and r.get("state") == "done" for r in records) and all(
            isinstance(evidence.get(k), dict)
            and isinstance(evidence[k].get("score"), (int, float))
            and 0 <= evidence[k]["score"] <= 5
            and evidence[k].get("reason")
            for k in weights
        ):
            ranked.append((product, sum(weights[k] * evidence[k]["score"] for k in weights), evidence))
    ranked.sort(key=lambda r: (-r[1], r[0]))
    counts = {
        p: Counter(r.get("state", "pending") for r in records if r.get("product") == p and r.get("phase") != "expansion") for p in PRODUCTS
    }
    expansions = Counter(r.get("product") for r in records if r.get("phase") == "expansion" and r.get("state") == "done")
    status = Counter(c.get("status", "unknown") for c in checks)

    def esc(x: Any) -> str:
        return html.escape(str(x), quote=True)

    rows: list[str] = []
    for r in records:
        if not r.get("checks"):
            rows.append(
                f'<tr data-product="{esc(r.get("product", ""))}" data-phase="{esc(r.get("phase", ""))}" data-status="{esc(r.get("state", ""))}"><td>{esc(r.get("product"))}</td><td>{esc(r.get("phase"))}</td><td>{esc(r.get("state"))}</td><td>{esc(r.get("error") or "No comparisons")}</td><td>{esc(r.get("id"))}</td></tr>'  # noqa: E501
            )
        for c in r.get("checks", []):
            detail = json.dumps(
                {
                    "reason": c.get("reason"),
                    "reported": c.get("reported"),
                    "calculated": c.get("calculated"),
                    "units": c.get("units"),
                    "details": c.get("details"),
                    "files": r.get("names"),
                    "hashes": r.get("hashes"),
                },
                ensure_ascii=True,
                allow_nan=False,
            )
            replay = ".venv/bin/python scripts/research.py pilot verify --id " + shlex.quote(str(r.get("id", "")))
            if not r.get("replayable", True):
                replay = "Routine source evicted. Reacquisition required."
            rows.append(
                f'<tr data-product="{esc(r.get("product", ""))}" data-phase="{esc(r.get("phase", ""))}" data-status="{esc(c.get("status", ""))}"><td>{esc(r.get("product"))}</td><td>{esc(r.get("phase"))}</td><td>{esc(c.get("status"))}</td><td><details><summary>{esc(c.get("rule"))}</summary><pre>{esc(detail)}</pre><code>{esc(replay)}</code></details></td><td>{esc(r.get("id"))}</td></tr>'  # noqa: E501
            )

    def options(vals: Any) -> str:
        return "".join(f'<option value="{esc(v)}">{esc(v)}</option>' for v in sorted({v for v in vals if v}))

    coverage = "".join(
        f"<tr><td>{esc(LABELS[p])}</td><td>{counts[p].get('done', 0)}</td><td>{esc(summary.get('targets', {}).get(p, '—'))}</td><td>{sum(v for k, v in counts[p].items() if k != 'done')}</td><td>{expansions[p]}</td></tr>"  # noqa: E501
        for p in PRODUCTS
    )
    errors = esc(json.dumps(summary.get("errors", {}), ensure_ascii=True))
    ranking = "".join(
        f"<li>{esc(LABELS[p])}: {value:.2f}/5 — "
        + "; ".join(f"{esc(k)} {e[k]['score']}/5: {esc(e[k]['reason'])}" for k in weights)
        + "</li>"
        for p, value, e in ranked
    )
    unranked = ", ".join(LABELS[p] for p in PRODUCTS if p not in {x[0] for x in ranked})
    rank_html = (
        "<h2>Research Priorities</h2><p>Weighted scores use impact 30%, independent verification 25%, "
        "reproducibility 20%, reach 15%, and feasibility 10%. Each criterion requires a documented "
        "0–5 assessment. Results with insufficient evidence remain unranked.</p><ol>"
        + ranking
        + "</ol><p>Unranked: "
        + esc(unranked or "None")
        + ".</p>"
    )
    # Keep only one page of rows in the DOM. Data are static and remain offline.
    data = json.dumps(rows, ensure_ascii=True).replace("<", "\\u003c").replace("&", "\\u0026")
    from .findings import findings as product_findings
    from .findings import pages, timeline

    headline = "".join(f"<li>{esc(text)}</li>" for text in product_findings([r for r in records if r.get("phase") != "expansion"]))
    document = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Satellite Verification Pilot</title><style>body{{overflow-wrap:anywhere;font:16px system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#172333}}table{{border-collapse:collapse;width:100%;font-size:.9rem}}td,th{{border-bottom:1px solid #ccc;text-align:left;padding:.5rem;overflow-wrap:anywhere}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}select,input{{max-width:90%;margin:.4rem;padding:.4rem}}.scroll{{overflow:auto}}[hidden]{{display:none}}</style></head><body><h1>Satellite Verification Pilot</h1><p>{"Complete" if summary.get("complete") else "Partial"} study. Observation counts and individual comparison counts are reported separately. A discrepancy does not establish its cause or an operational impact.</p><h2>Core Findings</h2><ul>{headline}</ul><p><a href="Figures.pdf">Figures</a> · <a href="Executive-Summary.pdf">Decision Summary</a> · <a href="Technical-Report.pdf">Technical Report</a></p><h2>Observation Coverage</h2><div class="scroll"><table><thead><tr><th>Product</th><th>Completed</th><th>Target</th><th>Other States</th><th>Expansion Completed</th></tr></thead><tbody>{coverage}</tbody></table></div><p>Comparison outcomes {esc(dict(status))}. Source access issues {errors}.</p>{rank_html}<h2>Evidence and Results</h2><p>Run <code>.venv/bin/python scripts/research.py pilot verify</code> to check retained evidence. Individual detail shows filenames and hashes. An evicted input may require reacquisition.</p><label>Product <select id="product"><option value="">All Products</option>{options(r.get("product") for r in records)}</select></label><label>Phase <select id="phase"><option value="">All Phases</option>{options(r.get("phase") for r in records)}</select></label><label>Outcome <select id="status"><option value="">All Outcomes</option>{options([*(c.get("status") for c in checks), *(r.get("state") for r in records if not r.get("checks"))])}</select></label><label>Search <input id="search" type="search" placeholder="Filename, ID, or rule"></label><button id="prev">Previous</button><button id="next">Next</button><span id="page"></span><div class="scroll"><table><thead><tr><th>Product</th><th>Phase</th><th>Outcome</th><th>Comparison</th><th>Observation ID</th></tr></thead><tbody id="records"></tbody></table></div><script>const source={data}; const fields=['product','phase','status']; const controls=Object.fromEntries(fields.map(f=>[f,document.getElementById(f)])); const search=document.getElementById('search'); const table=document.getElementById('records'); const pageLabel=document.getElementById('page'); let page=0, matches=source; function show(){{const pages=Math.max(1,Math.ceil(matches.length/100));page=Math.min(page,pages-1);table.innerHTML=matches.slice(page*100,page*100+100).join('');pageLabel.textContent=` Page ${{page+1}} of ${{pages}} (${{matches.length}} result rows) `;}} function filter(){{page=0;const selected=fields.map(f=>[f,controls[f].value]).filter(([,v])=>v);const query=search.value.toLowerCase();matches=source.filter(row=>selected.every(([f,v])=>row.includes('data-'+f+'="'+v+'"')) && (!query || row.toLowerCase().includes(query)));show();}} fields.forEach(f=>controls[f].addEventListener('change',filter));search.addEventListener('input',filter);document.getElementById('prev').onclick=()=>{{page=Math.max(0,page-1);show()}};document.getElementById('next').onclick=()=>{{page++;show()}};show();</script></body></html>"""  # noqa: E501
    (out / "index.html").write_text(document, encoding="utf-8")

    def number(value: Any) -> float | None:
        try:
            value = float(value)
            return value if math.isfinite(value) else None
        except (ValueError, TypeError):
            return None

    # A single scientific comparison per figure prevents mixing units or populations.
    chart_rules = {
        "winds": ("winds.vector_count", "Calculated Good-Quality Records", "Reported Layer Count", "vectors"),
        "clouds": ("cloud.count.clear", "Calculated Clear Pixels", "Reported Clear Pixels", "pixels"),
        "landsat": ("landsat.pixel.preserved", "Observation", "Differing QA Pixels", "pixels"),
        "lightning": ("group_energy_sum", "Observation", "Maximum Absolute Group Energy Residual", "J"),
        "fire": ("fire_power_zero_minimum", "Reported Minimum (MW)", "Valid Grid Lower Bound", "MW"),
        "imerg": ("imerg.monthly_diagnostic", "Observation", "Maximum Absolute Monthly Residual", "mm"),
        "viirs": ("viirs.duplicate_records", "Observation", "Duplicate Records", "records"),
        "imagery": ("imagery.transform", "Band", "Maximum Absolute Residual", "native units"),
    }
    with PdfPages(out / "Figures.pdf") as pdf:
        timeline(pdf, records)
        for p in PRODUCTS:
            rule, xlabel, ylabel, unit = chart_rules[p]
            selected = comparable_core_checks(checks, p, rule)
            points: list[tuple[Any, Any, Any]] = []
            for c in selected:
                details = json.loads(c["details"])
                if p in ("winds", "clouds", "fire"):
                    x, y = (
                        (number(c["reported"]), number(c["calculated"]))
                        if p == "fire"
                        else (number(c["calculated"]), number(c["reported"]))
                    )
                elif p == "imagery":
                    x, y = number(details.get("band")), number(c["calculated"])
                elif p == "imerg":
                    x, y = len(points) + 1, number(details.get("max_absolute_residual_mm"))
                elif p == "viirs":
                    x, y = len(points) + 1, number(details.get("duplicates"))
                elif p == "landsat":
                    x, y = len(points) + 1, number(c["reported"])
                else:
                    x, y = len(points) + 1, number(c["calculated"])
                if x is not None and y is not None:
                    points.append((x, y, c["phase"]))
            fig, axes = plt.subplots(1, 2 if p == "imagery" else 1, figsize=(8, 4.7), squeeze=False)
            panels = list(axes[0])
            for idx, ax in enumerate(panels):
                visible = [v for v in points if p != "imagery" or ((v[0] <= 6) if idx == 0 else (v[0] >= 7))]
                if visible:
                    for phase in sorted({x[2] or "unknown" for x in visible}):
                        subset = [(x, y) for x, y, group in visible if (group or "unknown") == phase]
                        ax.scatter([x for x, _ in subset], [y for _, y in subset], s=12, alpha=0.65, label=phase)
                    if p in ("winds", "clouds"):
                        limit = max(max(x, y) for x, y, _ in visible)
                        ax.plot([0, limit], [0, limit], color="gray", linestyle="--", label="equal")
                    ax.set_xlabel(xlabel)
                    ax.set_ylabel(f"{ylabel} ({'reflectance' if idx == 0 else 'K'})" if p == "imagery" else f"{ylabel} ({unit})")
                    ax.legend(fontsize="small")
                else:
                    ax.text(0.5, 0.5, "No comparable data available", ha="center", va="center", transform=ax.transAxes)
                    ax.set_axis_off()
                ax.set_title(("Visible Bands" if idx == 0 else "Infrared Bands") if p == "imagery" else LABELS[p])
            fig.text(
                0.1,
                0.01,
                f"Rule: {rule} • {len(points)} plotted / {len(selected)} independently agreed core checks. Exploratory unless proved.",
                fontsize=7,
            )
            fig.tight_layout(rect=(0, 0.04, 1, 1))
            pdf.savefig(fig)
            plt.close(fig)
    pages(out, records, summary, LABELS, ranked, unranked)
    return {
        "observations": len(records),
        "comparisons": len(checks),
        "complete": bool(summary.get("complete")),
        "report": str(out / "index.html"),
    }
