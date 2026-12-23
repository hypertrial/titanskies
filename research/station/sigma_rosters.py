"""Reconcile the frozen Brazilian panel with retained original bulletin rosters.

This is a descriptive replay: candidate matches are possibilities, not attribution.
"""

import ast
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from .sigma_compare import convert
from .sigma_progress import expected
from .sigma_residual import COHORT_SHA256, panel_rows, prepare
from .sigma_world import snapshot_manifest, verify_cache

FIELDS = ("temperature", "wind_speed", "wind_direction", "pressure")


def candidates(rows, target, observed):
    """List all exact per-field matches in this frame, including secondary blocks."""
    fields = [[] for _ in FIELDS]
    for pos, (sid, stamp, code, blocks) in enumerate(rows, 1):
        if stamp != target:
            continue
        for occurrence, block in enumerate(blocks, 1):
            values = convert(block)
            for i, value in enumerate(values):
                if value is not None and observed[i] is not None and value == observed[i]:
                    fields[i].append([pos, sid, occurrence, code if occurrence > 1 else None])
    return dict(zip(FIELDS, fields, strict=True))


def feasible_primary_positions(size, same_station):
    """All (target, donor) positions under arbitrary order and two slots per subset."""
    return [(2 * j - 1, j) for j in range(1, size + 1) if 2 * j - 1 <= size and ((2 * j - 1 == j) == same_station)]


