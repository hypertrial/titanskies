"""Atomic, local research snapshots with compact offline tables and original examples."""

from __future__ import annotations

import csv
import json
import os
import tempfile
import textwrap
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from html import escape
from pathlib import Path

import duckdb

from research.protocol import sha

from . import analysis, diagnostics, downstream, evaluate, evidence, figures, footprint, pairing, pipeline, quality, store


def write_table(out: Path, name: str, columns: list[str], rows: Iterable[Iterable[object]]) -> None:
    p = out / (name + ".csv")
    with p.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(columns)
        w.writerows(rows)
    with duckdb.connect(config={"threads": 2, "memory_limit": "384MB"}) as db:
        relation = db.read_csv(str(p), header=True, sample_size=-1, auto_type_candidates=["BIGINT", "DOUBLE", "VARCHAR"])
        relation.write_parquet(str(out / (name + ".parquet")), compression="zstd")


def exports(out: Path, root: Path, rows: list[dict], pairs: list[dict], ground: dict) -> None:
    keys = (
        "sat product start end created phase seen superseded agreement version mean masked volume_state closest proof_status reconciled"
    ).split()
    cols = (
        "wet_mean all_mean threshold_mean wet_stddev all_stddev threshold_stddev all_count wet_count threshold_count threshold_sum".split()
    )
    write_table(
        out,
        "scans",
        keys + cols + ["url", "sha256", "certificate", "result_digest"],
        ([r[k] for k in keys] + [r["metrics"][k] for k in cols] + [r["url"], r["sha"], r["certificate"], r["seal"]] for r in rows),
    )
    write_table(
        out,
        "measurements",
        ["sha256", "field", "raw", "calculated", "masked", "status", "enterprise_bit0_alternative"],
        (
            (r["sha"], f["name"], f["raw"], f["calculated"], f["masked"], f["status"], f.get("bit0_alternative"))
            for r in rows
            for f in r["fields"]
        ),
    )
    checked = quality.load(root)
    write_table(
        out,
        "flags",
        ["sha256", "attribute", "raw", "fraction", "percentage", "independent_count", "denominator"],
        (
            (
                r["sha"],
                key,
                f["raw"],
                f["fraction"],
                f["percentage"],
                checked.get(r["sha"], {}).get("counts", {}).get(key),
                checked.get(r["sha"], {}).get("valid"),
            )
            for r in rows
            for key, f in r["quality_percentages"].items()
        ),
    )
    write_table(
        out,
        "maps",
        ["sat", "start", "kind", "status", "reader_agreement", "common_valid", "interior", "bias", "mae", "rmse", "legacy", "enterprise"],
        (
            (
                p["sat"],
                p["start"],
                p["kind"],
                p["status"],
                p["agreement"],
                p.get("counts", {}).get("common_valid"),
                p.get("counts", {}).get("common"),
                *[p.get("intensity_mm_per_hour", {}).get(k) for k in ("bias", "mae", "rmse")],
                p["legacy"],
                p["enterprise"],
            )
            for p in pairs
        ),
    )
    measures = "valid_points above_guidance mean_ratio comparison_points bias_mm mae_mm rmse_mm hits misses false_alarms".split()
    write_table(
        out,
        "cases",
        ["region", "time", "kind", "phase", "hours", "product"] + measures,
        (
            [case["case"][k] for k in ("region", "time", "kind", "phase")] + [hours, kind] + [v.get(k) for k in measures]
            for case in ground.get("cases", [])
            for hours, details in case["comparisons"].items()
            for kind, v in details.items()
        ),
    )
    with store.db(root) as c:
        write_table(
            out,
            "coverage",
            ["product", "sat", "slot", "phase", "url", "sha256", "status"],
            c.execute(
                """
        select t.product,t.sat,t.slot,t.phase,t.url,r.sha,
          case when t.url is null then 'unlisted' when r.url is null then 'unprocessed'
          when json_extract(result,'$.agreement') then 'agreed' else 'reader_disagreement' end
          from slots t left join results r on t.url=r.url and r.policy=? order by slot,sat,product""",
                (evaluate.policy(),),
            ),
        )
        write_table(
            out,
            "sources",
            ["url", "sha256", "size", "category", "retained"],
            c.execute("select url,sha,size,category,resident from assets"),
        )
        write_table(out, "issues", ["source", "error"], c.execute("select id,detail from issues"))


