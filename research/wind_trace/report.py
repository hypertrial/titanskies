"""Build local, self-contained research summaries with explicit denominators."""

from __future__ import annotations

import csv
import html
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import duckdb

from . import ancillary, inputs, live, scans, store


def read(p: Path, fallback: Any) -> Any:
    return json.loads(p.read_bytes()) if p.is_file() else fallback


def export_table(folder: Path, name: str, rows: list[dict]) -> None:
    target = folder / (name + ".csv")
    if not rows:
        target.unlink(missing_ok=True)
        target.with_suffix(".parquet").unlink(missing_ok=True)
        return
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with target.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    with duckdb.connect() as db:
        db.execute(
            "copy (select * from read_csv(?,sample_size=-1,auto_detect=true)) to ? (format parquet, compression zstd)",
            [str(target), str(target.with_suffix(".parquet"))],
        )


def clocks(root: Path, summary: dict, images: dict, approved: dict) -> list[dict]:
    """Count a source vector once across deliveries. Never pool historical and prospective results."""
    by_scan = defaultdict(list)
    for item in summary.get("results", []):
        if item.get("matched") and item.get("independent_reader_agreed") and item["bufr_sha"] in approved:
            by_scan[item["goes_sha"]].append(item)
    records: list[dict] = []
    folder = root / "matches"
    if not by_scan:
        return records
    if summary.get("ambiguity_sha256") != store.sha(folder / "cross-scan-ambiguity.parquet"):
        raise ValueError("Ambiguity ledger changed or predates checksums. Rerun match.")
    with duckdb.connect(config={"memory_limit": "700MB", "threads": 2}) as db:
        db.execute("create table ambiguous as select * from read_parquet(?)", [str(folder / "cross-scan-ambiguity.parquet")])
        for sha, items in by_scan.items():
            scan = images[sha]
            files = []
            for x in items:
                p = folder / (sha + "-" + x["bufr_sha"] + ".parquet")
                if x["record_file"] != p.name or store.sha(p) != x["record_sha256"]:
                    raise ValueError("Vector links changed")
                files.append(str(p))
            start = items[0]["scan_start"]
            end = items[0]["scan_end"]
            linked, floored, midpoints, conflict, offset = db.execute(
                """
              with selected as (
                select goes_index,min(bufr_time_unix) t,max(bufr_time_unix) t2
                from read_parquet(?,filename=true) x
                anti join ambiguous a on a.bufr_sha=right(left(x.filename,length(x.filename)-8),64)
                    and x.message=a.message and x.subset=a.subset
                group by goes_index
              ) select count(*),countif(t=floor(?) and t=t2),countif(abs(t-?)<=0.500001 and t=t2),
                 countif(t<>t2),median(t-?) from selected
              """,
                [files, start, (start + end) / 2, start],
            ).fetchall()[0]
            records.append(
                dict(
                    day=scan.get("day", "historical"),
                    phase=scan["phase"],
                    role=scan["role"],
                    name=scan["name"],
                    sha=sha,
                    systems=" ".join(sorted({i["system"] for i in items})),
                    links=sum(i["matched"] for i in items),
                    distinct_rows=linked,
                    floor_start=floored or 0,
                    midpoint=midpoints or 0,
                    conflicting_times=conflict or 0,
                    median_seconds_after_start=offset,
                    midpoint_seconds_after_start=(end - start) / 2,
                )
            )
    return records


def inventory(root: Path, plan: dict, jobs: list[dict]) -> tuple[list[dict], dict]:
    received = {(j["day"], j["system"], j["hour"], j["stream"]): j for j in live.saved_jobs(root)}
    verified = {}
    coverage = []
    for j in jobs:
        sha = j["sha"]
        p = root / "secondary" / (sha + ".json")
        if p.exists():
            rec = store.load(p)
            primary = read(root / "decoded" / p.name, {})
            if primary.get("input_sha") != sha or primary.get("output_sha") != rec["identity"]["parquet"]:
                continue
            part = root / "decoded" / (sha + ".parquet")
            if (
                rec["status"] == "agreed"
                and part.exists()
                and rec["identity"]
                == dict(source=sha, parquet=store.sha(part), reader=store.sha(Path(__file__).with_name("independent.py")))
                and store.sha(Path(j["path"])) == sha
            ):
                verified[sha] = rec["rows"]
    for day in plan["days"]:
        for system in live.NETWORKS:
            for _, hour, stream in live.expected(day, system):
                if stream == "prepbufr":
                    continue
                item = received.get((day, system, hour, stream), {})
                sha = item.get("sha")
                coverage.append(
                    dict(
                        day=day,
                        system=system,
                        hour=hour,
                        stream=stream,
                        sha=sha,
                        source=item.get("url"),
                        received=bool(sha),
                        verified=sha in verified,
                        rows=verified.get(sha),
                    )
                )
    return coverage, verified


