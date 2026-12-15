# ruff: noqa: E501

"""Offline visualizations and an unsent, independently replayable briefing."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

import duckdb

from .archive import raw


def _db(folder: Path) -> duckdb.DuckDBPyConnection:
    db = duckdb.connect(str(folder / "audit.duckdb"), read_only=True)
    db.execute("set threads=2; set memory_limit='1GB'; set timezone='UTC'")
    return db


def _rows(cursor: Any) -> list[dict[str, Any]]:
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def _script_json(obj: Any) -> str:
    return json.dumps(obj, default=str, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")


def _save_figures(out: Path, rows: list[dict[str, Any]], scatter: list[dict[str, Any]], summary: dict) -> list[str]:
    os.environ.setdefault("MPLCONFIGDIR", str(out / ".mpl"))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    selected = [r for r in rows if r["quantity"] == "power" and r["stat"] == "minimum" and r["phase"] != "discovery"]
    names = [
        "Contradictions Over Time",
        "Reported and Calculated Values",
        "Raw Statistic Categories",
        "Satellite and Product Comparison",
        "Release Timeline",
        "Hypothesis Comparison",
    ]
    paths = []
    combined = PdfPages(out / "Figures.pdf")
    for i, name in enumerate(names):
        fig, ax = plt.subplots(figsize=(9, 4.5), constrained_layout=True)
        if i == 0:
            groups: dict[str, list[int]] = {}
            for row in selected:
                key = str(row["day"])
                c = groups.setdefault(key, [0, 0])
                if row["status"] in ("consistent", "contradictory"):
                    c[1] += row["n"]
                    c[0] += row["n"] if row["status"] == "contradictory" else 0
            x = sorted(groups)
            ax.plot(x, [groups[k][0] / groups[k][1] if groups[k][1] else math.nan for k in x], color="#a42f31")
            ax.set_ylabel("Contradictions / comparable checks")
            ax.tick_params(axis="x", labelrotation=45, labelsize=6)
            ax.xaxis.set_major_locator(plt.MaxNLocator(8))
        elif i == 1:
            points = scatter
            ax.scatter([r["raw"] for r in points], [r["calculated"] for r in points], s=5, alpha=0.4, color="#276b99")
            ax.set_xlabel("Reported value, MW")
            ax.set_ylabel("Calculated value, MW")
        elif i == 2:
            import numpy as np

            quantities = sorted({str(r["quantity"]) + " " + str(r["stat"]) for r in rows})
            categories = sorted({str(r["raw_classification"] or "unclassified") for r in rows})
            counts = np.zeros((len(quantities), len(categories)), dtype=np.int64)
            for row in rows:
                q = str(row["quantity"]) + " " + str(row["stat"])
                category = str(row["raw_classification"] or "unclassified")
                counts[quantities.index(q), categories.index(category)] += row["n"]
            if quantities and categories:
                image = ax.imshow(np.log10(counts + 1), aspect="auto", cmap="Blues")
                fig.colorbar(image, ax=ax, label="log10(checks + 1)")
                ax.set_yticks(range(len(quantities)), labels=quantities, fontsize=6)
                ax.set_xticks(range(len(categories)), labels=categories, rotation=45, ha="right", fontsize=7)
            else:
                ax.text(0.5, 0.5, "No data", ha="center")
        elif i == 3:
            by_product: dict[str, int] = {}
            for row in selected:
                key = row["satellite"] + " " + row["product"].removeprefix("ABI-L2-")
                by_product[key] = by_product.get(key, 0) + (row["n"] if row["status"] == "contradictory" else 0)
            keys = sorted(by_product)
            ax.bar(keys, [by_product[k] for k in keys], color="#a42f31")
            ax.tick_params(axis="x", rotation=45, labelsize=7)
            ax.set_ylabel("Contradictory checks")
        elif i == 4:
            from textwrap import fill

            releases = summary.get("releases") or []
            if isinstance(releases, list):
                releases = [r for r in releases if isinstance(r, dict) and r.get("utc")]
                dates = [str(r["utc"])[:10] for r in releases]
                labels = [fill(str(r.get("name", "Release")), 28) for r in releases]
                if releases:
                    ax.scatter(dates, range(len(dates)), color="#276b99")
                    ax.set_yticks(range(len(dates)), labels=labels, fontsize=6)
                    ax.tick_params(axis="x", rotation=45, labelsize=6)
                    ax.set_xlabel("Release Date (UTC)")
                else:
                    ax.text(0.5, 0.5, "No documented releases", ha="center")
        else:
            from textwrap import fill

            cases = (summary.get("hypotheses") or {}).get("cases", {})
            mechanisms = (
                "correct",
                "zero_initialized",
                "unwritten_zero",
                "background_zero",
                "missing_minus_nine",
                "zero_sentinel",
                "parallel_empty_block",
                "alternate_eligibility",
            )
            names_by_mechanism = [fill(m.replace("_", " ").title(), 19) for m in mechanisms]
            columns = [fill(str(c).replace("_", " ").title(), 14) for c in cases]
            cells = [["—" if cases[c].get(m) is None else str(cases[c][m]) for c in cases] for m in mechanisms]
            ax.axis("off")
            if cases:
                table = ax.table(cellText=cells, rowLabels=names_by_mechanism, colLabels=columns, loc="center", cellLoc="center")
                table.auto_set_font_size(False)
                table.set_fontsize(6)
                table.scale(1, 1.35)
            else:
                ax.text(0.5, 0.5, "No hypothesis results", ha="center")
        ax.set_title(name)
        path = out / f"figure-{i + 1}.pdf"
        fig.savefig(path)
        combined.savefig(fig)
        plt.close(fig)
        paths.append(str(path))
    combined.close()
    return paths


def _narrative(rows: list[dict[str, Any]], summary: dict) -> str:
    periods = {"before": [0, 0], "after": [0, 0]}
    for row in rows:
        if row.get("study") != "may-2025" or row.get("quantity") != "power" or row.get("stat") != "minimum":
            continue
        phase, status = row.get("phase"), row.get("status")
        if phase in periods and status in ("consistent", "contradictory"):
            periods[phase][1] += row["n"]
            if status == "contradictory":
                periods[phase][0] += row["n"]
    if not all(value[1] for value in periods.values()):
        return "Comparable before-and-after power-minimum results are not yet available."
    before, after = periods["before"], periods["after"]
    return (
        f"Among comparable May fire power minima, {before[0]:,} of {before[1]:,} were contradictory before "
        f"the rollout and {after[0]:,} of {after[1]:,} afterward. Discovery observations and inconclusive "
        "checks are excluded. Conclusions depend on the selected interpretation and do not establish the cause."
    )


def _coverage_note(summary: dict[str, Any]) -> str:
    coverage = summary.get("coverage", {})
    if "missing_daily_bands" not in coverage:
        return "Daily sampling coverage has not been verified."
    return (
        f"Daily sampling windows without a selection: {len(coverage['missing_daily_bands']):,}. "
        f"Quarantined files excluded from calculations: {len(coverage['quarantine']):,}."
    )


def _appendix(summary: dict) -> dict[str, list[str]]:
    """Give the offline viewer and the printable appendix the same evidence."""
    a = summary.get("analysis", {})
    if not isinstance(a, dict):
        return {}
    controls = []
    for c in a.get("contrasts", []):

        def ratio(group: dict) -> str:
            return f"{group['contradictory']:,}/{group['comparable']:,}"

        guide = c["profiles"]["guide_status"]
        interval = c["daily_bootstrap"].get("interval")
        uncertainty = " to ".join(f"{x:+.1%}" for x in interval) if interval else "not estimable"
        controls.append(
            f"{c['satellite']} {c['product']} • {c['cutoff']} — Before {ratio(c['primary']['before'])}, "
            f"after {ratio(c['primary']['after'])}. April and June controls {ratio(c['controls']['-28'])} and {ratio(c['controls']['28'])}. "
            f"Guide sensitivity after rollout {ratio(guide['after'])}. UTC-day bootstrap interval for rate change {uncertainty}."
        )
    raw_lines = [
        f"{d['quantity'].capitalize()} {d['phase']} deployment • {d['raw_zero']:,} zero and {d['raw_minus_nine']:,} minus-nine minima in {d['total']:,} files."
        for d in a.get("raw_minima", [])
    ]
    later = []
    for t in a.get("transitions", []):
        recovery = t.get("sustained_recovery")
        later.append(
            f"{t['satellite']} {t['product']} • Last sampled contradiction {t['last_contradiction'] or 'none'}. "
            + (f"Sustained recovery from {recovery['start']}." if recovery else "No sustained recovery established.")
        )
    matched = a.get("environmental", [])
    environment = [
        f"{d['satellite']} {d['quantity'].replace('_', ' ')} ({d['period']}) • {d['raw_zero']} zero and {d['invalid']} invalid or absent minima among {d['total']} sampled files."
        for d in matched
    ]
    return {
        "Deployment Timeline": [
            f"{r['satellite']} • {r['utc']} • {r['name']}"
            for r in summary.get("releases", [])
            if isinstance(r, dict) and all(k in r for k in ("name", "utc", "satellite"))
        ],
        "Fire Statistics and Controls": controls,
        "Raw Minima": raw_lines,
        "Environmental Comparisons": environment,
        "Follow-Up Through the Frozen End Date": later,
        "Competing Explanations": [
            "A minimum initialized at zero can reproduce positive singletons with reported zero. An unwritten scalar or inclusion of background zeros can do the same. A negative sentinel in area also appeared before deployment. None identifies the producer’s code path.",
            "The zero-as-missing profile removes the numerical claim by assumption. It cannot establish a change in NOAA policy.",
        ],
        "Methods and Limits": [
            _coverage_note(summary),
            "Each fraction counts contradictions among comparable minima. The original survey is excluded. GOES-19 delivery was interrupted during deployment. Scan starts determine periods. The study summary includes crossing-scan sensitivity and placebo controls.",
            "The later September 2025 guide is a retrospective sensitivity check. A zero is outside its power minimum range, while the sampled file attributes permit zero. Unavailable values remain visible as raw observations.",
            "The bootstrap resamples UTC days and omits the split deployment day. It measures variation within the observed period. A constant rate can give a zero-width interval. Samples cannot establish continuous coverage or a cause.",
            "Environmental retrieval populations can differ from quality-flag-zero grids. Land and water aerosol values are separate. Reported zero and invalid categories may overlap.",
        ],
    }


def report(root: Path, folder: Path, summary: dict) -> dict:
    """Render aggregates and provide filterable, offline inspection and exports."""
    del root
    out = folder / "report"
    out.mkdir(parents=True, exist_ok=True)
    (out / "figures.json").unlink(missing_ok=True)
    with _db(folder) as db:
        aggregate = _rows(
            db.execute("""select cast(start_utc as date)::varchar as "day", study, satellite, product, quantity, stat,
          phase, status, guide_status, zero_missing_status, alternative_status, raw_classification, count(*) n, avg(case when isfinite(raw) then raw end) raw,
          avg(case when isfinite(calculated) then calculated end) calculated
          from fields group by all order by "day", satellite, product, quantity, stat, phase, status""")
        )
        scatter = _rows(
            db.execute("""select raw,calculated from fields where quantity='power' and stat='minimum'
          and phase<>'discovery' and isfinite(raw) and isfinite(calculated) and status in ('consistent','contradictory')
          order by hash(sha) limit 10000""")
        )
        total = db.execute("select count(*) from fields").fetchall()[0][0]
        db.sql("select * from fields").write_csv(str(out / "results.csv"), header=True)
        db.sql("select * from fields").write_parquet(str(out / "results.parquet"), compression="zstd")
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str, allow_nan=False))
    _save_figures(out, aggregate, scatter, summary)
    narrative = _narrative(aggregate, summary)
    # Scripts and styles are embedded so the report works over file:// without a server.
    document = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TitanSkies Satellite Statistics Audit</title><style>body{font:16px system-ui;margin:auto;max-width:1100px;padding:1rem;color:#18222c}
details{padding:.9rem 0;border-top:1px solid #d8e0e6}summary{cursor:pointer;font-weight:600}body{overflow-wrap:anywhere}select{max-width:100%}label{max-width:95%;display:inline-block;margin:.4rem}select{padding:.4rem}svg{width:100%;height:260px;border:1px solid #ccd6dc}table{border-collapse:collapse;width:100%}
th,td{text-align:left;border-bottom:1px solid #ddd;padding:.35rem}small{color:#4a5966}</style></head><body>
<h1>TitanSkies Satellite Statistics Audit</h1>PARTIAL<p>FINDINGS</p><p>Results describe checks under stated assumptions. Consistency does not establish that a fire occurred. A deployment association cannot establish a software cause.</p>
<p><a href="summary.json">Study Summary</a> · <a href="results.csv">CSV</a> · <a href="results.parquet">Parquet</a> · <a href="Figures.pdf">Printable Figures</a></p>
<div id="filters"></div><label>Interpretation <select id="profile"><option value="status">File Metadata</option><option value="guide_status">NOAA Guide</option><option value="zero_missing_status">Zero Unavailable</option><option value="alternative_status">Alternative Eligibility</option></select></label><label>From <input type="date" id="from"></label><label>Through <input type="date" id="through"></label><p id="coverage"></p><h2>Verification History</h2><p>Contradictory checks as a fraction of comparable checks. Empty days are omitted.</p>
<svg id="chart" role="img" aria-label="Daily fraction of contradictory checks"></svg><h2>Results by Status</h2><table><thead><tr><th>Status</th><th>Checks</th></tr></thead><tbody id="table"></tbody></table>
<h2>Additional Figures</h2><ul><li><a href="figure-1.pdf">Contradictions Over Time</a></li><li><a href="figure-2.pdf">Reported and Calculated Values</a></li><li><a href="figure-3.pdf">Raw Statistic Categories</a></li><li><a href="figure-4.pdf">Satellite and Product Comparison</a></li><li><a href="figure-5.pdf">Release Timeline</a></li><li><a href="figure-6.pdf">Hypothesis Comparison</a></li></ul>
<p>Figures 1, 2 and 4 show fire power minima. Figure 2 displays up to 10,000 individual observations in MW, sampled deterministically by source hash. Figures 3, 5 and 6 summarize all available audit data.</p><h2>Coverage and Methods</h2><p>The full study manifest and coverage information are available in the study summary. Counts exclude discovery observations by default. Changes in reported values do not determine their cause.</p><small>Files and results remain local.</small>
<script>const data=DATA;const dimensions=['satellite','product','quantity','stat','phase'];const controls={};const filters=document.getElementById('filters');
for(const d of dimensions){const label=document.createElement('label');label.textContent=d[0].toUpperCase()+d.slice(1)+' ';const select=document.createElement('select');
const all=document.createElement('option');all.value='';all.textContent=d==='phase'?'All Except Discovery':'All';select.append(all);for(const x of [...new Set(data.map(r=>r[d]))].sort()){const opt=document.createElement('option');opt.value=x;opt.textContent=x.includes('ABI-')||x.startsWith('G1')?x:x.replaceAll('_',' ').replace(/(^| )([a-z])/g,m=>m.toUpperCase());select.append(opt)}
if(d==='quantity'&&[...select.options].some(o=>o.value==='power'))select.value='power';if(d==='stat'&&[...select.options].some(o=>o.value==='minimum'))select.value='minimum';select.addEventListener('change',draw);controls[d]=select;label.append(select);filters.append(label)}
for(const id of ['from','through','profile'])document.getElementById(id).addEventListener('change',draw);
function draw(){const from=document.getElementById('from').value,to=document.getElementById('through').value;const rows=data.filter(r=>(!from||r.day>=from)&&(!to||r.day<=to)&&(controls.phase.value||r.phase!=='discovery')&&dimensions.every(d=>!controls[d].value||r[d]===controls[d].value));const total=rows.reduce((a,r)=>a+r.n,0);document.getElementById('coverage').textContent=total.toLocaleString()+' checks selected';
const counts={};const days={};const profile=document.getElementById('profile').value;for(const r of rows){const status=r[profile]||'unavailable';counts[status]=(counts[status]||0)+r.n;if(!days[r.day])days[r.day]=[0,0];if(status==='consistent'||status==='contradictory'){days[r.day][1]+=r.n;if(status==='contradictory')days[r.day][0]+=r.n}}
const body=document.getElementById('table');body.replaceChildren();for(const [key,value] of Object.entries(counts).sort()){const tr=document.createElement('tr');for(const v of [key.replaceAll('_',' ').replace(/(^| )([a-z])/g,m=>m.toUpperCase()),value.toLocaleString()]){const td=document.createElement('td');td.textContent=v;tr.append(td)}body.append(tr)}
const svg=document.getElementById('chart');svg.replaceChildren();svg.setAttribute('viewBox','0 0 1000 260');const dates=Object.keys(days).filter(d=>days[d][1]).sort();if(!dates.length){svg.style.display="none";return}svg.style.display="block";
const ns='http://www.w3.org/2000/svg',poly=document.createElementNS(ns,'polyline');poly.setAttribute('fill','none');poly.setAttribute('stroke','#9a262c');poly.setAttribute('stroke-width','3');poly.setAttribute('points',dates.map((d,i)=>(40+920*(Date.parse(d)-Date.parse(dates[0]))/Math.max(1,Date.parse(dates.at(-1))-Date.parse(dates[0])))+','+(230-200*days[d][0]/days[d][1])).join(' '));svg.append(poly);
if(dates.length===1){const dot=document.createElementNS(ns,'circle');dot.setAttribute('cx','40');dot.setAttribute('cy',230-200*days[dates[0]][0]/days[dates[0]][1]);dot.setAttribute('r','6');dot.setAttribute('fill','#9a262c');svg.append(dot)}
for(const [x,y,t] of [[40,250,dates[0]],[800,250,dates[dates.length-1]],[3,34,'100%'],[8,232,'0%']]){const el=document.createElementNS(ns,'text');el.setAttribute('x',x);el.setAttribute('y',y);el.textContent=t;svg.append(el)}}draw();</script></body></html>"""
    import html

    appendix = "".join(
        "<details><summary>"
        + html.escape(title)
        + "</summary>"
        + "".join("<p>" + html.escape(line) + "</p>" for line in lines)
        + "</details>"
        for title, lines in _appendix(summary).items()
        if lines
    )
    document = document.replace("<h2>Additional Figures", appendix + "<h2>Additional Figures")
    partial_banner = '<p role="alert"><strong>PARTIAL PREVIEW — STUDY INCOMPLETE</strong></p>' if summary.get("partial") else ""
    document = document.replace("PARTIAL", partial_banner, 1).replace("FINDINGS", html.escape(narrative), 1)
    (out / "index.html").write_text(document.replace("const data=DATA", "const data=" + _script_json(aggregate), 1))
    (out / "figures.json").write_text(json.dumps(_figure_hashes(out), sort_keys=True))
    return {"path": str(out / "index.html"), "checks": total, "groups": len(aggregate), "figures": 6}