def study(snapshot, panel, residual, projection, out):
    cohort = list(panel_rows(panel))
    if len(cohort) != 934 or sum(r[1] == "other" for r in cohort) != 614:
        raise ValueError("unexpected complete cohort")
    if hashlib.sha256(json.dumps(sorted(cohort), separators=(",", ":")).encode()).hexdigest() != COHORT_SHA256:
        raise ValueError("unexpected cohort digest")
    with panel.open(newline="") as f:
        pubs = [r for r in csv.DictReader(f) if r["edition"] == "21"]
    if len(pubs) != 3643 or len({r["stamp"] for r in pubs}) != len(pubs):
        raise ValueError("unexpected publication panel")
    with residual.open(newline="") as f:
        evidence = {}
        for r in csv.DictReader(f):
            if r["stamp"] in evidence:
                raise ValueError("duplicate residual timestamp")
            evidence[r["stamp"]] = r
    if set(evidence) != {r[0] for r in cohort if r[1] == "other"}:
        raise ValueError("residual cohort mismatch")
    classes = Counter()
    for row in evidence.values():
        kind = int(row["kind"])
        same = all(row[k] == row["target_" + k] for k in ("cycle", "seq", "bbb"))
        positional = same and int(row["target"]) == 2 * int(row["i"]) - 1
        if kind == 4:
            classes["same_position" if positional else "same_violation" if same else "cross_group"] += 1
            if not same and row["bbb"] == row["target_bbb"]:
                raise ValueError("unexpected same-suffix cross-group case")
        elif kind in (2, 3):
            classes["incomplete"] += 1
        else:
            raise ValueError("unexpected residual kind")
    if classes != Counter(same_position=198, same_violation=37, cross_group=271, incomplete=108):
        raise ValueError(f"unexpected residual classifications: {classes}")
    manifest = snapshot_manifest(snapshot)
    slots = expected("20261201", "20261220")
    if not set(manifest) <= slots:
        raise ValueError("unexpected frozen input inventory")
    frames = {}
    statuses = Counter()
    for name, digest in sorted(manifest.items()):
        raw = (snapshot / "inputs" / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"input digest mismatch: {name}")
        cache = snapshot / "decoded-v2" / (Path(name).stem + "-" + digest + ".jsonl")
        verify_cache(cache)
        with cache.open() as f:
            for line in f:
                record = json.loads(line)
                statuses[record["status"]] += 1
                if "rows" not in record or not record["header"].startswith("ISAI01 SBBR "):
                    continue
                offset = record["offset"]
                if hashlib.sha256(raw[offset : offset + record["size"]]).hexdigest() != record["sha"]:
                    raise ValueError("frame digest mismatch")
                frames.setdefault(record["sha"], record)
    by_stamp = defaultdict(list)
    for sha, record in frames.items():
        for stamp in {r[1] for r in record["rows"] if r[0] == 86971}:
            by_stamp[stamp].append((sha, record))
    raw_paths = [projection / f"raw-2026{m:02}.parquet" for m in range(3, 13)]
    expected_hashes = json.loads((residual.parent / "summary.json").read_text())["sha256"]
    for path in raw_paths:
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != expected_hashes[path.name]:
            raise ValueError(f"projection digest mismatch: {path}")
    gdas = defaultdict(list)
    stamps = [r["stamp"] for r in pubs]
    with duckdb.connect(config={"threads": 3, "memory_limit": "2GB"}) as db:
        db.read_parquet([str(p) for p in raw_paths]).create_view("raw")
        prepare(db, cohort)
        result = db.execute("select * from evidence")
        columns = [c[0] for c in result.description]
        rebuilt = {str(r[0]): {k: "" if v is None else str(v) for k, v in zip(columns, r, strict=True)} for r in result.fetchall()}
        if rebuilt != evidence:
            raise ValueError("retained residual evidence differs from rebuilt projections")
        for stamp, sid, cycle, seq, bbb, num, t, w, wd, p in db.execute(
            """select stamp,sid,cycle,seq,bbb,num,t,w,wd,p from read_parquet(?)
            where org='SBBR' and bu='ISAI01' and stamp in (select unnest(?)) order by cycle,num""",
            [[str(p) for p in raw_paths], stamps],
        ).fetchall():
            gdas[stamp].append((sid, cycle, seq, bbb, num, t, w, wd, p))
    cohort_stamps = {r[0] for r in cohort}
    out.mkdir(parents=True, exist_ok=False)
    counts = Counter()
    with (out / "cases.jsonl").open("x") as f:
        for pub in pubs:
            stamp = pub["stamp"]
            observed = ast.literal_eval(pub["observed"]) if pub["observed"] else None
            matching = []
            if isinstance(observed, tuple) and len(observed) == 4:
                for sha, record in by_stamp[stamp]:
                    matches = candidates(record["rows"], stamp, observed)
                    available = [field for field, value in zip(FIELDS, observed, strict=True) if value is not None]
                    common = None
                    for field in available:
                        identities = {tuple(x[:3]) for x in matches[field]}
                        common = identities if common is None else common & identities
                    matching.append(
                        {
                            "sha": sha,
                            "header": record["header"],
                            "fields": matches,
                            "all_available_fields_have_candidates": bool(available) and all(matches[k] for k in available),
                            "single_occurrences": sorted(common or []),
                        }
                    )
            label = evidence.get(stamp)
            if stamp not in cohort_stamps:
                category = "outside_934"
            elif label is None:
                category = "fixed_or_named"
            elif int(label["kind"]) < 4:
                category = "incomplete"
            elif (label["cycle"], label["seq"], label["bbb"]) != (label["target_cycle"], label["target_seq"], label["target_bbb"]):
                category = "cross_group"
            elif int(label["target"]) == 2 * int(label["i"]) - 1:
                category = "same_position"
            else:
                category = "same_violation"
            roster = None
            if label:
                group_key = (label["target_cycle"], label["target_seq"], label["target_bbb"])
                group = sorted((r for r in gdas[stamp] if r[1:4] == group_key), key=lambda r: r[4])
                if len({r[4] for r in group}) != len(group):
                    raise ValueError(f"duplicate record number: {stamp}")
                target_positions = [i for i, r in enumerate(group, 1) if r[0] == 86971]
                if target_positions != [int(label["target"])]:
                    raise ValueError(f"target position mismatch: {stamp}")
                same = group_key == (label["cycle"], label["seq"], label["bbb"])
                donor_positions = [i for i, r in enumerate(group, 1) if r[0] == int(label["sid"])] if same else []
                if same and donor_positions != [int(label["i"])]:
                    raise ValueError(f"donor position mismatch: {stamp}")
                positions = feasible_primary_positions(len(group), int(label["sid"]) == 86971) if same else []
                roster = {
                    "size": len(group),
                    "target_position": int(label["target"]),
                    "donor_position": int(label["i"]),
                    "same_group": same,
                    "feasible_positions_if_arbitrarily_reordered": positions,
                }
                if same and positions:
                    counts[category + "_arbitrary_reorder_feasible"] += 1
            gdas_matches = {field: [] for field in FIELDS}
            if isinstance(observed, tuple) and len(observed) == 4:
                for sid, cycle, seq, bbb, num, *raw_values in gdas[stamp]:
                    if sid <= 0:
                        continue
                    values = convert([None if v is None or v < 0 else v for v in raw_values])
                    for field, value, actual in zip(FIELDS, values, observed, strict=True):
                        if value is not None and actual is not None and value == actual:
                            gdas_matches[field].append([sid, cycle, seq, bbb, num])
                available = [field for field, value in zip(FIELDS, observed, strict=True) if value is not None]
                common = None
                for field in available:
                    identities = {tuple(x) for x in gdas_matches[field]}
                    common = identities if common is None else common & identities
                all_fields = bool(available) and all(gdas_matches[field] for field in available)
                if all_fields:
                    counts[category + "_gdas_fieldwise_possible"] += 1
                if common:
                    counts[category + "_gdas_single_record_possible"] += 1
                if all_fields and not common:
                    counts[category + "_gdas_mixed_only"] += 1
            counts[category] += 1
            if matching:
                counts[category + "_with_frame"] += 1
            if any(m["all_available_fields_have_candidates"] for m in matching):
                counts[category + "_fieldwise_possible"] += 1
            if any(m["single_occurrences"] for m in matching):
                counts[category + "_single_occurrence_possible"] += 1
            case = {
                "stamp": stamp,
                "category": category,
                "panel_result": pub["result"],
                "observed": observed,
                "frames": matching,
                "gdas_fields": gdas_matches,
                "roster": roster,
            }
            f.write(json.dumps(case, sort_keys=True) + "\n")
    summary = {
        "counts": dict(counts),
        "residual_classes": dict(classes),
        "frames": len(frames),
        "hours": len(manifest),
        "missing_hours": sorted(slots - set(manifest)),
        "cache_statuses": dict(statuses),
        "inputs_sha256": {
            "manifest": hashlib.sha256((snapshot / "manifest.sha256").read_bytes()).hexdigest(),
            "panel": hashlib.sha256(panel.read_bytes()).hexdigest(),
            "residual": hashlib.sha256(residual.read_bytes()).hexdigest(),
        },
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    study(*map(Path, sys.argv[1:]))
