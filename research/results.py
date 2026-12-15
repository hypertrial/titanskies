"""Build one standalone report from a pinned local research snapshot."""

import html
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .archive import write_once
from .pairing import compare_snapshot
from .protocol import CUTS, FIRE, digest, freeze, sha
from .reporting import report
from .reproduction import integrity
from .study import assess, check_survey
from .warehouse import db_open, engine, latest


def _fraction(period: dict[str, Any]) -> str:
    n = period["comparable"]
    return f"{period['contradictory']:,} of {n:,} ({period['rate']:.1%})" if n else "No Comparable Scans"


def main_finding(result: dict[str, Any]) -> str:
    table = ""
    for sector, data in sorted(result["sectors"].items()):
        before, after = (data["primary"][side] for side in ("before", "after"))
        table += (
            f"<tr><th>{html.escape(sector)}</th><td>{_fraction(before)}</td><td>{_fraction(after)}</td>"
            f"<td>{before['other'] + after['other']:,}</td></tr>"
        )
    title = "Reported Zero Power Minima in the May Study"
    return f"""<h2>{title}</h2>
    <p>Each cell counts scans where a reported minimum of zero is impossible under the documented assumptions.
    The denominator includes only comparable scans. Both decoders must agree, the eligible counts must reconcile,
    and every valid power pixel must exclude zero even after accounting for rounding and clipping.</p>
    <div class="scroll"><table><thead><tr><th>Satellite and Sector</th><th>14 Days Before</th><th>14 Days After</th>
    <th>Other Scans</th></tr></thead><tbody>{table}</tbody></table></div>
    <p>May 21, 2025 cutoffs are 17:01 UTC for GOES-18 and 17:31 UTC for GOES-19. A GOES-19 delivery outage
    was reported from 17:30 to 17:53 UTC. These comparisons cannot establish the cause of a discrepancy.
    FDCC covers the continental U.S. sector. FDCF covers the full disk.</p>
    <p><a href="study.json">Study Results and Controls</a> · <a href="coverage.csv">Hourly Coverage</a> ·
    <a href="raw-minima.csv">Raw and Decoded Minima</a> · <a href="versions.csv">Versions</a> ·
    <a href="sensitivity.csv">Sensitivity Analysis</a> · <a href="exceptions.csv">Exceptions</a></p>"""


def pairs(root: Path, study: str, count: int = 20) -> dict[str, Any]:
    """Use separate samples at the rollout across sectors, avoiding the remote control days."""
    out = latest(root, study) / "report"
    out.mkdir(exist_ok=True)
    results = {}
    for product in FIRE:
        sections: list[tuple[str, datetime | None, datetime | None]] = [("available", None, None)]
        if study == "may-2025":
            start, end = min(CUTS.values()), max(CUTS.values())
            sections = [("before", start - timedelta(hours=24), start), ("after", end, end + timedelta(hours=24))]
        for label, a, b in sections:
            one = compare_snapshot(
                root, study, product=product, max_scan_pairs=count, since=a, until=b, include_discovery=study == "survey"
            )
            results[product + " " + label] = one
    write_once(out / "pairs.json", json.dumps(results, indent=2, allow_nan=False).encode())
    return {
        key: {
            "pairs": len(value["pairs"]),
            "failed": len(value["failures"]),
            "matched_pixels": sum(len(r["matches"]) for r in value["pairs"]),
        }
        for key, value in results.items()
    }


def _check_policy(snap: Path, study: str) -> str:
    policy = engine(study)
    with db_open(snap / "research.duckdb", True) as db:
        runs = db.execute("select study,policy from study_runs").fetchall()
        observed = db.execute("select distinct study,policy from observations").fetchall()
    if runs != [(study, policy)] or observed != runs:
        raise ValueError("Snapshot does not match the requested study and current policy")
    return policy


