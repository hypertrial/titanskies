"""Freeze WIS2 field predictions before examining a later GHCNh release."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .boundary_order import predict
from .trace_compare import BASE, SCALE, VARS
from .trace_wis import KEYS

FIELDS = dict(zip(KEYS, zip(VARS, BASE, SCALE, strict=True), strict=True))
MODELS = ("shifted", "named_primary", "donor_primary")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode()


def convert(value, base, scale):
    return None if value is None else (value - base) * scale


def make_forecasts(data):
    candidates = defaultdict(set)
    counts = Counter()
    for line in data.splitlines():
        env = json.loads(line)
        for frame in env["frames"]:
            counts["frames"] += 1
            if frame.get("status") != "decoded" or frame.get("n", 0) < 2 or not frame.get("predictions"):
                counts["excluded_frames"] += 1
                continue
            rows = frame["rows"]
            if len(rows) != frame["n"] or len({r["sid"] for r in rows}) != len(rows) or len({r["stamp"] for r in rows}) != 1:
                raise ValueError("invalid roster")
            if predict(rows) != frame["predictions"]:
                raise ValueError("prediction disagrees with roster")
            by_id = {r["sid"]: r for r in rows}
            stamp = rows[0]["stamp"]
            datetime.strptime(stamp, "%Y%m%d%H%M")
            if stamp[-2:] != "00":
                counts["non_hour_frames"] += 1
                continue
            predictions = list(frame["predictions"])
            for j, field in enumerate(KEYS):
                widths = {len(row["cells"][j]) for row in rows}
                if len(widths) < 2 or 0 in widths:
                    continue
                flat = [(row["sid"], k, v) for row in rows for k, v in enumerate(row["cells"][j], 1)]
                for row, (sid, occurrence, v) in zip(rows, flat[: len(rows)], strict=True):
                    predictions.append(
                        dict(field=field, donor=sid, occurrence=occurrence, pred=v, target=row["sid"], own=row["cells"][j][0])
                    )
            for p in predictions:
                field = p["field"]
                variable, base, scale = FIELDS[field]
                j = list(KEYS).index(field)
                target, donor = by_id[p["target"]], by_id[p["donor"]]
                if not target["cells"][j] or not donor["cells"][j]:
                    raise ValueError("missing primary cell")
                if p["own"] != target["cells"][j][0]:
                    raise ValueError("prediction disagrees with target")
                values = tuple(convert(v, base, scale) for v in (p["pred"], p["own"], donor["cells"][j][0]))
                candidates[(stamp, p["target"], variable)].add((p["donor"], p["occurrence"], *values))
    result = []
    for (stamp, sid, variable), variants in sorted(candidates.items()):
        result.append(dict(stamp=stamp, sid=sid, variable=variable, variants=[list(v) for v in sorted(variants, key=str)]))
    if not result:
        raise ValueError("no eligible predictions")
    counts["slots"] = len(result)
    counts["conflicting_slots"] = sum(len(r["variants"]) != 1 for r in result)
    return result, dict(counts)


def freeze(source, output):
    data = source.read_bytes()
    rows, counts = make_forecasts(data)
    body = canonical(
        dict(
            format="sigma-blind-v1",
            created_utc=datetime.now(UTC).isoformat(),
            source_sha256=digest(data),
            code_sha256={
                p: digest(Path(__file__).with_name(p).read_bytes())
                for p in ("sigma_blind.py", "boundary_order.py", "trace_compare.py", "trace_wis.py")
            },
            counts=counts,
            rows=rows,
        )
    )
    with output.open("xb") as f:
        f.write(body)
    print("freeze_sha256", digest(body), "counts", counts)
    return digest(body)


def load_publications(folder, wanted, excluded=None):
    index = defaultdict(list)
    files = sorted(folder.glob("*.psv"))
    if not files:
        raise ValueError("no PSV files")
    hashes = {}
    for path in files:
        data = path.read_bytes()
        hashes[path.name] = digest(data)
        for row in csv.DictReader(data.decode("utf-8-sig").splitlines(), delimiter="|"):
            if row["DATE"][10:] == "T24:00:00":
                datetime.strptime(row["DATE"][:10], "%Y-%m-%d")
                if excluded is not None:
                    excluded["hour_24"] += 1
                continue
            stamp = datetime.fromisoformat(row["DATE"])
            if stamp.second or stamp.microsecond or stamp.utcoffset() not in (None, UTC.utcoffset(stamp)):
                raise ValueError("non-UTC or sub-minute publication time")
            ids = {row.get(k + "_Source_Station_ID", "") for k in VARS}
            for native in ids:
                if len(native) == 9 and native.startswith("WMO-") and native[4:].isdigit():
                    key = (stamp.strftime("%Y%m%d%H%M"), int(native[4:]))
                    if key in wanted:
                        index[key].append((path.name, row))
    return index, hashes


def observation(entries, sid, variable):
    if not entries:
        return "no_identified_row", None
    if len(entries) != 1:
        return "ambiguous_rows", None
    row = entries[0][1]
    value = row[variable]
    source = row[variable + "_Source_Code"]
    report = row[variable + "_Report_Type"]
    native = row[variable + "_Source_Station_ID"]
    if row[variable + "_Measurement_Code"] or row[variable + "_Quality_Code"]:
        return "flagged", None
    if (source, report, native) != ("412", "FM94_1", f"WMO-{sid:05d}"):
        return "other_or_unidentified_source", None
    if not value:
        return "missing", None
    try:
        number = Decimal(value) * 1000
        if not number.is_finite() or number != int(number):
            return "invalid_value", None
        return "numeric", int(number)
    except (InvalidOperation, ValueError, OverflowError):
        return "invalid_value", None


def score(frozen, commitment, folder, output):
    raw = frozen.read_bytes()
    if digest(raw) != commitment.lower():
        raise ValueError("freeze digest mismatch")
    forecast = json.loads(raw)
    if forecast["format"] != "sigma-blind-v1":
        raise ValueError("unknown freeze format")
    wanted = {(r["stamp"], r["sid"]) for r in forecast["rows"]}
    excluded = Counter()
    index, hashes = load_publications(folder, wanted, excluded)
    counts = Counter()
    details = []
    for r in forecast["rows"]:
        status, observed = observation(index.get((r["stamp"], r["sid"]), []), r["sid"], r["variable"])
        counts[(r["variable"], "observation", status)] += 1
        item = dict(stamp=r["stamp"], sid=r["sid"], variable=r["variable"], observation_status=status, observed=observed)
        if len(r["variants"]) != 1:
            counts[(r["variable"], "forecast", "conflict")] += 1
            item["forecast_status"] = "conflict"
        else:
            item["forecast_status"] = "unique"
            values = r["variants"][0][2:]
            for model, predicted in zip(MODELS, values, strict=True):
                if status not in ("numeric", "missing"):
                    outcome = "unresolved"
                elif predicted is None:
                    outcome = "both_missing" if status == "missing" else "prediction_missing"
                elif status == "missing":
                    outcome = "observation_missing"
                else:
                    outcome = "equal" if predicted == observed else "different"
                counts[(r["variable"], model, outcome)] += 1
            item["predictions"] = dict(zip(MODELS, values, strict=True))
        details.append(item)
    result = dict(
        format="sigma-blind-score-v1",
        freeze_sha256=digest(raw),
        publication_sha256=hashes,
        excluded_publication_rows=dict(excluded),
        counts=[dict(variable=a, group=b, status=c, count=n) for (a, b, c), n in sorted(counts.items())],
        rows=details,
    )
    body = canonical(result)
    with output.open("xb") as f:
        f.write(body)
    print("score_sha256", digest(body), "slots", len(details))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("source", type=Path)
    f.add_argument("output", type=Path)
    s = sub.add_parser("score")
    s.add_argument("frozen", type=Path)
    s.add_argument("commitment")
    s.add_argument("publication_folder", type=Path)
    s.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "freeze":
        freeze(args.source, args.output)
    else:
        score(args.frozen, args.commitment, args.publication_folder, args.output)


if __name__ == "__main__":
    main()