def _hash(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _figure_hashes(folder: Path) -> dict[str, str]:
    return {f"figure-{i}.pdf": _hash(folder / f"figure-{i}.pdf") for i in range(1, 7)}


def _validate_figures(report_dir: Path, summary: dict[str, Any]) -> None:
    receipt = report_dir / "figures.json"
    if not receipt.is_file() or json.loads((report_dir / "summary.json").read_text()) != summary:
        raise ValueError("Missing or stale report, rerun report")
    if json.loads(receipt.read_text()) != _figure_hashes(report_dir):
        raise ValueError("Report figures changed, rerun report")


def _pdf(path: Path, title: str, body: str) -> None:
    import textwrap

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    lines = []
    for paragraph in body.splitlines():
        lines.extend(textwrap.wrap(paragraph, 95) or [""])
    with PdfPages(path) as pdf:
        for start in range(0, max(len(lines), 1), 55):
            fig, ax = plt.subplots(figsize=(8.5, 11))
            ax.axis("off")
            ax.text(0.04, 0.97, title, fontsize=14, weight="bold", va="top")
            ax.text(0.04, 0.92, "\n".join(lines[start : start + 55]), fontsize=8, va="top", family="monospace")
            pdf.savefig(fig)
            plt.close(fig)


def _build_package(root: Path, folder: Path, summary: dict, out: Path) -> dict:
    """Build a package in a fresh, unpublished staging directory."""
    from .audit_replay import inspect

    examples_dir = out / "examples"
    examples_dir.mkdir(exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("audit_replay.py"), out / "reproduce.py")
    with _db(folder) as db:
        columns = "study,satellite,product,phase,status,url,sha,start_utc,raw,count,calculated,quantity,stat"
        base = "from fields where quantity='power' and stat='minimum'"
        candidates = _rows(
            db.execute(f"""select {columns},
          row_number() over(partition by satellite,product,phase,status order by start_utc,sha) rank
          {base} and count=1 and calculated>75 and raw is not null and status in ('consistent','contradictory')
          qualify rank=1 order by start_utc limit 32""")
        )
        # Deployment boundary, zero populations, invalid scalar sentinels,
        # environmental controls and any later release samples.
        for where in [
            "quantity='power' and stat='minimum' and phase in ('before','after','discovery')",
            "study='may-2025' and quantity='power' and stat='minimum' and start_utc between timestamptz '2025-05-21 16:00:00+00' and timestamptz '2025-05-21 19:00:00+00'",
            "quantity='power' and stat='minimum' and count=0",
            "quantity='temperature' and stat='minimum' and raw=0",
            "quantity='area' and stat='minimum' and raw=-9",
            "study in ('environment','environmental-pilot') and stat='minimum'",
            "phase in ('release','expansion') and stat='minimum'",
        ]:
            candidates.extend(
                _rows(
                    db.execute(f"""select {columns},
              row_number() over(partition by satellite,product,phase order by
              abs(epoch(start_utc)-epoch(timestamptz '2025-05-21 17:15:00+00')),sha) rank
              from fields where {where} qualify rank=1 limit 16""")
                )
            )
        if not candidates:
            candidates = _rows(db.execute(f"select {columns} {base} and raw is not null order by start_utc limit 12"))
        findings = _rows(
            db.execute("""select satellite,product,phase,status,count(*) checks from fields
          where study='may-2025' and quantity='power' and stat='minimum' and phase in ('before','after') group by all order by 1,2,3,4""")
        )
    examples, missing = [], []
    seen = set()
    for row in candidates:
        sha = row["sha"]
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError("Invalid source SHA-256")
        if sha in seen:
            continue
        seen.add(sha)
        source = raw(root, sha)
        if not source.is_file():
            missing.append(sha)
            continue
        if _hash(source) != sha:
            raise ValueError(f"Input hash mismatch: {sha}")
        target = examples_dir / (sha + ".nc")
        shutil.copyfile(source, target)
        observed = inspect(target)
        # Compare known unscaled scalar fields against the recorded audit value.
        fire_suffix = {"power": "radiative_power", "temperature": "temperature", "area": "area"}
        env_fields = {
            "ABI-L2-LSTF": "lst",
            "ABI-L2-SSTF": "sea_surface_temp",
            "ABI-L2-ACHAF": "cloud_top_height",
            "ABI-L2-ACHTF": "cloud_top_temperature",
            "ABI-L2-RRQPEF": "rainfall_rate",
        }
        field = None
        if row["quantity"] in fire_suffix and row["stat"] in ("minimum", "maximum", "mean", "standard_deviation"):
            field = f"{row['stat']}_fire_{fire_suffix[row['quantity']]}"
        elif row["product"] == "ABI-L2-LSTF" and row["stat"] in ("minimum", "maximum", "mean"):
            prefix = {"minimum": "min", "maximum": "max", "mean": "mean"}[row["stat"]]
            field = f"{prefix}_lst"
        elif row["product"] in env_fields and row["stat"] in ("minimum", "maximum", "mean"):
            field = f"{row['stat']}_{env_fields[row['product']]}"
        if field in observed["scalars"] and row["raw"] is not None and observed["scalars"][field] != row["raw"]:
            raise ValueError(f"Original scalar differs from audit row: {sha}")
        examples.append(
            {
                "file": str(target.relative_to(out)),
                "source": {k: str(row[k]) for k in ("url", "satellite", "product", "phase", "status", "start_utc", "quantity", "stat")},
                "observed": observed,
            }
        )
    if missing:
        raise FileNotFoundError(f"Selected original examples are missing: {', '.join(missing)}")
    if summary.get("partial") is False:
        coverage = {
            (r["satellite"], r["product"], r["phase"])
            for r in candidates
            if r["sha"] in seen
            and r["study"] == "may-2025"
            and r["quantity"] == "power"
            and r["stat"] == "minimum"
            and r["phase"] in ("before", "after")
        }
        required = {
            (sat, product, phase) for sat in ("G18", "G19") for product in ("ABI-L2-FDCC", "ABI-L2-FDCF") for phase in ("before", "after")
        }
        if not required <= coverage:
            raise ValueError(f"Missing May satellite, sector or period examples: {sorted(required - coverage)}")
        singletons = {
            r["phase"]
            for r in candidates
            if r["study"] == "may-2025"
            and r["quantity"] == "power"
            and r["stat"] == "minimum"
            and r["count"] == 1
            and r["calculated"] is not None
            and r["calculated"] > 75
            and r["status"] in ("consistent", "contradictory")
        }
        if not {"before", "after"} <= singletons:
            raise ValueError("Missing valid-range singleton examples from before and after deployment")
    (out / "examples.json").write_text(json.dumps(examples, indent=2, allow_nan=False))
    inquiry = """# Draft Inquiry to NOAA

This draft has not been sent. Our local audit finds numerical discrepancies under the documented interpretation. See the technical report for observations, controls and uncertainty.

1. Did DO.15.00.00 change the calculation or serialization of fire summary statistics?
2. Was zero intentionally introduced as a sentinel for any minimum?
3. Did common statistical processing, initialization or packaging change?
4. Which product guide or file attributes govern eligibility and valid ranges?
5. Has NOAA identified or corrected this behavior, and in which release?
6. Is historical reprocessing planned?

The attached evidence does not establish that a fire occurred or prove the cause of a discrepancy.
"""
    (out / "Draft-Inquiry.md").write_text(inquiry)
    (out / "Reproduction-Instructions.md").write_text(
        "# Reproduction Instructions\n\nInstall the listed dependencies, then run `python reproduce.py` from this directory. The script reads only packaged original files and compares independent HDF5 values with the manifest. The grid minimum is not an eligible-population proof.\n"
    )
    (out / "requirements.txt").write_text("h5py>=3.13,<4\nnumpy>=2,<3\n")
    sources = [
        {"name": "NOAA DO.15.00.00 notice", "url": "https://ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1515.html"},
        {
            "name": "NOAA product guide, version 3.0",
            "url": "https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf",
        },
    ]
    sources += summary.get("sources", []) if isinstance(summary.get("sources"), list) else []
    (out / "sources.json").write_text(json.dumps(sources, indent=2, default=str))
    (out / "study-summary.json").write_text(json.dumps(summary, indent=2, default=str, allow_nan=False))
    results_dir = out / "results"
    results_dir.mkdir(exist_ok=True)
    with (results_dir / "power-minimum-counts.csv").open("w", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=["satellite", "product", "phase", "status", "checks"])
        writer.writeheader()
        writer.writerows(findings)
    finding_lines = [f"{r['satellite']} {r['product']} {r['phase']} {r['status']}: {r['checks']} checks" for r in findings]
    finding_text = "\n".join(finding_lines) if finding_lines else "No power-minimum results are available."
    partial_label = "PARTIAL PREVIEW — STUDY INCOMPLETE\n\n" if summary.get("partial") else ""
    before = [r for r in findings if r["phase"] == "before" and r["status"] in ("consistent", "contradictory")]
    after = [r for r in findings if r["phase"] == "after" and r["status"] in ("consistent", "contradictory")]
    narrative = (
        f"Comparable power minima: before {sum(r['checks'] for r in before if r['status'] == 'contradictory')} "
        f"contradictory of {sum(r['checks'] for r in before)}; after "
        f"{sum(r['checks'] for r in after if r['status'] == 'contradictory')} of {sum(r['checks'] for r in after)}. "
        "Inconclusive and discovery observations are excluded. Interpretation assumptions apply."
    )
    _pdf(
        out / "Executive-Summary.pdf",
        "TitanSkies Satellite Statistics Audit",
        f"{partial_label}{narrative}\n\nPower minimum checks, excluding discovery\n{finding_text}\n\nExamples available: {len(examples)}. "
        f"{_coverage_note(summary)} The software cause is not established.",
    )
    sections = [
        partial_label + narrative,
        "Power minimum results, excluding discovery",
        finding_text,
        "Methods: findings use documented interpretation profiles, count reconciliation and independent readers.",
        "Association with a release does not establish a software cause. See study-summary.json for full coverage.",
        "Reported and calculated values can have different eligibility and rounding assumptions.",
        "The original files, source hashes, figures and offline reproduction script accompany this report.",
    ]
    for title, lines in _appendix(summary).items():
        if lines:
            sections.extend([title, *lines])
    _pdf(out / "Technical-Report.pdf", "Technical Report", "\n\n".join(sections))
    report_dir = folder / "report"
    if summary.get("partial") is False:
        _validate_figures(report_dir, summary)
    if report_dir.exists():
        figures = out / "figures"
        figures.mkdir(exist_ok=True)
        for pdf in (report_dir / f"figure-{i}.pdf" for i in range(1, 7)):
            shutil.copyfile(pdf, figures / pdf.name)
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS")
    (out / "SHA256SUMS").write_text("".join(f"{_hash(p)}  {p.relative_to(out)}\n" for p in files))
    return {"path": str(out), "examples": len(examples), "missing_examples": missing, "sent": False}


def _verify_dir(out: Path) -> dict:
    """Verify every package checksum and independently replay original examples."""
    manifest = out / "SHA256SUMS"
    if not manifest.is_file():
        return {"passed": False, "reason": "Package has not been generated"}
    listed = set()
    for line in manifest.read_text().splitlines():
        expected, relative = line.split("  ", 1)
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts or path in listed:
            raise ValueError("Invalid manifest path")
        listed.add(path)
        source = out / path
        if not source.resolve().is_relative_to(out.resolve()) or source.is_symlink() or not source.is_file() or _hash(source) != expected:
            raise ValueError(f"Package hash mismatch: {path}")
    actual = {p.relative_to(out) for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS"}
    if listed != actual:
        raise ValueError("Package file inventory differs from manifest")
    trusted = Path(__file__).with_name("audit_replay.py").resolve()
    if (out / "reproduce.py").read_bytes() != trusted.read_bytes():
        raise ValueError("Untrusted replay implementation")
    result = subprocess.run([sys.executable, "-I", str(trusted), str(out.resolve())], cwd=out, capture_output=True, text=True, check=False)
    examples = json.loads((out / "examples.json").read_text())
    return {
        "passed": result.returncode == 0 and bool(examples),
        "examples": len(examples),
        "stdout": result.stdout,
        "stderr": result.stderr,
        "manifest_files": len(listed),
    }


def package(root: Path, folder: Path, summary: dict) -> dict:
    """Build, independently verify and atomically publish a fresh package."""
    stage = Path(tempfile.mkdtemp(prefix=".noaa-briefing-", dir=folder))
    pointer = folder / "noaa-briefing"
    temporary_link = folder / (".noaa-pointer-" + uuid.uuid4().hex)
    previous_dir = None
    try:
        result = _build_package(root, folder, summary, stage)
        verification = _verify_dir(stage)
        if not verification["passed"]:
            raise ValueError("Independent package replay failed: " + verification.get("stderr", ""))
        temporary_link.symlink_to(stage.name, target_is_directory=True)
        if pointer.exists() and not pointer.is_symlink():
            previous_dir = folder / (".noaa-previous-" + uuid.uuid4().hex)
            os.replace(pointer, previous_dir)
        try:
            os.replace(temporary_link, pointer)
        except Exception:
            if previous_dir is not None:
                os.replace(previous_dir, pointer)
            raise
        result["path"] = str(pointer)
        result["verification"] = verification
        return result
    except Exception:
        if temporary_link.is_symlink():
            temporary_link.unlink()
        shutil.rmtree(stage, ignore_errors=True)
        raise


def verify(root: Path, folder: Path, summary: dict) -> dict:
    del root, summary
    return _verify_dir(folder / "noaa-briefing")