def generate(root: Path, study: str, *, paired: bool = False) -> dict[str, Any]:
    snap = latest(root, study)
    _check_policy(snap, study)
    out = snap / "report"
    summary = json.loads((snap / "summary.json").read_bytes())
    prefix = ""
    if summary["unprocessed"] or summary["listing_failures"]:
        prefix += (
            f"<p><strong>Incomplete Coverage</strong> · {summary['unprocessed']:,} unprocessed objects, "
            f"{summary['listing_failures']:,} failed listings. See the coverage files for details.</p>"
        )
    with db_open(snap / "research.duckdb", True) as db:
        info = report(db, study, out)
        db.sql("select * from coverage order by hour_utc,satellite,product").write_csv(str(out / "coverage.csv"), header=True)
        db.sql("select * from source_objects where state not in ('done','evicted')").write_csv(str(out / "exceptions.csv"), header=True)
        db.sql("""select id,sha256,url,satellite,product,start_utc,created,latest,operational,discovery,policy,revision,seal
                  from observations order by start_utc,id""").write_csv(str(out / "observations.csv"), header=True)
    if study == "may-2025":
        result = assess(root, snap)
        if not result["complete"]:
            prefix += "<p><strong>Partial May Inventory</strong></p>"
        if not freeze(root)["data"]:
            prefix += "<p><strong>Exploratory Only</strong> · Prior discovery exclusions were unavailable.</p>"
        prefix += main_finding(result)
        for name in ("study.json", "coverage.csv", "raw-minima.csv", "versions.csv", "sensitivity.csv", "exceptions.csv"):
            shutil.copyfile(snap / name, out / name)
    if study == "environmental-pilot":
        prefix += """<p>DQF-zero grid comparisons are exploratory. Consistency applies only to the indicated scalar
            ordering or retrieval count check. A pixel population may differ from the population used by the producer.</p>"""
    if paired:
        info["pairing"] = pairs(root, study)
        prefix += """<p><a href="pairs.json">Cross-Satellite Comparisons</a> · Exploratory matches use acquisition times,
            two quality grids and viewing geometry. Unmatched detections cannot establish a contradiction.</p>"""
    if (snap / "replication.json").is_file():
        shutil.copyfile(snap / "replication.json", out / "replication.json")
        prefix += '<p><a href="replication.json">Original Survey Replication</a></p>'
    prefix += '<p><a href="observations.csv">Observation and Evidence Index</a> · <a href="exceptions.csv">Unprocessed Files</a></p>'
    index = out / "index.html"
    page = index.read_text().replace("</h1>", "</h1>" + prefix, 1)
    if study == "may-2025" and not freeze(root)["data"]:
        page = page.replace("and exclude discovery observations for May 2025", "without discovery exclusions")
    write_once(index, page.encode())
    return {**info, "report": str(index)}


def finalize(root: Path, study: str) -> dict[str, Any]:
    """Fail closed on partial runs. Keep the report available for diagnosis."""
    snap = latest(root, study)
    policy = _check_policy(snap, study)
    fingerprints = (sha(snap / "research.duckdb"), sha(snap / "summary.json"))
    audit = integrity(root, study)
    replication = check_survey(root) if study == "survey" else None
    report_info = generate(root, study, paired=study == "may-2025")
    passed = not (audit["listing_failures"] or audit["missing_inputs"] or audit["unprocessed"])
    if replication is not None:
        passed = bool(replication["passed"] and audit["unprocessed"] == replication["unreadable"] and not audit["missing_inputs"])
    if study == "may-2025":
        may = json.loads((snap / "study.json").read_bytes())
        passed = (
            passed
            and may["complete"]
            and bool(freeze(root)["data"])
            and all(v["primary"][s]["comparable"] > 0 for v in may["sectors"].values() for s in ("before", "after"))
        )
    if study == "environmental-pilot":
        with db_open(snap / "research.duckdb", True) as db:
            review = db.execute("""select count(*),count(*) filter(where metadata->>'independent_agreement'='true')
                   from observations group by satellite,product""").fetchall()
            passed = passed and len(review) == 12 and all(n == k == 100 for n, k in review)
    if (
        latest(root, study) != snap
        or policy != engine(study)
        or fingerprints != (sha(snap / "research.duckdb"), sha(snap / "summary.json"))
    ):
        raise RuntimeError("Study changed during validation")
    result = dict(
        passed=passed,
        study=study,
        policy=policy,
        database_sha256=fingerprints[0],
        summary_sha256=fingerprints[1],
        snapshot_id=snap.name,
        integrity=audit,
        replication=replication,
        report=report_info,
    )
    write_once(snap / "validation.json", json.dumps(result, indent=2).encode())
    write_once(snap / "validation.sha256", digest(result).encode())
    return result
