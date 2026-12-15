"""Build local research tables, offline figures and a small, independently replayable package."""

from __future__ import annotations

import csv
import json
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import h5py

from research import storage
from research.protocol import digest, sha, timestamp

from . import analysis, engine, supplement
from .design import validate
from .store import TEMP, connect, load, save


def examples(rows: list[dict]) -> list[dict]:
    eligible = [r for r in rows if analysis.comparable(r) and r["qc_reported"] and r["qc_stored"]]
    chosen = {}
    for r in eligible:
        if r["cohort"] == "pilot" and (r["gap"] == 1 or (r["gap"] > 0 and r["qc_reported"] != "compatible")):
            chosen[r["name"]] = r
    # Preserve conflicting channels from the same acquisition, not just the largest one.
    for row in sorted((r for r in eligible if r["conflicts"]), key=lambda r: (-r["max_difference_m_s"], r["name"]))[:12]:
        chosen[row["name"]] = row
    # Include large pre-transition gaps, even when duplicates also remain visible.
    anomalies = sorted((r for r in eligible if r["cohort"] == "before" and r["gap"] > 0), key=lambda r: (-r["gap"], r["name"]))[:6]
    for anomaly in anomalies:
        chosen[anomaly["name"]] = anomaly
        controls = [
            r for r in eligible if r["gap"] == 0 and all(r[k] == anomaly[k] for k in ("phase", "day", "sat", "band", "sector", "product"))
        ]
        if controls:
            control = min(controls, key=lambda r: abs(int(anomaly["start"]) - int(r["start"])))
            chosen[control["name"]] = control
    # Include positive controls, exact matches, conditional contradictions and highest-impact examples by phase.
    seen = set()
    for r in sorted(eligible, key=lambda x: (-(x["max_difference_m_s"] or 0), x["size"], x["name"])):
        category = (
            "conflict"
            if r["conflicts"]
            else "duplicates"
            if r["duplicate_groups"]
            else "one"
            if r["gap"] == 1
            else "few"
            if 1 < r["gap"] <= 4 and r["stored"] < 100
            else "conditional"
            if r["formal"]
            else "control"
            if r["gap"] == 0
            else "other"
        )
        key = r["phase"], r["sat"], category
        if key not in seen and len(chosen) < 60:
            chosen[r["name"]] = r
            seen.add(key)
    return list(chosen.values())


def snapshot(db: sqlite3.Connection, root: Path) -> str:
    return digest(
        dict(
            supplemental=digest(supplement.verified(root)),
            phases={phase: engine.fingerprint(db, phase) for phase in engine.PHASES},
            software={
                name: sha(Path(__file__).with_name(name + ".py")) for name in ("report", "analysis", "delivery", "replay", "sensitivity")
            },
            seals={
                name: sha(root / name)
                for name in (
                    "manifest.json",
                    "screen.json",
                    "expansion.json",
                    "references/receipt.json",
                    "policy.json",
                    "supplement/availability.json",
                )
                if (root / name).is_file()
            },
        )
    )


def table(db: Any, out: Path, name: str, records: list[dict]) -> None:
    if not records:
        return
    csv_path = out / f"{name}.csv"
    keys = list(records[0])
    with csv_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        for record in records:
            writer.writerow({k: json.dumps(v, sort_keys=True) if isinstance(v, (list, dict)) else v for k, v in record.items()})
    types = {}
    for key in keys:
        value = next((r[key] for r in records if r[key] is not None), None)
        types[key] = {int: "BIGINT", str: "VARCHAR", float: "DOUBLE", bool: "BOOLEAN"}.get(type(value), "VARCHAR")
    relation = db.read_csv(str(csv_path), header=True, columns=types, auto_detect=False)
    relation.create(name)
    db.table(name).write_parquet(str(out / f"{name}.parquet"), compression="zstd")


