"""Bounded, rebuildable derivative of sealed result packets, with immutable revisions."""

from __future__ import annotations

import csv
import gzip
import json
import sqlite3
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from .audit_worker import MAY, PILOT, engine, ensure_space, ledger
from .protocol import CUTS, digest, identity, parse

STUDIES = (MAY, PILOT, "environment", "releases")
COLUMNS = {
    "study": "VARCHAR",
    "satellite": "VARCHAR",
    "product": "VARCHAR",
    "start_utc": "TIMESTAMPTZ",
    "end_utc": "TIMESTAMPTZ",
    "created": "TIMESTAMPTZ",
    "phase": "VARCHAR",
    "url": "VARCHAR",
    "sha": "VARCHAR",
    "policy": "VARCHAR",
    "seal": "VARCHAR",
    "quantity": "VARCHAR",
    "stat": "VARCHAR",
    "raw": "DOUBLE",
    "decoded": "DOUBLE",
    "calculated": "DOUBLE",
    "status": "VARCHAR",
    "guide_status": "VARCHAR",
    "zero_missing_status": "VARCHAR",
    "alternative_status": "VARCHAR",
    "count": "BIGINT",
    "reason": "VARCHAR",
    "raw_classification": "VARCHAR",
    "stratum": "VARCHAR",
    "alternative_calculated": "DOUBLE",
    "reader_agreement": "BOOLEAN",
    "units": "VARCHAR",
    "dtype": "VARCHAR",
    "original_status": "VARCHAR",
}


def packets(folder: Path, studies: tuple[str, ...] = STUDIES, check: bool = True) -> Iterator[tuple[dict, str]]:
    with closing(ledger(folder)) as db:
        for study in studies:
            policy = engine(study)
            for url, h, phase, seal, blob in db.execute(
                "select url,sha,phase,seal,data from results where study=? and policy=? order by url,sha,phase", (study, policy)
            ):
                d = json.loads(gzip.decompress(blob))
                if check and (
                    digest(d) != seal or (d["url"], d["sha"], d["phase"], d["study"], d["policy"]) != (url, h, phase, study, policy)
                ):
                    raise ValueError(f"Packet integrity error {url}")
                yield d, seal


def discovery(root: Path) -> tuple[set[str], set[str]]:
    source = root / "protocol.json"
    if not source.exists():
        raise ValueError("Missing frozen discovery registry")
    data = json.loads(source.read_bytes())
    rows = data["data"]
    with closing(sqlite3.connect(f"file:{root / 'jobs.db'}?mode=ro", uri=True)) as original:
        record = original.execute("select protocol from runs where study=?", [MAY]).fetchone()
    if not rows or not record or record[0] != digest(data) or digest(rows) != data["prior_hash"]:
        raise ValueError("Discovery registry changed")
    return {row[0] for row in rows}, {row[1] for row in rows}


def events(folder: Path, study: str) -> list[dict]:
    """Discover potential step changes without accessing reserved outcomes."""
    daily: dict[Any, Any] = defaultdict(lambda: defaultdict(list))
    environmental: dict[Any, Any] = defaultdict(lambda: defaultdict(list))
    prior, hashes = discovery(folder.parent)
    result = {}
    with closing(ledger(folder)) as db:
        phase = "screen" if study == "releases" else "matched"
        latest: dict[str, tuple[str, bytes]] = {}
        for url, h, blob in db.execute(
            "select url,sha,data from results where study=? and policy=? and phase=?", (study, engine(study), phase)
        ):
            key = identity(url)
            if key in prior or h in hashes:
                continue
            if key not in latest or parse(url)[4] > parse(latest[key][0])[4]:
                latest[key] = (url, blob)
        for url, blob in latest.values():
            sat, prod, t, _, _ = parse(url)
            for c in json.loads(gzip.decompress(blob))["fields"]:
                if c["stat"] != "minimum":
                    continue
                if study == "environment":
                    environmental[sat, prod, c["quantity"]][t < CUTS[sat]].append(int(c["raw"] == 0 or c["raw_classification"] != "valid"))
                    if c["status"] == "contradictory":
                        result[sat, prod, t] = False
                elif c["quantity"] == "power" and c["raw_classification"] == "valid":
                    daily[sat, prod][t.date()].append(c["raw"] == 0)
    for (sat, prod, _), sides in environmental.items():
        if all(sides[i] for i in (True, False)) and abs(sum(sides[True]) / len(sides[True]) - sum(sides[False]) / len(sides[False])) >= 0.5:
            result[sat, prod, CUTS[sat]] = False
    for (sat, prod), days in daily.items():
        last = None
        for day in sorted(days):
            if day <= CUTS[sat].date():
                continue
            values = days[day]
            if len(set(values)) != 1:
                continue
            value = values[0]
            if last is not None and last != value:
                persistent = all(set(days.get(day + timedelta(days=i), [])) == {value} for i in range(1, 3))
                result[sat, prod, datetime.combine(day, datetime.min.time(), tzinfo=CUTS[sat].tzinfo)] = persistent
            last = value
    return [dict(satellite=s, product=p, utc=t.isoformat(), persistent=flag) for (s, p, t), flag in sorted(result.items())]