def cases(root: Path, summary: dict, images: dict, verified: dict, clocks: list[dict]) -> list[dict]:
    history = read(root / "history.json", [])
    previous = root.parent / "wind-followup-1" / "deficits.csv"
    if not previous.is_file():
        return []
    result = []
    with previous.open() as f:
        for row in csv.DictReader(f):
            scan = images.get(row["sha"])
            if not scan or scan["role"] not in ("count", "speed"):
                continue
            records = [x for x in history if scan["name"] in x["files"] and x["status"] == "available"]
            tested = [x for x in summary.get("results", []) if x.get("goes_sha") == row["sha"] and x.get("bufr_sha") in verified]
            special = [x["speed_case"] for x in tested if x.get("speed_case")]
            result.append(
                dict(
                    name=scan["name"],
                    day=row["date"],
                    role=scan["role"],
                    sha=scan["sha"],
                    routing="before" if row["date"] < "2025-08-22" else "after",
                    stored=row["stored"],
                    reported=row["reported"],
                    difference=row["deficit"],
                    source_max=row["strict_max"],
                    reported_max=row["reported_max"],
                    archive_files=len(records),
                    checked_files=sum(x["sha"] in verified for x in records),
                    pairs=len(tested),
                    candidate_links=sum(x["matched"] for x in tested),
                    remaining_rows=sum(x["distinct_rows"] for x in clocks if x["sha"] == row["sha"]),
                    speed_row_candidates=len(special) if scan["role"] == "speed" else None,
                    attribution="unresolved",
                )
            )
    return result


def experiments(root: Path, plan: dict) -> list[dict]:
    rows = []
    for path in sorted((root / "experiment" / "cases").glob("*/*/*/*/results.json")):
        day, cycle, region, level = path.parts[-5:-1]
        data = read(path, {})
        if not data.get("midpoint_minus_actual"):
            continue
        diff = data.get("paired_six_hour_rmse_difference", {})
        actual = data["results"]["B"]
        mid = data["results"]["C"]
        rows.append(
            dict(
                day=day,
                cohort="study" if day in [d.replace("-", "") for d in plan["days"]] else "rehearsal",
                cycle=cycle,
                region=region,
                level=level,
                selected_start=actual["selected"],
                selected_midpoint=mid["selected"],
                max_change_6h=data["midpoint_minus_actual"]["6"]["vector_max"],
                rms_change_6h=data["midpoint_minus_actual"]["6"]["vector_rms"],
                verified_levels=actual["forecast"]["6"]["n"],
                stations=diff.get("stations"),
                paired_delta=diff.get("rmse_difference"),
                interval=json.dumps(diff.get("station_bootstrap_95")),
            )
        )
    return rows