def narrative(data: dict) -> list[tuple[str, str]]:
    cov = data["coverage"]
    census = data["census"]

    def total(side: str, key: str) -> int:
        return sum(x[side]["all"][key] for x in census.values())

    before, after = total("before", "agree"), total("after", "agree")

    def fit(side: str, k: str) -> int:
        return sum(x[side]["all"]["closest"].get(k, 0) for x in census.values())

    def vol(k: str) -> int:
        return sum(x["after"]["all"]["total"].get(k, 0) for x in census.values())

    confirmation = data["comparisons"]["rollout"]
    hidden = sum(x["after"]["strict_holdout"] for x in confirmation.values())
    matched = sum(x["after"]["closest"].get("all_mean", 0) for x in confirmation.values())
    times = " ".join(
        f"{sat} first resembled the all-pixel calculation at {x['first_all'][11:19]} UTC." for sat, x in census.items() if x["first_all"]
    )
    cases = data["ground"].get("cases", [])
    locations = sum(c["comparisons"]["6"]["radar"]["valid_points"] for c in cases)
    high = sum(c["comparisons"]["6"][product]["above_guidance"] for c in cases for product in ("radar", "legacy", "enterprise"))
    gauges = sum(c["gauge"]["status"] == "available" for c in cases)
    held = f"That pattern repeated in {matched:,} of {hidden:,} held-out post-rollout scans. " if hidden else "Holdout pending. "
    gaps = sum(p["expected"] - p["listed"] for p in cov["phases"])
    discrepancies = len(data["comparisons"]["count_anomalies"])
    return [
        (
            "What Changed on May 21, 2025?",
            f"In the 28-day sample, {fit('before', 'wet_mean'):,} of {before:,} earlier means were "
            f"closest to the average over positive rates below 100 mm/h. "
            f"After deployment, {fit('after', 'all_mean'):,} of {after:,} were closest to the average including dry locations. "
            f"{held}"
            f"A closest match is an exploratory comparison.",
        ),
        (
            "When Did It Change?",
            times
            + " The expected GOES-19 scan at 17:40 UTC falls within a documented delivery outage. The exact processing change is unknown.",
        ),
        (
            "What Could a Reader See?",
            f"The default netCDF4 reader masked {total('before', 'masked'):,} "
            f"earlier averages and {total('after', 'masked'):,} later averages. "
            f"Among post-rollout totals, {vol('missing'):,} used a fill marker and {vol('nonfinite'):,} "
            f"had a nonfinite value. Neither is zero rainfall.",
        ),
        (
            "What Has Been Proved?",
            f"{discrepancies:,} legacy files had unreconciled retrieval counts. Rounding can hide light rain in encoded zeros, "
            "so the precise eligible population remains uncertain. "
            "The earlier fire change coincided with this rollout. A shared defect remains unconfirmed.",
        ),
        (
            "Did the Maps or Forecasts Change?",
            f"The study checked {data['enterprise']['scans']:,} Enterprise files "
            f"and compared {data['map_status'].get('complete', 0):,} aligned pairs. "
            f"Across {len(cases)} radar cases ({gauges} with gauges), the three inputs exceeded six-hour guidance "
            f"{high:,} times across {locations:,} common locations per input. "
            "This is a local sensitivity check. "
            "No linked operational record establishes a forecasting error caused by this discrepancy.",
        ),
        (
            "Coverage and Limits",
            f"{cov['finished']:,} distinct file results. {gaps:,} requested slots unlisted across stages, including potential overlap. "
            f"{cov['issues']} unresolved processing issues. See coverage.csv for exact gaps. Outcomes apply only to available files. "
            "Operational attribution remains open.",
        ),
    ]


def page(out: Path, items: list[tuple[str, str]]) -> None:
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(8.5, 11))
    fig.text(0.08, 0.95, "TitanSkies  /  Rainfall Verification", fontsize=19, weight="bold", color="#183d59")
    fig.text(0.08, 0.922, "GOES-18 and GOES-19   •   Local research summary   •   Times in UTC", fontsize=10, color="#546476")
    y = 0.87
    for title, paragraph in items:
        fig.text(0.08, y, title, fontsize=12, weight="bold")
        lines = textwrap.wrap(paragraph, 96)
        fig.text(0.08, y - 0.014, "\n".join(lines), fontsize=10, va="top", linespacing=1.3)
        y -= 0.062 + len(lines) * 0.017
    fig.savefig(out / "Decision.pdf")
    plt.close(fig)
    (out / "Decision.md").write_text("# Rainfall Verification\n\n" + "\n\n".join("## " + k + "\n\n" + v for k, v in items) + "\n")


