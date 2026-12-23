"""Frozen Belgian input forecasts, retrospective scoring, and external timestamp checks.

Forecast creation never opens a publication. Timestamp verification requires an
independently obtained RFC 3161 response and a caller-supplied trusted CA bundle.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import subprocess
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .trace_compare import VARS, WIDTH, observed, value
from .trace_pilot import ROSTER, forecasts


def digest(data):
    return hashlib.sha256(data).hexdigest()


def derived_humidity(temperature, dew):
    if temperature is None or dew is None:
        return None
    t, d = temperature / 1000, dew / 1000
    if not (-100 <= t <= 100 and -100 <= d <= 100):
        return None
    return math.floor(100 * math.exp(17.67 * d / (243.5 + d) - 17.67 * t / (243.5 + t)) + 0.5) * 1000


def extend(data):
    rows = list(csv.DictReader(io.StringIO(data.decode())))
    if not rows:
        raise ValueError("no complete forecast groups")
    fields = list(rows[0]) + ["pred_derived_relative_humidity", "own_derived_relative_humidity"]
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fields, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        for model in ("pred", "own"):
            vals = [int(row[f"{model}_{v}"]) if row[f"{model}_{v}"] else None for v in ("temperature", "dew_point_temperature")]
            row[f"{model}_derived_relative_humidity"] = derived_humidity(*vals)
        writer.writerow(row)
    return out.getvalue().encode()


def make_pilot(batch, output):
    manifest_bytes = (batch / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    paths = []
    # Verify all frozen artifacts; only original notices are used as model input.
    for name, expected in manifest["sha256"].items():
        if Path(name).name != name or digest((batch / name).read_bytes()) != expected:
            raise ValueError(f"frozen artifact mismatch: {name}")
        if name.endswith(".json") and name != "manifest.json":
            paths.append(batch / name)
    if not paths:
        raise ValueError("no frozen notices")
    raw, n, gaps = forecasts(sorted(paths), manifest["expected_hours"])
    if n != manifest["n"] or gaps != manifest["incomplete_groups"] or raw != (batch / "forecast.csv").read_bytes():
        raise ValueError("pilot replay differs from manifest")
    data = extend(raw)
    output.mkdir(parents=True, exist_ok=False)
    (output / "forecast.csv").write_bytes(data)
    (output / "inputs.json").write_text(
        json.dumps(
            {
                "status": "pilot, not prospective evidence",
                "model_sha256": digest(Path(__file__).read_bytes()),
                "source_manifest_sha256": digest(manifest_bytes),
                "inputs": {p.name: digest(p.read_bytes()) for p in paths},
                "forecast_sha256": digest(data),
                "rows": n,
                "incomplete_groups": gaps,
            },
            sort_keys=True,
            indent=2,
        )
        + "\n"
    )
    return n, gaps, digest(data)


def historical_forecast(notices):
    groups = defaultdict(list)
    with notices.open(newline="") as f:
        for row in csv.DictReader(f):
            if row["org"] == "EBUM":
                groups[row["stamp"], row["bu"]].append(row)
    by_hour = Counter(stamp for stamp, _ in groups)
    rows = []
    for (stamp, header), group in sorted(groups.items()):
        group.sort(key=lambda r: int(r["sid"]))
        if not header or by_hour[stamp] != 1 or tuple(int(r["sid"]) for r in group) != ROSTER:
            raise ValueError(f"incomplete or ambiguous roster: {stamp} {header}")
        vectors = [[value(r, j, k) for r in group for k in range(width)] for j, width in enumerate(WIDTH)]
        for i, row in enumerate(group):
            entry = {"stamp": stamp, "sid": row["sid"]}
            for j, name in enumerate(VARS):
                entry["pred_" + name] = vectors[j][i]
                entry["own_" + name] = value(row, j, 0)
            for model in ("pred", "own"):
                entry[model + "_derived_relative_humidity"] = derived_humidity(
                    entry[model + "_temperature"], entry[model + "_dew_point_temperature"]
                )
            rows.append(entry)
    if not rows:
        raise ValueError("no historical input groups")
    return rows


def score(rows, publication, start, end):
    if start >= end:
        raise ValueError("invalid scoring interval")
    original_count = len(rows)
    rows = [r for r in rows if start <= r["stamp"] < end]
    with publication.open(newline="") as f:
        reader = csv.DictReader(f, delimiter="|")
        required = {"STATION", "DATE"} | {v + suffix for v in VARS for suffix in ("", "_Source_Code", "_Report_Type", "_Source_Station_ID")}
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames) or not required.issubset(reader.fieldnames):
            raise ValueError("invalid publication header")
        published = list(reader)
        if any(None in r or None in r.values() for r in published):
            raise ValueError("invalid publication row")
    actual = {}
    for row in published:
        stamp = datetime.fromisoformat(row["DATE"])
        if stamp.tzinfo is not None or stamp.second or stamp.microsecond or not row["STATION"].startswith("BEM000"):
            raise ValueError("unexpected Belgian station or timestamp")
        key = stamp.strftime("%Y%m%d%H%M"), int(row["STATION"][-5:])
        if row["STATION"] != f"BEM000{key[1]:05}":
            raise ValueError("station alias")
        if key in actual:
            raise ValueError(f"duplicate publication key {key}")
        actual[key] = row
    if not any((r["stamp"], int(r["sid"])) in actual for r in rows):
        raise ValueError("no overlapping publication keys")
    counts = defaultdict(Counter)
    joint = Counter()
    seen = set()
    for row in rows:
        key = row["stamp"], int(row["sid"])
        if key in seen:
            raise ValueError(f"duplicate forecast key {key}")
        seen.add(key)
        pub = actual.get(key)
        for model in ("pred", "own"):
            actual_group = [observed(pub, j) for j in range(4)]
            predicted_group = [row[model + "_" + v] for v in VARS[:4]]
            joint[model] += actual_group == predicted_group
            for j, variable in enumerate(VARS):
                names = [variable] + (["derived_relative_humidity"] if variable == "relative_humidity" else [])
                obs = observed(pub, j)
                for name in names:
                    predicted = row[model + "_" + name]
                    c = counts[model, name]
                    c["slots"] += 1
                    c["publication_row_missing"] += pub is None
                    c["observed_missing"] += obs is None
                    c["prediction_missing"] += predicted is None
                    c["both_missing"] += obs is None and predicted is None
                    c["comparable"] += obs is not None and predicted is not None
                    c["equal"] += obs is not None and predicted is not None and obs == predicted
    return {
        "interval_start_inclusive": start,
        "interval_end_exclusive": end,
        "forecast_rows_outside_interval": original_count - len(rows),
        "forecast_rows": len(rows),
        "publication_rows": len(published),
        "unmatched_publication_rows": len(set(actual) - seen),
        "joint_first_four_including_absence": dict(joint),
        "scores": [
            {
                "hypothesis": model,
                "variable": var,
                **{
                    k: c[k]
                    for k in (
                        "slots",
                        "publication_row_missing",
                        "observed_missing",
                        "prediction_missing",
                        "both_missing",
                        "comparable",
                        "equal",
                    )
                },
            }
            for (model, var), c in sorted(counts.items())
        ],
    }


def score_frozen(batch, publication):
    manifest = json.loads((batch / "inputs.json").read_bytes())
    data = (batch / "forecast.csv").read_bytes()
    if digest(data) != manifest["forecast_sha256"]:
        raise ValueError("forecast digest")
    rows = list(csv.DictReader(io.StringIO(data.decode())))
    if not rows or len(rows) != manifest["rows"]:
        raise ValueError("forecast count")
    for row in rows:
        for model in ("pred", "own"):
            for variable in (*VARS, "derived_relative_humidity"):
                key = model + "_" + variable
                row[key] = None if row[key] == "" else int(row[key])
    stamps = [r["stamp"] for r in rows]
    last = datetime.strptime(max(stamps), "%Y%m%d%H%M") + timedelta(minutes=1)
    result = score(rows, publication, min(stamps), last.strftime("%Y%m%d%H%M"))
    result.update(
        status="pilot only, timing and coverage unverified",
        forecast_sha256=digest(data),
        publication_sha256=digest(publication.read_bytes()),
    )
    return result


def verify_timestamp(forecast, response, ca_file):
    # OpenSSL validates the token signature, TSA purpose, certificate chain and
    # message imprint against the exact forecast bytes; no request is submitted.
    cmd = ["openssl", "ts", "-verify", "-in", str(response), "-data", str(forecast), "-CAfile", str(ca_file)]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    result = subprocess.run(["openssl", "ts", "-reply", "-in", str(response), "-text"], check=True, capture_output=True, text=True)
    times = [line.split(":", 1)[1].strip() for line in result.stdout.splitlines() if line.startswith("Time stamp:")]
    if len(times) != 1:
        raise ValueError("timestamp missing or ambiguous")
    timestamp = datetime.strptime(times[0], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
    return {
        "forecast_sha256": digest(forecast.read_bytes()),
        "timestamp_utc": timestamp.isoformat(),
        "token_signature_and_imprint": "verified",
        "prospective_status": "unverified: independent outcome-availability cutoff required",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pilot")
    p.add_argument("batch", type=Path)
    p.add_argument("output", type=Path)
    p = sub.add_parser("retrospective")
    p.add_argument("notices", type=Path)
    p.add_argument("publication", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--start", required=True, help="inclusive UTC YYYYMMDDHHMM")
    p.add_argument("--end", required=True, help="exclusive UTC YYYYMMDDHHMM")
    p = sub.add_parser("score-frozen")
    p.add_argument("batch", type=Path)
    p.add_argument("publication", type=Path)
    p = sub.add_parser("verify-timestamp")
    p.add_argument("forecast", type=Path)
    p.add_argument("response", type=Path)
    p.add_argument("ca_file", type=Path)
    args = parser.parse_args()
    if args.command == "pilot":
        print(make_pilot(args.batch, args.output))
    elif args.command == "score-frozen":
        print(json.dumps(score_frozen(args.batch, args.publication), sort_keys=True, indent=2))
    elif args.command == "retrospective":
        for stamp in (args.start, args.end):
            datetime.strptime(stamp, "%Y%m%d%H%M")
        result = score(historical_forecast(args.notices), args.publication, args.start, args.end)
        result.update(
            {
                "status": "retrospective, fitted hypotheses",
                "notices_sha256": digest(args.notices.read_bytes()),
                "publication_sha256": digest(args.publication.read_bytes()),
            }
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x") as f:
            json.dump(result, f, sort_keys=True, indent=2)
            f.write("\n")
        print(
            json.dumps(
                {
                    "forecast_rows": result["forecast_rows"],
                    "publication_rows": result["publication_rows"],
                    "unmatched_publication_rows": result["unmatched_publication_rows"],
                }
            )
        )
    else:
        print(json.dumps(verify_timestamp(args.forecast, args.response, args.ca_file), sort_keys=True))


if __name__ == "__main__":
    main()
