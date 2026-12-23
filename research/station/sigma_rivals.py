"""Compare predeclared positional rivals on the frozen Source 412 replay.

Report both the historical flat-complete cohort and a symmetric cohort.
Missing observations and predictions are explicitly accounted for.
"""

import ast
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .sigma_compare import convert
from .sigma_world import snapshot_manifest, verify_cache

MODELS = ("flat", "fixed2", "own", "sorted_flat", "compact_complete", "next_flat", "compact_field", "primary_only", "previous_flat")
FIELDS = ("temperature", "wind_speed", "wind_direction")


def predictions(rows, index):
    flat = [cell for row in rows for cell in row[3]]
    ordered = [cell for row in sorted(rows, key=lambda row: row[0]) for cell in row[3]]
    compact = [cell for cell in flat if None not in convert(cell)[:3]]
    converted = [convert(cell)[:3] for cell in flat]
    columns = [[cell[j] for cell in converted if cell[j] is not None] for j in range(3)]

    def get(seq, i):
        return convert(seq[i])[:3] if 0 <= i < len(seq) else None

    return {
        "flat": get(flat, index),
        "fixed2": get(rows[index // 2][3], index % 2),
        "own": get(rows[index][3], 0),
        "sorted_flat": get(ordered, index),
        "compact_complete": get(compact, index),
        "next_flat": get(flat, index + 1),
        "previous_flat": get(flat, index - 1),
        "primary_only": get([row[3][0] for row in rows], index),
        "compact_field": tuple(col[index] if index < len(col) else None for col in columns),
    }


def symmetric_score(pred, obs):
    """Score each field and tuple without conditioning on any other model."""
    result = {}
    for model, value in pred.items():
        value = (None, None, None) if value is None else value
        fields = []
        for actual, expected in zip(value, obs, strict=True):
            fields.append(
                "observation_missing"
                if expected is None
                else "prediction_missing"
                if actual is None
                else "match"
                if actual == expected
                else "different"
            )
        result[model] = fields
    return result


def load_frames(root):
    frames = {}
    manifest = snapshot_manifest(root)
    files = sorted(root / "inputs" / name for name in manifest)
    for path in files:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != manifest[path.name]:
            raise ValueError("input digest mismatch")
        cache = root / "decoded-v2" / f"{path.stem}-{digest}.jsonl"
        verify_cache(cache)
        with cache.open() as stream:
            for line in stream:
                rec = json.loads(line)
                if "rows" not in rec:
                    continue
                offset, size, sha = rec["offset"], rec["size"], rec["sha"]
                if offset < 0 or hashlib.sha256(raw[offset : offset + size]).hexdigest() != sha:
                    raise ValueError("frame digest mismatch")
                if sha in frames and frames[sha]["rows"] != rec["rows"]:
                    raise ValueError("inconsistent duplicate frame")
                frames.setdefault(sha, rec)
    return files, frames


def compare(root, case_path):
    files, frames = load_frames(root)
    accounting = Counter()
    scores = defaultdict(Counter)
    pairs = defaultdict(Counter)
    distinguish = defaultdict(Counter)
    examples = {}
    symmetric = defaultdict(Counter)
    symmetric_pairs = defaultdict(Counter)
    seen = set()
    with case_path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            accounting["rows"] += 1
            accounting["outcome:" + row["outcome"]] += 1
            rec = frames.get(row["sha"])
            index = int(row["pos"]) - 1
            if row["ed"] not in ("18", "21") or rec is None or not 0 <= index < len(rec["rows"]):
                raise ValueError("unexpected release/frame/position")
            key = row["ed"], row["sha"], index
            if key in seen:
                raise ValueError("duplicate release/frame/position")
            seen.add(key)
            rows = rec["rows"]
            if str(rows[index][0]) != row["sid"] or rows[index][1] != row["stamp"] or rec["header"] != row["header"]:
                raise ValueError("case identity mismatch")
            if row["outcome"] in ("absent", "ambiguous", "identity", "mixed_time", "conflict"):
                continue
            if row["outcome"] not in ("match", "different", "incomplete_input", "incomplete_output"):
                raise ValueError("unrecognized case outcome")
            pred = predictions(rows, index)
            if tuple(ast.literal_eval(row["pred"]))[:3] != pred["flat"]:
                raise ValueError("case prediction mismatch")
            obs = tuple(ast.literal_eval(row["obs"]))[:3]
            expected = (
                "incomplete_output"
                if None in obs
                else "incomplete_input"
                if None in pred["flat"]
                else "match"
                if pred["flat"] == obs
                else "different"
            )
            if row["outcome"] != expected:
                raise ValueError("case outcome mismatch")
            suffix = row["header"].split()
            correction = suffix[-1] if len(suffix) == 4 else "none"
            strata = [
                ("all", "all"),
                ("release", row["ed"]),
                ("country", row["country"] or "(unknown)"),
                ("correction", correction),
                ("widths", "uniform2" if all(len(r[3]) == 2 for r in rows) else "mixed"),
            ]
            field_results = symmetric_score(pred, obs)
            for model, fields in field_results.items():
                triple = (
                    "observation_missing"
                    if None in obs
                    else "prediction_missing"
                    if "prediction_missing" in fields
                    else "match"
                    if all(x == "match" for x in fields)
                    else "different"
                )
                for dimension, group in strata:
                    symmetric[dimension, group, model, "tuple"][triple] += 1
                    for field, score in zip(FIELDS, fields, strict=True):
                        symmetric[dimension, group, model, field][score] += 1
            for model in MODELS[1:]:
                for field, a, b in zip(FIELDS, field_results["flat"], field_results[model], strict=True):
                    symmetric_pairs[model, field][a + "/" + b] += 1

                def tuple_result(fields, obs=obs):
                    return (
                        "observation_missing"
                        if None in obs
                        else "prediction_missing"
                        if "prediction_missing" in fields
                        else "match"
                        if all(x == "match" for x in fields)
                        else "different"
                    )

                symmetric_pairs[model, "tuple"][tuple_result(field_results["flat"]) + "/" + tuple_result(field_results[model])] += 1
            if row["outcome"] not in ("match", "different"):
                continue
            result = {}
            for model, value in pred.items():
                result[model] = "unavailable" if value is None or None in value else ("match" if value == obs else "different")
                for dimension, group in strata:
                    scores[dimension, group, model][result[model]] += 1
                if result[model] != "match":
                    examples.setdefault((model, result[model]), (row["ed"], row["sha"], row["pos"], row["country"], row["header"]))
            for model in MODELS[1:]:
                a, b = result["flat"], result[model]
                left, right = pred["flat"], pred[model]
                category = "unavailable" if right is None or None in right else "same" if left == right else "different"
                distinguish[model][category] += 1
                pairs[model][a + "/" + b] += 1
                if a != b:
                    examples.setdefault(
                        ("flat_vs_" + model, a + "/" + b), (row["ed"], row["sha"], row["pos"], row["country"], row["header"])
                    )
    if len(seen) != 2 * sum(len(rec["rows"]) for rec in frames.values()):
        raise ValueError("incomplete case inventory")
    return files, frames, accounting, scores, pairs, distinguish, examples, symmetric, symmetric_pairs


def main(root, cases, output):
    files, frames, accounting, scores, pairs, distinguish, examples, symmetric, symmetric_pairs = compare(root, cases)
    report = {
        "cases_sha256": hashlib.sha256(cases.read_bytes()).hexdigest(),
        "manifest_sha256": hashlib.sha256((root / "manifest.sha256").read_bytes()).hexdigest(),
        "containers": len(files),
        "decoded_unique_frames": len(frames),
        "accounting": dict(sorted(accounting.items())),
        "scores": {"/".join(k): dict(sorted(v.items())) for k, v in sorted(scores.items())},
        "pairs": {k: dict(sorted(v.items())) for k, v in sorted(pairs.items())},
        "distinguishability": {k: dict(sorted(v.items())) for k, v in sorted(distinguish.items())},
        "examples": {"/".join(k): v for k, v in sorted(examples.items())},
        "symmetric_scores": {"/".join(k): dict(sorted(v.items())) for k, v in sorted(symmetric.items())},
        "symmetric_pairs": {"/".join(k): dict(sorted(v.items())) for k, v in sorted(symmetric_pairs.items())},
    }
    with output.open("x") as stream:
        print(json.dumps(report, indent=2, sort_keys=True), file=stream)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