def estimates(rows: list[dict]) -> dict:
    effects = [r for phase in ("screen", "confirm") for r in analysis.paired(rows, phase)]
    periods = analysis.groups(rows, ("phase", "cohort", "sat"))
    dates = analysis.changes(rows)
    pilot = analysis.counts([r for r in rows if r["cohort"] == "pilot"])
    limitations = [
        "Only one weekday is shared by the frozen confirmation periods. Below three matched days, no interval is estimated.",
        "The exact-output count test assumes disjoint layers and complete, valid good-quality rows. "
        "Hidden prefilter populations remain possible.",
        "Duplicate removal is simulated on observed groups. A missing direction or the producer’s actual "
        "choice cannot be recovered from a mean.",
        "Soundings use five regional launch sites without drift correction. Matches may repeat across files and are not independent.",
        "Only Helene and Milton tracks are used. Excluding files with storm observations is a sensitivity check.",
    ]
    unavailable = sum(r["state"] != "done" for r in rows)
    offsets = Counter(str(r["end_delta_ms"]) for r in rows if r.get("end_delta_ms") is not None)
    if len(offsets) == 1 and sum(offsets.values()) == unavailable:
        delta = int(next(iter(offsets)))
        limitations.insert(
            0,
            f"{unavailable:,} files were excluded. Their internal end time differed from the "
            f"filename by {delta:+d} milliseconds in every case.",
        )
    elif unavailable:
        limitations.insert(
            0, f"{unavailable:,} observations are unfinished, unavailable or quarantined. See observations.csv for each reason."
        )
    linked = sum(r["lineage_status"] == "available" for r in rows)
    if not linked:
        limitations.insert(0, "Matching BUFR or diagnostic files with verifiable source lineage were unavailable.")
    if not any(r["sonde_n"] for r in rows):
        limitations.insert(0, "No eligible radiosonde matches were available.")
    return dict(
        complete=bool(
            rows and not unavailable and linked and any(r["sonde_n"] for r in rows) and any(r["phase"] == "confirm" for r in rows)
        ),
        limitations=limitations,
        end_offsets_ms=dict(offsets),
        pilot=pilot,
        phase_versions=analysis.groups([r for r in rows if r["phase"] != "discovery"], ("phase", "sat", "version")),
        conflict_examples=[
            {k: r[k] for k in ("name", "phase", "cohort", "conflicts", "max_difference_m_s", "grid_max", "start")}
            for r in rows
            if analysis.comparable(r) and r["conflicts"]
        ],
        quarantines=dict(Counter(r["error"] for r in rows if r["state"] == "quarantined")),
        periods=periods,
        extremes=[
            {k: r[k] for k in ("name", "version", "cohort", "stored", "reported", "gap", "duplicate_groups", "formal")}
            for r in sorted(
                (r for r in rows if analysis.comparable(r) and r["cohort"] == "before" and r["gap"] > 0),
                key=lambda r: (-r["gap"], r["name"]),
            )[:6]
        ],
        effects=effects,
        storm_excluded=[r for phase in ("screen", "confirm") for r in analysis.paired(rows, phase, True)],
        version_transitions=dates,
        examples=[r["name"] for r in examples(rows)],
    )