def web(out: Path, summary: dict, items: list[tuple[str, str]], names: list[str], rows: list[dict]) -> None:
    lines = "".join(f"<h2>{escape(t)}</h2><p>{escape(text)}</p>" for t, text in items)
    pictures = "".join(f'<img src="{name}" loading="lazy" alt="Rainfall Study Figure {i}">' for i, name in enumerate(names, 1))
    rollout = summary["comparisons"].get("rollout", {})
    if rollout:
        checks = [v[side]["sensitivity"] for v in rollout.values() for side in ("before", "after")]
        included = sum(x["scans"] for x in checks)
        fits = sum(
            x[side]["sensitivity"]["closest"].get(model, 0)
            for x in rollout.values()
            for side, model in (("before", "wet_mean"), ("after", "all_mean"))
        )
        lines += f"""<h2>Could Incomplete Scans Explain the Change?</h2>
<p>An additional check excluded scans crossing deployment, scans outside eight to twelve minutes and those with
fewer than 95% of the usual retrievals for their satellite. Of {included:,} remaining scans, {fits:,} followed
the wet-before and all-pixel-after pattern. This check was added after inspecting unusual durations.</p>"""
    history = summary["comparisons"]["daily"]
    checked = sum(x["confirmation"]["scans"] for x in history.values())
    hit = sum(x["confirmation"]["all_closest"] for x in history.values())
    if checked:
        lines += f"""<h2>Did It Persist?</h2>
<p>In later daily confirmation samples, {hit:,} of {checked:,} legacy averages were closest to the calculation
including dry locations. These are sampled dates. A gap between scans leaves intervening behavior unknown.
Confirmation excludes discovery scans, scans crossing deployment and observations shared with the ground study.</p>"""
    if summary["comparisons"].get("count_anomalies"):
        lines += "<h2>Where Did the Retrieval Count Differ?</h2>"
    for issue in summary["comparisons"].get("count_anomalies", [])[:3]:
        if issue["reported"] is None:
            continue
        lines += f"""<p>{escape(issue["sat"])} at {escape(issue["start"][:19])} UTC reported {issue["reported"]:,.0f} successful retrievals.
Both readers counted {issue["calculated"]:,} eligible pixels and {issue["all_nonfill_flags"]:,} non-fill quality flags.
In an exploratory 48-hour check, {issue["adjacent_reconciled"]:,} of {issue["adjacent_scans"]:,} other available legacy files
reconciled. A partial grid or a different counting stage could explain this discrepancy.</p>"""
        for record in summary.get("footprints", []):
            if record["url"] != issue["source"] or "RRQPE" not in record:
                continue
            gaps = {key: sum(b - a for a, b in record[key]["interior_missing_rows"]) for key in ("RRQPE", "DQF")}
            lines += f"""<p>The rainfall grid contains {gaps["RRQPE"]:,} interior rows entirely filled with missing values.
The quality grid contains {gaps["DQF"]:,}. Both readers independently reproduced the row counts.
The <a href="summary.json">footprints section</a> includes the adjacent scans and the matching Enterprise product.</p>"""
    july = summary["comparisons"].get("july_total", {})
    if july:
        dates = " ".join(
            f"{sat} last used the fill marker at {x['last_fill'][:19]} UTC and first stored a nonfinite value at "
            f"{x['first_nonfinite'][:19]} UTC."
            for sat, x in july.items()
            if x["clean_break"]
        )
        lines += f"""<h2>Did a Usable Total Return?</h2><p>{dates}
These are bounds from available July 2026 scans. Both values mean the total is unavailable.
NOAA's <a href="{summary["comparisons"]["july_reference"]}">July migration notice</a> lists this product.
Timing alone cannot establish the cause.</p>"""
    flags = summary["flags"]
    bad = sum(x["good_bad_over_one"] for x in flags.values())
    total = sum(x["comparable"] for x in flags.values())
    absent = sum(x["positive_for_absent_flag"] for x in flags.values())
    lines += f"""<h2>Do the Quality Flags Add Up?</h2>
<p>Across {total:,} independently checked legacy files, {bad:,} reported good and bad fractions summing to more than one.
In {absent:,}, a positive fraction was reported for a flag absent from all non-fill pixels.
This check assumes a common population of non-fill pixels and fractional units. A different denominator could change
the comparison. See <a href="flags.csv">quality counts and denominators</a>.</p>"""
    enterprise = summary["enterprise"]
    fields = enterprise["fields"]
    retrievals = fields.get("quality_information.total_number_retrievals", {}).get("consistent", 0)
    optimal = fields.get("quality_information.percentage_optimal_retrievals", {}).get("consistent", 0)
    lines += f"""<h2>What Does Enterprise Report?</h2>
<p>Of {enterprise["agree"]:,} Enterprise files with reader agreement, {retrievals:,} counts match the number of pixels
without a failed retrieval. In {optimal:,} files the optimal percentage matches the share with every quality bit clear.
This interpretation was developed using early matched examples. It does not resolve the legacy statistics.
<a href="measurements.csv">Compare both interpretations</a>.</p>"""
    exclusions = summary.get("excluded_rates", [])
    if exclusions:
        bad = [p for row in exclusions for p in row["pixels"]]
        clean = sum(p[3] == 0 for p in bad)
        lines += f"""<p>In {len(exclusions):,} Enterprise files, {len(bad):,} values counted by the retrieval flag failed the rate mask.
Of these, {clean:,} had no quality warnings. Both readers located the same pixels.
The excluded_rates section in the analysis record lists their original codes, flags, row and column.
The discrepancy establishes a conflict with the declared range. Actual rainfall remains unknown.</p>"""
    if summary["baseline"]["reproduced"]:
        lines += """<h2>What Happened to the Original Sample?</h2><p>All 400 earlier files reproduced.
Of the 260 later scans, 203 used an explicit fill value for the total and the other 57 stored a nonfinite value.
All 260 averages were masked by the default reader.</p>"""

    def alternatives(r: dict, f: dict) -> list:
        name = {
            "mean_rainfall_rate": "mean",
            "maximum_rainfall_rate": "maximum",
            "minimum_rainfall_rate": "minimum",
            "standard_deviation_rainfall_rate": "stddev",
            "total_rain_volume": "sum",
            "total_pixels_with_rain": "count",
        }.get(f["name"])
        return [r["metrics"][key + "_" + name] for key in ("wet", "threshold", "all")] if name else [f["calculated"]] * 3

    samples = [
        [
            r["start"][:19],
            r["sat"],
            r["product"],
            f["name"],
            f["raw"],
            f["calculated"],
            f["status"],
            r["phase"],
            r["sha"],
            *alternatives(r, f),
        ]
        for r in rows
        if not r["superseded"]
        for f in r["fields"]
    ]
    (out / "data.js").write_text("const samples=" + json.dumps(samples, allow_nan=False, separators=(",", ":")) + ";")
    (out / "index.html").write_text(
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>TitanSkies Rainfall Verification</title>
<style>
body{font:17px/1.56 system-ui;margin:3vw auto;max-width:960px;padding:1rem;color:#142b3d;background:#fcfdff}
h1{font-size:clamp(2rem,5vw,3.4rem);line-height:1.1}h2{font-size:1.25rem;margin:1.7em 0 .2em}
p{margin:.3rem 0;max-width:76ch}img{display:block;width:100%;margin:1rem 0}
a{color:#075981}select,input,button{max-width:100%;font:inherit;margin:4px;padding:.35em}
table{font:14px/1.35 system-ui;border-collapse:collapse;width:100%}td,th{text-align:left;padding:8px;border-bottom:1px solid #cad6df}
summary{cursor:pointer;font-weight:600}nav{margin:1em 0}#n{padding:1rem}
</style><header>TITANSKIES · LOCAL RESEARCH</header><h1>Satellite Rainfall Verification</h1>
<nav><a href="Decision.pdf">Decision Summary</a> · <a href="Figures.pdf">Figures</a> ·
<a href="summary.json">Full Results</a> · <a href="coverage.csv">Coverage</a> · <a href="Rainfall-Evidence.zip">Replay Package</a></nav>"""
        + lines
        + "<h2>Figures</h2>"
        + pictures
        + """
<h2>Inspect a Measurement</h2>
<p>Times are UTC. The calculated column uses the guide’s encoded wet grid for ordinary statistics and the greater-than-one threshold
for rain counts and totals. Alternate populations appear in <a href="scans.csv">the scan table</a>.
Change the population for rainfall statistics to explore other interpretations. Eligibility and quality counts keep their
original definitions. Outcomes always refer to the original check. Raw values include fill and out-of-range numbers.</p>
<label>Calculation <select id="interpretation">
<option value="5">Guide by Statistic</option><option value="9">Positive Rates Below 100 mm/h</option>
<option value="10">Rates Above 1 mm/h</option><option value="11">All Good Pixels</option></select></label>
<div id="filters"></div><label>From <input id="fromDay" type="date"></label><label>Through <input id="toDay" type="date"></label>
<div id="n" aria-live="polite"></div><button id="prev">Previous Page</button><button id="next">Next Page</button>
<div style="overflow:auto"><table><thead><tr><th>Scan</th><th>Satellite</th><th>Product</th><th>Measurement</th>
<th>Raw</th><th>Calculated</th><th>Result</th><th>Phase</th><th>File Hash</th></tr></thead><tbody id="records"></tbody></table></div>
<h2>Methods and Sources</h2><p>Eligibility, interval proofs, paired controls and alternative explanations are detailed in
<a href="summary.json">the analysis record</a>. See <a href="sources.csv">the source register</a>,
<a href="issues.csv">unresolved issues</a> and <a href="evidence/README.md">replay instructions</a>.</p>
<script src="data.js"></script><script>
const byId=id=>document.getElementById(id), filters=[], size=30;
let offset=0;
for(const [col,title] of [[1,'Satellite'],[2,'Product'],[3,'Measurement'],[6,'Outcome'],[7,'Phase']]){
 const select=document.createElement('select');select.setAttribute('aria-label',title);
 select.add(new Option('All '+title+'s',''));
 for(const opt of [...new Set(samples.map(x=>x[col]))].sort())select.add(new Option(opt,opt));
 filters.push([col,select]);byId('filters').append(select);
}
function draw(){
 const a=byId('fromDay').value,b=byId('toDay').value;
 const match=samples.filter(x=>(!a||x[0].slice(0,10)>=a)&&(!b||x[0].slice(0,10)<=b)&&filters.every(([i,s])=>!s.value||x[i]===s.value));
 byId('n').textContent=match.length+' measurements · page '+(1+offset/size);
 byId('prev').disabled=!offset;byId('next').disabled=offset+size>=match.length;
 const body=byId('records');body.replaceChildren();
 for(const row of match.slice(offset,offset+size)){
 const tr=body.insertRow();row.slice(0,9).forEach((v,i)=>{
 if(i===5)v=row[Number(byId('interpretation').value)];
 const td=tr.insertCell();td.textContent=i===8?v.slice(0,12):v??'—';td.title=String(v)})}}
document.onchange=()=>{offset=0;draw()};byId('prev').onclick=()=>{offset-=size;draw()};byId('next').onclick=()=>{offset+=size;draw()};draw()
</script></html>"""
    )


def build(root: Path) -> dict:
    store.guard(root, 600 * store.MIB, refresh=True)
    rows = list(evaluate.records(root, True))
    latest = [x for x in rows if not x["superseded"]]
    pairs = pairing.records(root)
    path = root / "ground/summary.json"
    ground = (
        json.loads(path.read_bytes())
        if path.exists()
        else {"status": "partial", "cases": [json.loads(p.read_bytes()) for p in sorted((root / "ground/cases").glob("*.json"))]}
    )
    out = Path(tempfile.mkdtemp(prefix="snapshot-", dir=root))
    summary = analysis.timeline(root, latest)
    summary.update(
        coverage=pipeline.status(root),
        footprints=footprint.audit(root, latest),
        excluded_rates=footprint.excluded_rates(root, latest),
        comparisons=diagnostics.evaluate(root, latest, pairs),
        flags=quality.summarize(latest, quality.load(root)),
        legacy=analysis.distribution([x for x in latest if x["product"] == "legacy"]),
        map_planned=len(pairing.planned(root)),
        map_by_kind=dict(Counter(p["kind"] for p in pairs)),
        map_independent=sum(p["agreement"] is True for p in pairs),
        enterprise=analysis.distribution([x for x in latest if x["product"] == "enterprise"]),
        ground=ground,
        downstream=downstream.run(root),
        map_status=dict(Counter(p["status"] for p in pairs)),
        policy=evaluate.policy(),
        utc=datetime.now(UTC).isoformat(),
        design=store.load(root / "plan.json"),
    )
    for name in ("controls", "expansion", "followup", "count-supplement"):
        if (root / (name + ".json")).exists():
            summary[name + "_receipt"] = store.load(root / (name + ".json"))
    exports(out, root, rows, pairs, ground)
    items = narrative(summary)
    page(out, items)
    web(out, summary, items, figures.render(out, latest, summary, pairs, ground), rows)
    summary["replay"] = evidence.package(root, out, latest)
    store.write(out / "summary.json", summary)
    store.seal(out / "receipt.json", {str(p.relative_to(out)): sha(p) for p in out.rglob("*") if p.is_file()})
    return publish(root, out, len(rows), summary["replay"]["examples"])


def publish(root: Path, out: Path, files: int, replayed: int) -> dict:
    from . import verify

    if not replayed:
        raise ValueError("No replayable observations. Previous report preserved.")
    checks = verify.snapshot(root, out)
    link = root / (".next-" + out.name)
    link.symlink_to(out.name, target_is_directory=True)
    os.replace(link, root / "report")
    return dict(report=str(root / "report/index.html"), files=files, replayed=replayed, verification=checks)
