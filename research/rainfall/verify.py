"""Offline acceptance checks against the source ledger and the exported snapshot."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import duckdb

from research.protocol import sha

from . import analysis, compute, evaluate, evidence, footprint, ground, pairing, pipeline, quality, store, study


def tables(out: Path) -> dict[str, int]:
    counts = {}
    with duckdb.connect(config={"threads": 2, "memory_limit": "384MB"}) as db:
        for name in ("measurements", "flags", "scans", "coverage", "issues", "sources", "maps", "cases"):
            with (out / (name + ".csv")).open(newline="") as f:
                reader = csv.reader(f)
                header = next(reader)
                counts[name] = sum(1 for _ in reader)
            relation = db.read_parquet(str(out / (name + ".parquet")))
            if header != relation.columns or relation.count("*").fetchall()[0][0] != counts[name]:
                raise ValueError("CSV and Parquet disagree for " + name)
    return counts


def check_receipt(out: Path) -> dict:
    hashes = store.load(out / "receipt.json")
    for name, expected in hashes.items():
        if sha(store.checked(out, out / name)) != expected:
            raise ValueError("Changed report file " + name)
    actual = {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and p != out / "receipt.json"}
    if actual != hashes.keys():
        raise ValueError("Incomplete report receipt")
    with ZipFile(out / "Rainfall-Evidence.zip") as z:
        contents = [name for name in z.namelist() if not name.endswith("/")]
        if sorted(contents) != sorted(name[9:] for name in hashes if name.startswith("evidence/")):
            raise ValueError("Incomplete evidence archive")
        for name in contents:
            if hashlib.sha256(z.read(name)).hexdigest() != hashes["evidence/" + name]:
                raise ValueError("Evidence archive mismatch")
    return evidence.verify_package(out / "evidence")


def run(root: Path) -> dict:
    out = (root / "report").resolve(strict=True)
    return snapshot(root, out)


def snapshot(root: Path, out: Path) -> dict:
    if out.parent != root.resolve() or not out.name.startswith("snapshot-"):
        raise ValueError("Unsafe report target")
    replay = check_receipt(out)
    summary = json.loads((out / "summary.json").read_bytes())
    if summary["policy"] != evaluate.policy() or summary["design"] != store.load(root / "plan.json"):
        raise ValueError("Report is stale")
    counts = tables(out)
    status = pipeline.status(root)
    if any(summary["coverage"][k] != status[k] for k in ("phases", "finished", "issues")):
        raise ValueError("Coverage changed since publication")
    with store.db(root) as c:
        if c.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise ValueError("Damaged rainfall ledger")
        retained = list(c.execute("select path,sha from assets where resident"))
        if c.execute("select count(*) from assets where protected and not resident").fetchone()[0]:
            raise ValueError("Protected source lost")
        retained_ids = {x[0] for x in c.execute("select sha from assets where resident")}
        reused = {
            x[0]
            for x in c.execute(
                "select prior_sha from sources join results using(url) where prior_sha is not null and policy=?", (evaluate.policy(),)
            )
        }
        expected = {(x[0], x[1], x[2], x[3]): (x[4] or "") for x in c.execute("select * from slots")}
    with (out / "coverage.csv").open(newline="") as f:
        for row in csv.DictReader(f):
            key = (row["product"], row["sat"], row["slot"], row["phase"])
            if expected.pop(key, None) != row["url"]:
                raise ValueError("Exported source assignment changed")
    if expected:
        raise ValueError("Incomplete coverage table")
    for name, h in retained:
        if sha(store.checked(root, root / name)) != h:
            raise ValueError("Changed source " + name)
    for item in store.load(root / "discovery.json"):
        prior = study.original(root, item["sha"])
        if not prior.exists() and item["sha"] in reused - retained_ids:
            raise ValueError("Missing original source")
        if prior.exists() and sha(prior) != item["sha"]:
            raise ValueError("Prior source changed")
    flags = quality.load(root)
    latest = list(evaluate.records(root))
    if summary["excluded_rates"] != footprint.excluded_rates(root, latest):
        raise ValueError("Enterprise exclusions changed")
    if summary["footprints"] != footprint.audit(root, latest):
        raise ValueError("Count anomaly footprint changed")
    if summary["flags"] != quality.summarize(latest, flags):
        raise ValueError("Independent quality checks changed")
    case_dir = root / "ground"
    if (case_dir / "summary.json").exists():
        saved = json.loads((case_dir / "summary.json").read_bytes())
        if saved != summary["ground"]:
            raise ValueError("Ground report changed")
        if saved["selection"]["status"] == "complete" and (
            saved["selection"] != store.load(case_dir / "cases.seal.json")
            or saved["selection"] != json.loads((case_dir / "cases.json").read_bytes())
        ):
            raise ValueError("Selection changed")
        for x in saved["cases"]:
            index = saved["selection"]["cases"].index(x["case"])
            if (
                x != json.loads((case_dir / "cases" / f"{index:02}.json").read_bytes())
                or x["seal"] != ground._case_seal(x)
                or x["method"] != ground._method()
                or x["provenance"] != ground._provenance(root, x)
            ):
                raise ValueError("Unverified ground result")
    elif summary["ground"]["status"] == "complete":
        raise ValueError("Ground record missing")
    rev = compute.readers()
    with (out / "scans.csv").open(newline="") as f:
        for x, row in zip(evaluate.records(root, True), csv.DictReader(f), strict=True):
            if (x["url"], x["sha"], x["seal"]) != (row["url"], row["sha256"], row["result_digest"]):
                raise ValueError("Result assignment changed")
            buf = compute.checkpoint(root, x["sha"], rev).read_bytes()
            if buf[:32] != hashlib.sha256(buf[32:]).digest():
                raise ValueError("Damaged reader checkpoint")
    pairs = pairing.records(root)
    if counts["maps"] != len(pairs) or counts["scans"] != status["finished"]:
        raise ValueError("Exported counts disagree")
    if summary["baseline"] != analysis.baseline(root):
        raise ValueError("Baseline changed")
    store.guard(root, refresh=True)
    if any(n > store.LIMITS[k] * store.GIB for k, n in status["charged_bytes"].items()):
        raise ValueError("Transfer budget exceeded")
    return dict(
        integrity="passed",
        baseline=summary["baseline"]["reproduced"],
        tables=counts,
        retained=len(retained),
        replayed=replay["examples"],
        issues=status["issues"],
        complete_inventory=status["complete_inventory"],
        pending_pairs=len(pairing.planned(root)) - len(pairs),
        ground=summary["ground"]["status"],
        operational_use=summary["downstream"]["operational_use"],
    )