def technical(out: Path, summary: dict) -> None:
    lines = [
        "# GOES Atmospheric Wind Audit",
        "",
        "The primary unit is a latest-revision file with two agreeing readers, at least one good speed and an available layer total. "
        "Vector sums are exposure counts, not independent atmospheric measurements. Quarantines and empty files are listed separately.",
        "",
        "| Phase | Period | Satellite | Eligible | Empty | Surplus | Conditional | Exact Duplicates¹ | Conflicting Groups |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary["periods"]:
        lines.append(
            f"| {r['phase']} | {r['cohort']} | {r['sat']} | {r['eligible']:,} | {r['empty']:,} | {r['surplus']:,} | "
            f"{r['conditional']:,} | {r['duplicates']:,} | {r['conflicts']:,} |"
        )
    lines += [
        "",
        "¹ Files with at least one matching latitude, longitude and pressure group. "
        "A group is conflicting if its reported wind components differ by more than 10⁻⁹ m/s.",
        "",
        "## Interpretation",
        "",
        "The final-file interpretation compares the layer counts against the published good vectors. "
        "An earlier, larger population could also supply the metadata. A compatible quality solution shows only that a shared "
        "integer denominator could produce the reported fractions under nearest binary32 rounding and exhaustive categories.",
        "",
        "The October 3 release announcement describes duplicate removal. An observed change in version, duplicates and layer coverage "
        "would support that explanation. Exact processing order, tie-breaking and the provenance of any "
        "unreported vectors require direct evidence.",
        "",
        "## Duplicate Keys and Different Vectors",
        "",
        "The following observations include different speed or direction at the same published position and pressure. "
        "Three bands at the same time count as three files and one acquisition. "
        "Removing even identical rows can change a cell average by changing the weight of a location.",
        "",
        "| File | Phase | Groups | Largest Vector Difference (m/s) | Largest Simulated 0.5° Cell Change (m/s) |",
        "|---|---|---:|---:|---:|",
        *[
            f"| `{r['name']}` | {r['phase']} | {r['conflicts']} | {r['max_difference_m_s']:.5g} | {r['grid_max']} |"
            for r in summary["conflict_examples"][:50]
        ],
        "",
        "## Count Results by Observed Product Version",
        "",
        "| Phase | Satellite | Version | Eligible | Surpluses | Files with Duplicates | Quality Fractions Fit Only Reported¹ |",
        "|---|---|---|---:|---:|---:|---:|",
        *[
            f"| {r['phase']} | {r['sat']} | {r['version']} | {r['eligible']} | {r['surplus']} | {r['duplicates']} | "
            f"{r['qc_reported_only']} |"
            for r in summary["phase_versions"]
            if r["eligible"]
        ],
        "",
        "¹ Positive gaps whose reported population fits all binary32 fractions and whose retained population cannot do so "
        "under the exhaustive-category interpretation.",
        "",
        "## Largest Surpluses Before the Scheduled Change",
        "",
        "Examine these observations separately because they predate the scheduled release.",
        "",
        *[
            f"- `{r['name']}` ({r['version']}) reports {r['reported']:,} and stores {r['stored']:,} good winds."
            for r in summary["extremes"]
        ],
        "",
        "## Alternative Explanations",
        "",
        "Inspect outside_good, alternate_layer_fit, outside_layers and conditional_upper_bound in observations.csv for filtering "
        "and boundary effects. Compare adjacent and superseded records with neighbor_matches.csv. "
        "Equality of counts alone is weak evidence. "
        "The pressure and speed moment checks assume specified populations and arithmetic. A failed bound "
        "can also reflect intermediate rounding.",
        "",
        "## Comparisons",
        "",
        "effects.csv matches weekday, satellite, variant, sector, channel and hour within each phase. "
        "Differences are after minus before. The percentile intervals use 10,000 deterministic paired day "
        "draws when at least three pairs exist. "
        "Storm exclusions are separate rows. Placebo and monthly dates are reported in daily.csv. Version "
        "bounds use observed timestamps only.",
        "",
        "sondes.csv compares policies on common sounding levels within each file. It reports component-based RMS vector differences "
        "and speed and circular-direction errors. Policy effects on availability and density appear in grids.csv. "
        "No weather forecast model was run.",
        "",
        "## Limitations",
        "",
        *["- " + s for s in summary["limitations"]],
        "",
        "## Additional Controls",
        "",
        "controls.csv reports descriptive contrasts by satellite, sector, variant, band and hour. "
        "The two placebo comparisons stay on the same side of the release. Storm control files are matched within each period. "
        "The all-dates contrast includes the unmatched confirmation days. It cannot replace a paired interval.",
        "",
        "## Simulated Grid Changes",
        "",
        "The grid comparison uses the first retained vector within each duplicate group on 0.5-degree grids. "
        "The other policies and resolutions are available in the gridded export when duplicate groups were observed.",
        "",
        "| Phase | Cohort | Duplicate Files | Maximum Change (m/s) | At Least 1 m/s | At Least 5 m/s |",
        "|---|---|---:|---:|---:|---:|",
        *[f"| {phase} | {period} | {n:,} | {value:.4g} | {n1:,} | {n5:,} |" for phase, period, n, value, n1, n5 in summary["grid_effects"]],
        "",
        "## Radiosonde Comparisons",
        "",
        "Pooled matched levels may include repeated observations. The table uses the first-selection simulation.",
        "",
        "| Phase | Cohort | Window | Levels | Original RMSE (m/s) | Retained RMSE (m/s) |",
        "|---|---|---|---:|---:|---:|",
        *[
            f"| {phase} | {period} | {threshold} | {n:,} | {before:.4f} | {after:.4f} |"
            for phase, period, threshold, policy, n, before, after in summary["sonde_effects"]
            if policy == "first"
        ],
        "",
        "## Sources",
        "",
    ]
    for ref in summary["references"].values():
        lines.append(f"- [{ref['role']}]({ref['url']}) · {ref.get('sha256', 'unavailable')}")
    (out / "Technical Report.md").write_text("\n".join(lines) + "\n")


def neighbors(rows: list[dict]) -> list[dict]:
    by_key: dict[tuple, list] = defaultdict(list)
    for row in rows:
        if row["state"] == "done" and row["agreement"]:
            by_key[row["phase"], row["sat"], row["product"], row["sector"], row["band"], row["mode"], row["day"]].append(row)
    hits = []
    for series in by_key.values():
        series.sort(key=lambda r: (r["start"], r["created"]))
        for a, b in zip(series, series[1:], strict=False):
            for first, second in ((a, b), (b, a)):
                if first["gap"] and first["reported"] == second["stored"]:
                    hits.append(
                        dict(
                            name=first["name"],
                            neighbor=second["name"],
                            same_start=first["start"] == second["start"],
                            neighbor_count=second["stored"],
                            mean_matches_binary32=bool(
                                first["speed_mean_reported"] is not None
                                and second["speed_mean_calculated"] is not None
                                and abs(first["speed_mean_reported"] - second["speed_mean_calculated"])
                                <= abs(first["speed_mean_reported"]) * 2**-24
                            ),
                        )
                    )
    return hits


def end_delta_ms(root: Path, record: sqlite3.Row) -> int | None:
    """Report a timing discrepancy without relaxing the locked identity rule."""
    from .acquire import location

    if record["state"] != "quarantined" or record["error"] != "time_coverage_end" or not record["resident"]:
        return None
    meta = json.loads(record["meta"])
    path = location(root, meta)
    if sha(path) != record["raw_sha"]:
        raise ValueError("Changed timestamp source")
    try:
        with h5py.File(path) as dataset:
            end = dataset.attrs["time_coverage_end"]
            if isinstance(end, bytes):
                end = end.decode()
            return round((datetime.fromisoformat(end.replace("Z", "+00:00")) - timestamp(meta["end"])).total_seconds() * 1000)
    except (AttributeError, KeyError, ValueError, TypeError):
        return None


def report(root: Path) -> dict:
    from .delivery import render

    validate(root)
    version = digest(engine.policy(root))
    if digest(load(root / "policy.json")) != version:
        raise ValueError("Changed reader or external data")
    if not storage.safe(root.parent, TEMP):
        raise OSError("Reserve below worst-case temporary space")
    rows = []
    soundings = []
    grids = []
    spatial: Counter[tuple] = Counter()
    with closing(connect(root)) as db:
        db.execute("begin")
        stamp = snapshot(db, root)
        for record in db.execute("select * from samples order by name"):
            obj = engine.unpack(record)
            if obj and obj["policy"] != version:
                raise ValueError("Changed evidence version")
            row = analysis.flatten(record, obj)
            row["end_delta_ms"] = end_delta_ms(root, record)
            rows.append(row)
            if not analysis.comparable(row):
                continue
            impact = obj["impact"]
            if row["phase"] in ("screen", "confirm") and row["cohort"] == "before":
                for cell in impact["spatial_5_degree"]:
                    spatial[cell["lat_bin"], cell["lon_bin"]] += cell["conflicts"]
            soundings.extend(analysis.pairs(obj))
            if impact["duplicate_groups"]:
                for label, grid in {"first": impact["grid"], **impact["grid_policies"]}.items():
                    if (label == "highest_qi" and not impact["qi_available"]) or (
                        label == "lowest_error" and not impact["expected_error_available"]
                    ):
                        continue
                    for resolution, metrics in grid.items():
                        grids.append(dict(name=row["name"], policy=label, resolution_deg=float(resolution), **metrics))
    summary = estimates(rows)
    summary.update(
        supplemental=supplement.verified(root),
        availability=load(root / "supplement/availability.json") if (root / "supplement/availability.json").exists() else {},
        snapshot=stamp,
        policy=version,
        references=load(root / "references/receipt.json"),
        spatial=[dict(lat_bin=k[0], lon_bin=k[1], conflicts=n) for k, n in spatial.most_common()],
    )
    if summary["supplemental"]:
        summary["limitations"].append("Separately dated external comparisons appear in statistics.json under supplemental.")
    if (root / "expansion.json").exists() and load(root / "expansion.json")["failures"]:
        summary["complete"] = False
        summary["limitations"].append("Some follow-up inventory prefixes were unavailable after retries.")
    if not (root / "expansion.json").exists():
        summary["complete"] = False
        summary["limitations"].append("Bounded follow-up has not finished.")
    out = root / "reports" / stamp
    if not out.exists():
        out.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as work:
            stage = Path(work)
            with duckdb.connect(str(stage / "wind.duckdb")) as warehouse:
                warehouse.execute("set threads=2")
                warehouse.execute("set memory_limit='1GB'")
                for name, records in (
                    ("observations", rows),
                    ("controls", analysis.controls(rows)),
                    ("versions", analysis.groups(rows, ("phase", "cohort", "sat", "version"))),
                    ("periods", summary["periods"]),
                    ("daily", analysis.groups(rows, ("day", "phase", "cohort", "sat"))),
                    ("strata", analysis.groups(rows, ("phase", "cohort", "sat", "sector", "product", "band", "version"))),
                    ("effects", summary["effects"] + summary["storm_excluded"]),
                    ("transitions", summary["version_transitions"]),
                    ("sondes", soundings),
                    ("grids", grids),
                    ("neighbor_matches", neighbors(rows)),
                ):
                    table(warehouse, stage, name, records)
                summary["grid_effects"] = (
                    warehouse.sql("""
                    select phase,cohort,count(*) as files,max(grid_max) as max_change,
                    count(*) filter(where grid_max>=1) as ge_1,
                    count(*) filter(where grid_max>=5) as ge_5
                    from observations where state='done' and latest and agreement and stored>0
                    and reported is not null and duplicate_groups>0 and grid_max is not null
                    group by 1,2 order by 1,2
                """).fetchall()
                    if grids
                    else []
                )
                summary["grid_effects"] = [list(row) for row in summary["grid_effects"]]
                if soundings:
                    values = warehouse.sql("""
                        select phase,cohort,threshold,policy,sum(shared) as matched,
                        sqrt(sum(baseline_rmse*baseline_rmse*shared)/sum(shared)) as all_rmse,
                        sqrt(sum(policy_rmse*policy_rmse*shared)/sum(shared)) as policy_rmse
                        from sondes join observations using(name)
                        group by 1,2,3,4 order by 1,2,3,4
                    """).fetchall()
                    summary["sonde_effects"] = [list(v) for v in values]
                else:
                    summary["sonde_effects"] = []
            save(stage / "statistics.json", summary)
            technical(stage, summary)
            render(stage, summary, rows)
            save(stage / "checksums.json", {p.name: sha(p) for p in stage.iterdir() if p.is_file()})
            stage.rename(out)
    else:
        for filename, expected in json.loads((out / "checksums.json").read_bytes()).items():
            if Path(filename).name != filename or sha(out / filename) != expected:
                raise ValueError("Existing report changed")
        existing = json.loads((out / "statistics.json").read_bytes())
        if any(existing.get(k) != v for k, v in summary.items()):
            raise ValueError("Inconsistent cached statistics")
    save(root / "latest-report.json", dict(snapshot=stamp, checksums=sha(out / "checksums.json")))
    return dict(path=str(out), complete=summary["complete"], pilot=summary["pilot"], examples=len(summary["examples"]))


def current_report(root: Path) -> Path:
    receipt = json.loads((root / "latest-report.json").read_bytes())
    path = root / "reports" / receipt["snapshot"]
    if path.parent != root / "reports" or sha(path / "checksums.json") != receipt["checksums"]:
        raise ValueError("Invalid report receipt")
    for filename, key in json.loads((path / "checksums.json").read_bytes()).items():
        if Path(filename).name != filename or sha(path / filename) != key:
            raise ValueError("Changed report artifact")
    return path


def export(root: Path) -> dict:
    import shutil

    from . import replay, sensitivity
    from .acquire import location

    if not storage.safe(root.parent, TEMP):
        raise OSError("Insufficient free space for evidence packaging")
    path = current_report(root)
    stats = json.loads((path / "statistics.json").read_bytes())
    if stats["policy"] != digest(engine.policy(root)):
        raise ValueError("Reader or external source changed")
    with closing(connect(root)) as db:
        db.execute("begin")
        if snapshot(db, root) != path.name:
            raise ValueError("The audit has advanced. Create a new report before export")
    out = root / "replay" / path.name
    out.parent.mkdir(exist_ok=True)
    if not out.exists():
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp, closing(connect(root)) as db:
            work = Path(tmp)
            (work / "inputs").mkdir()
            shutil.copy2(Path(replay.__file__), work / "replay.py")
            for source in ("design.json", "manifest.json", "policy.json", "screen.json", "expansion.json", "references/receipt.json"):
                if (root / source).is_file():
                    shutil.copy2(root / source, work / Path(source).name)
            shutil.copy2(path / "statistics.json", work / "statistics.json")
            shutil.copy2(path / "NOAA Briefing - Unsent.md", work / "NOAA Briefing - Unsent.md")
            selected = []
            secondary = {}
            for name in stats["examples"]:
                row = db.execute("select * from samples where name=? and state='done'", (name,)).fetchone()
                if row is None:
                    raise ValueError("Selected example missing")
                obj = engine.unpack(row)
                record = analysis.flatten(row, obj)
                original = location(root, json.loads(row["meta"]))
                if sha(original) != row["raw_sha"]:
                    raise ValueError("Changed example")
                target = work / "inputs" / name
                shutil.copy2(original, target)
                selected.append(
                    {
                        k: record[k]
                        for k in (
                            "name",
                            "sha256",
                            "url",
                            "stored",
                            "reported",
                            "gap",
                            "formal",
                            "duplicate_groups",
                            "conflicts",
                            "qc_reported",
                            "qc_stored",
                            "phase",
                            "cohort",
                        )
                    }
                )
                if 0 < record["gap"] <= 5:
                    secondary[name] = sensitivity.check(target)
                save(work / "evidence" / (name + ".json"), obj)
            if not selected:
                raise ValueError("No replayable examples available")
            save(work / "examples.json", selected)
            save(work / "sensitivity.json", secondary)
            (work / "README.txt").write_text(
                "Local research draft. Nothing has been sent.\n"
                "Run python replay.py with Python 3.12, numpy, h5py and z3-solver installed. No network required.\n"
                "The formal flag is conditional on the documented final-file interpretation. See statistics.json.\n"
                "Sensitivity results are exploratory and do not reconstruct missing directions.\n"
            )
            receipt = replay.replay(work)
            if not receipt["passed"]:
                raise ValueError(str(receipt["errors"][:2]))
            save(work / "replayed.json", receipt)
            save(work / "checksums.json", {str(p.relative_to(work)): sha(p) for p in work.rglob("*") if p.is_file()})
            work.rename(out)
    for relative, key in json.loads((out / "checksums.json").read_bytes()).items():
        p = out / relative
        if not p.resolve().is_relative_to(out.resolve()) or sha(p) != key:
            raise ValueError("Changed replay artifact")
    return dict(path=str(out), examples=len(stats["examples"]), passed=True, checksums=sha(out / "checksums.json"))


def verify(root: Path, observation: str | None = None) -> dict:
    from .acquire import check, location
    from .replay import replay

    validate(root)
    policy = engine.policy(root)
    if load(root / "policy.json") != policy:
        raise ValueError("Policy changed")
    version = digest(policy)
    if (root / "screen.json").exists():
        engine.guard(root, "confirm", version)
    if (root / "expansion.json").exists() and load(root / "expansion.json")["screen"] != digest(load(root / "screen.json")):
        raise ValueError("Expansion inputs changed")
    refs = load(root / "references/receipt.json")
    for name, entry in refs.items():
        if "sha256" in entry and sha(root / "references" / name) != entry["sha256"]:
            raise ValueError("Reference changed")
    checked = raw_files = 0
    with closing(connect(root)) as db:
        db.execute("begin")
        if db.execute("pragma quick_check").fetchone()[0] != "ok":
            raise ValueError("Corrupt ledger")
        if (
            db.execute("select coalesce(sum(charged),0) from transfers").fetchone()[0]
            != db.execute("select transfer from usage").fetchone()[0]
        ):
            raise ValueError("Transfer ledger mismatch")
        stamp = snapshot(db, root)
        for row in db.execute("select * from samples where name=? or ? is null", (observation, observation)):
            meta = json.loads(row["meta"])
            if row["resident"]:
                if check(meta, location(root, meta).read_bytes()) != row["raw_sha"]:
                    raise ValueError(f"Input changed: {row['name']}")
                raw_files += 1
            if row["state"] == "done" and not row["payload"]:
                raise ValueError("Successful result is missing its evidence")
            if row["payload"]:
                obj = engine.unpack(row)
                if not row["resident"] or obj["policy"] != version:
                    raise ValueError("Missing source or mixed policy")
                if observation and digest(engine.evaluate(root, meta, row["raw_sha"], version)) != row["seal"]:
                    raise ValueError("Independent run did not reproduce the sealed findings")
                checked += 1
    if not checked:
        raise ValueError("No evidence to verify")
    receipt = dict(passed=True, raw=raw_files, evidence=checked, snapshot=stamp)
    if not observation and (root / "latest-report.json").is_file():
        report_path = current_report(root)
        if report_path.name != stamp:
            raise ValueError("Report predates latest evidence, run report and export again")
        package = export(root)
        result = replay(Path(package["path"]))
        if not result["passed"]:
            raise ValueError("Replay failed")
        receipt.update(replayed=result["checked"])
        save(root / "verification.json", receipt)
    return receipt