def plot(folder: Path, rows: list[dict]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    for phase in ("calibration", "screen", "confirm"):
        series = [x for x in rows if x["phase"] == phase and x["distinct_rows"]]
        if series:
            ax.scatter(
                [x["midpoint_seconds_after_start"] for x in series],
                [x["median_seconds_after_start"] for x in series],
                alpha=0.65,
                s=16,
                label=phase.title(),
            )
    ax.set(title="Wind Clocks by Source Scan", xlabel="Midpoint Minus Start (s)", ylabel="Median BUFR Time Minus Start (s)")
    ax.axhline(0, color="grey", linewidth=0.6)
    if ax.collections:
        ax.legend()
    fig.savefig(folder / "timing.pdf")
    fig.savefig(folder / "timing.svg")
    plt.close(fig)


def run(root: Path, final: bool = False) -> dict:
    plan = live.freeze(root)
    folder = root / "report"
    folder.mkdir(exist_ok=True)
    summary = read(root / "matches" / "summary.json", {})
    images = {s["sha"]: s for s in scans.available(root)}
    jobs = inputs.jobs(root)
    coverage, verified = inventory(root, plan, jobs)
    rows = clocks(root, summary, images, verified)
    historical = cases(root, summary, images, verified, rows)
    temperatures = ancillary.screen(root, summary, jobs, verified)
    temperature_states = dict(Counter(x["status"] for x in temperatures))
    prep = read(root / "prep/summary.json", {}).get("records", [])
    forecast = experiments(root, plan)
    current = [x for x in rows if x["phase"] != "historical"]
    count = sum(x["distinct_rows"] for x in current)
    floor = sum(x["floor_start"] for x in current)
    midpoint = sum(x["midpoint"] for x in current)
    pairs = [x for x in summary.get("results", []) if x.get("phase") in plan["phase"] and x.get("bufr_sha") in verified]
    controls = [x["negative_control"] for x in pairs if "negative_control" in x]
    actual = [x for x in forecast if x["cohort"] == "study"]
    scored = [x for x in actual if x["paired_delta"] is not None and min(x["selected_start"], x["selected_midpoint"]) > 0]
    systems: Counter[str] = Counter()
    for x in pairs:
        systems[x["system"]] += x.get("matched", 0)
    status = dict(
        generated=store.now(),
        state="final" if final else "interim",
        first=plan["days"][0],
        last=plan["days"][-1],
        received=sum(x["received"] for x in coverage),
        planned=len(coverage),
        checked=sum(x["verified"] for x in coverage),
        checked_including_history=len(verified),
        decoded_rows=sum(verified.values()),
        source_scans=sum(x["distinct_rows"] > 0 for x in current),
        distinct_goes_rows=count,
        floor_start=floor,
        midpoint=midpoint,
        links_by_system=dict(systems),
        ambiguous_including_history=summary.get("cross_scan_ambiguous_bufr_records"),
        temporal_tests=sum(x["trials"] for x in controls),
        temporal_hits=sum(x["matches"] for x in controls),
        historical_cases=len(historical),
        historical_candidate_links=sum(x["candidate_links"] for x in historical),
        historical_rows_after_exclusions=sum(x["remaining_rows"] for x in historical),
        by_phase={
            p: dict(
                scans=sum(1 for x in current if x["phase"] == p),
                distinct=sum(x["distinct_rows"] for x in current if x["phase"] == p),
                floor=sum(x["floor_start"] for x in current if x["phase"] == p),
            )
            for p in ("calibration", "screen", "confirm")
        },
        temperatures=temperature_states,
        empty_sources=sum(x["role"] == "gap" for x in images.values()),
        prep_files_screened=sum(x["status"] == "screened" for x in prep),
        with_archived_files=sum(x["archive_files"] > 0 for x in historical),
        experiment_cells=len(actual),
        scored_cells=len(scored),
        assimilation="unresolved",
        forecast_impact="unresolved",
        usage=store.usage(root),
    )
    store.save(folder / "summary.json", status)
    for name, table in (
        ("coverage", coverage),
        ("scans", rows),
        ("historical", historical),
        ("sensitivity", forecast),
        ("temperature", temperatures),
    ):
        export_table(folder, name, table)
    plot(folder, rows)
    lines = [
        f"TitanSkies Wind Investigation · {status['state'].title()}",
        f"{status['first']} through {status['last']} UTC · Updated {status['generated']}",
        (
            f"{floor:,} of {count:,} distinct GOES rows have a candidate BUFR timestamp equal to scan start rounded down to the second. "
            f"{midpoint:,} agree with midpoint to half a second."
            if count
            else "No independently checked wind links yet."
        ),
        "No linked final analysis diagnostic establishes use by GDAS, GFS or RAP. Operational forecast effects remain unknown.",
        f"{status['received']} of {len(coverage)} scheduled files captured, {status['checked']} independently decoded. "
        f"Across all dates both readers agree on {status['decoded_rows']:,} GOES records in {len(verified)} files.",
        "Rows count once by source hash and vector index across deliveries. The same physical feature can occur in multiple GOES products. "
        "File-level links before exclusions are " + ", ".join(f"{k.upper()} {v:,}" for k, v in sorted(systems.items())) + ".",
        f"{status['temporal_hits']:,} matches among {status['temporal_tests']:,} shifted trials. Controls are correlated. "
        "A link is exploratory. Other source scans may exist. Channel-free winds stay unassigned.",
        f"Historical archive coverage spans {status['with_archived_files']} of {len(historical)} count cases. "
        f"Of {status['historical_candidate_links']} initial links in those scans, "
        f"{status['historical_rows_after_exclusions']} distinct rows remain after excluding competing source scans. "
        "No verified lineage establishes which rows were disputed. The maximum-speed case is tested without matching on speed. "
        "Negative temperature files and empty scans are separate coverage checks.",
        "The regional experiment uses a GFS background, local wind adjustments and advection for 1–6 hours. "
        f"{len(scored)} of {len(actual)} study cells have paired six-hour radiosonde scores with winds in both runs. "
        "Earlier rehearsal cells stay separate. No operational system was rerun.",
        "Prioritize original per-observation analysis diagnostics with final weights and identifiers. Preserve the timing finding as an "
        "encoding observation pending confirmation. The results do not establish a software defect.",
    ]
    if temperatures:
        lines.insert(
            -1,
            f"Of {len(temperatures)} flagged temperature comparisons, {temperature_states.get('missing in BUFR', 0)} "
            f"link to missing BUFR temperatures and {temperature_states.get('numeric in BUFR', 0)} to numeric ones. "
            f"The study also tracks {status['empty_sources']} empty source scans separately.",
        )
    if prep:
        lines.insert(
            -1,
            f"{status['prep_files_screened']} PREPBUFR files were screened. Their satellite-wind subsets have no "
            "verified link to these individual winds.",
        )
    for case in historical:
        if case["role"] == "speed":
            lines.insert(
                -1,
                f"The individual {float(case['source_max']):.3f} m/s wind on {case['day']} has "
                f"{case['speed_row_candidates']} candidate links across {case['pairs']} tested file pairs with speed omitted. "
                "This does not establish whether it was transmitted through another route.",
            )
    if actual:
        lines.insert(
            -1, f"The largest change at any six-hour grid point in this local test was {max(x['max_change_6h'] for x in actual):.4f} m/s."
        )
    (folder / "decision.md").write_text("# " + "\n\n".join(lines) + "\n")
    page = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
    <title>Wind Investigation</title><style>body{margin:auto;max-width:54rem;padding:1rem;color:#132938;font:17px/1.5 system-ui}
    p:first-of-type{font-size:.85rem} img{max-width:100%}summary{cursor:pointer;font-weight:bold}
    table{width:100%;border-collapse:collapse}td,th{padding:.3rem;text-align:left;border-bottom:1px solid #ccc}
    details{overflow:auto;padding:1rem 0}a{color:#14608b}</style>"""
    page += "<h1>" + html.escape(lines[0]) + "</h1>" + "".join("<p>" + html.escape(line) + "</p>" for line in lines[1:])
    page += '<img src="timing.svg" alt="Time relative to scan start by GOES observation"><p><a href="timing.pdf">Printable Figure</a></p>'
    for title, table, keys in [
        (
            "Historical Cases",
            historical,
            "day role difference archive_files checked_files candidate_links remaining_rows speed_row_candidates",
        ),
        ("Flagged Temperatures", temperatures, "name index kelvin status"),
        ("Candidate Links", rows, "day phase role systems distinct_rows floor_start midpoint"),
        ("Scheduled Files", coverage, "day system hour stream received verified rows"),
        ("Six-Hour Sensitivity", forecast, "day cohort cycle region level max_change_6h stations paired_delta"),
    ]:
        page += (
            f"<details><summary>{title}</summary><table><tr>"
            + "".join(f"<th>{k.replace('_', ' ').title()}</th>" for k in keys.split())
            + "</tr>"
        )
        page += "".join(
            "<tr>" + "".join("<td>" + html.escape(str(x[k]) if x[k] is not None else "—") + "</td>" for k in keys.split()) + "</tr>"
            for x in table
        )
        page += "</table></details>"
    (folder / "index.html").write_text(page + "</html>")
    return status