def build(root: Path, folder: Path, studies: tuple[str, ...] = STUDIES) -> dict:
    """Stage flat rows on disk. Keep the previous database intact on failure."""
    ensure_space(root)
    prior, hashes = discovery(root)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        target = Path(tmp) / "audit.duckdb"
        data = Path(tmp) / "fields.csv"
        totals: Counter[str] = Counter()
        details = Path(tmp) / "diagnostics.csv"
        attrs = Path(tmp) / "metadata.csv"
        with data.open("w", newline="") as f, details.open("w", newline="") as df, attrs.open("w", newline="") as af:
            diagnostic = csv.writer(df)
            metadata = csv.writer(af)
            diagnostic.writerow(["seal", "sha", "study", "url", "quantity", "stat", "status", "payload"])
            metadata.writerow(
                [
                    "seal",
                    "sha",
                    "study",
                    "url",
                    "start_utc",
                    "satellite",
                    "product",
                    "versions",
                    "reader_agreement",
                    "population",
                    "evidence",
                ]
            )
            writer = csv.writer(f)
            writer.writerow(COLUMNS)
            for d, seal in packets(folder, studies):
                if d["study"] == "releases" and (identity(d["url"]) in prior or d["sha"] in hashes):
                    d["phase"] = "discovery"
                totals[d["study"]] += 1
                if totals[d["study"]] % 512 == 0:
                    ensure_space(root)
                original = {(c["quantity"], c["stat"]): c["status"] for c in d["original_checks"]}
                metadata.writerow(
                    [
                        seal,
                        d["sha"],
                        d["study"],
                        d["url"],
                        d["start_utc"],
                        d["satellite"],
                        d["product"],
                        json.dumps(d["source_versions"], sort_keys=True),
                        d["reader_agreement"],
                        json.dumps(d.get("eligibility_sensitivity")),
                        json.dumps([e["digest"] for e in d["evidence"]]),
                    ]
                )
                for item in d["diagnostics"]:
                    diagnostic.writerow(
                        [seal, d["sha"], d["study"], d["url"], item["quantity"], item["stat"], item["status"], json.dumps(item)]
                    )
                for c in d["fields"]:
                    record = {
                        **d,
                        **c,
                        "seal": seal,
                        "units": c.get("attrs", {}).get("units"),
                        "original_status": original.get((c["quantity"], c["stat"])),
                    }
                    # Version-one packets used unknown for both missing values and absent guide rules.
                    if (
                        d["study"] in (MAY, "releases")
                        and c["stat"] in ("minimum", "maximum", "mean")
                        and c.get("raw_classification") in ("absent", "fill", "nonfinite")
                        and c.get("guide_status") == "unknown"
                    ):
                        record["guide_status"] = "unavailable"
                    writer.writerow([record.get(k) for k in COLUMNS])
        if not totals:
            raise ValueError("No current audit results")
        for threads in (2, 1):
            try:
                with duckdb.connect(str(target)) as db:
                    db.execute(f"set threads={threads}; set timezone='UTC'; set memory_limit='1GB'; set preserve_insertion_order=false")
                    db.read_csv(str(data), columns=COLUMNS, header=True, auto_detect=False).create("all_fields")
                    for file, table in [(details, "diagnostics"), (attrs, "metadata")]:
                        db.read_csv(str(file), all_varchar=True, header=True).create(table)
                    db.execute("""create table fields as select * exclude(rnk) from (
                      select *,dense_rank() over (partition by study,satellite,product,start_utc,end_utc
                          order by created desc,case phase when 'confirmation' then 0 when 'screen' then 1 when 'matched' then 1 else 2 end,
                          url desc,sha desc,phase) rnk from all_fields where phase!='excluded') where rnk=1""")
                    db.execute("select count(*) from fields").fetchone()
                break
            except duckdb.OutOfMemoryException:
                if threads == 1:
                    raise
                target = Path(tmp) / "serial.duckdb"
        target.replace(folder / "audit.duckdb")
    return dict(totals)
