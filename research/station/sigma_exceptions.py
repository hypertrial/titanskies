"""Describe unresolved wind candidates and shifted-primary misses without resolving them.

Input is the cases.csv produced by sigma_compare for the frozen inputs. Output
contains station identifiers and values; keep it on the local data drive.
"""

import argparse
import ast
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

FIELDS = ("temperature", "speed", "direction", "pressure")


def vector(text):
    value = ast.literal_eval(text) if text else None
    if value is not None and (not isinstance(value, tuple) or len(value) != 4 or any(x is not None and type(x) is not int for x in value)):
        raise ValueError(f"invalid value tuple: {text!r}")
    return value


def comparable(a, b, indexes):
    return a is not None and b is not None and all(a[i] is not None and b[i] is not None for i in indexes)


def diagnose(rows, edition="21"):
    groups = defaultdict(list)
    frame_ids = defaultdict(Counter)
    rows = list(rows)
    for row in rows:
        if row["ed"] == edition:
            frame_ids[row["sha"]][row["sid"]] += 1
    for row in rows:
        if row["ed"] == edition and row["country"] and row["sid"] != "0":
            groups[(row["sid"], row["stamp"])].append(row)
    wind, misses = [], []
    for (sid, stamp), cases in sorted(groups.items()):
        candidates = [r for r in cases if r["occurrence"] == "2" and r["code"] == "9"]
        if candidates and all(r["wind"] == "unresolved" for r in cases):
            statuses = sorted({r["outcome"] for r in candidates})
            item = {"sid": sid, "stamp": stamp, "country": cases[0]["country"], "statuses": statuses, "candidates": []}
            for r in candidates:
                pred, obs = vector(r["pred"]), vector(r["obs"])
                indexes = (1, 2)
                item["candidates"].append(
                    {
                        "sha": r["sha"],
                        "header": r["header"],
                        "position": int(r["pos"]),
                        "donor": r["donor"],
                        "outcome": r["outcome"],
                        "target_frequency": frame_ids[r["sha"]][sid],
                        "donor_frequency": frame_ids[r["sha"]][r["donor"]],
                        "predicted": pred,
                        "observed": obs,
                        "missing_predicted": [FIELDS[i] for i in indexes if pred is None or pred[i] is None],
                        "missing_observed": [FIELDS[i] for i in indexes if obs is None or obs[i] is None],
                        "wind_equal": pred[1:3] == obs[1:3] if comparable(pred, obs, indexes) else None,
                    }
                )
            wind.append(item)
        for r in cases:
            if r["country"] == "BR" and r["occurrence"] == "1" and r["donor"] != sid and r["outcome"] == "different":
                pred, own, obs = map(vector, (r["pred"], r["own"], r["obs"]))
                misses.append(
                    {
                        "sid": sid,
                        "stamp": stamp,
                        "sha": r["sha"],
                        "header": r["header"],
                        "position": int(r["pos"]),
                        "donor": r["donor"],
                        "predicted": pred,
                        "own": own,
                        "observed": obs,
                        "primary_hits": int(r["primary_hits"]),
                        "statistic_hits": int(r["stat_hits"]),
                    }
                )
    return {"edition": edition, "unresolved_wind": wind, "brazil_primary_misses": misses}


def summarize(result):
    cases = result["unresolved_wind"]
    candidates = [c for item in cases for c in item["candidates"]]
    by_status = {}
    for status in sorted({s for item in cases for s in item["statuses"]}):
        selected = [item for item in cases if status in item["statuses"]]
        rows = [c for item in selected for c in item["candidates"]]
        by_status[status] = {
            "keys": len(selected),
            "candidate_rows": len(rows),
            "countries": dict(sorted(Counter(item["country"] for item in selected).items())),
            "missing_predicted": dict(sorted(Counter("+".join(c["missing_predicted"]) or "none" for c in rows).items())),
            "missing_observed": dict(sorted(Counter("+".join(c["missing_observed"]) or "none" for c in rows).items())),
            "comparable_equal_components": dict(
                sorted(
                    Counter(
                        FIELDS[i]
                        for c in rows
                        for i in (1, 2)
                        if c["predicted"] is not None
                        and c["observed"] is not None
                        and c["predicted"][i] is not None
                        and c["observed"][i] is not None
                        and c["predicted"][i] == c["observed"][i]
                    ).items()
                )
            ),
        }
    return {
        "unresolved_keys": len(cases),
        "by_status": by_status,
        "statuses": dict(sorted(Counter("/".join(x["statuses"]) for x in cases).items())),
        "countries": dict(sorted(Counter(x["country"] for x in cases).items())),
        "candidate_rows": len(candidates),
        "candidate_wind_comparisons": dict(sorted(Counter(str(c["wind_equal"]) for c in candidates).items())),
        "missing_predicted_wind_components": dict(sorted(Counter(k for c in candidates for k in c["missing_predicted"]).items())),
        "missing_observed_wind_components": dict(sorted(Counter(k for c in candidates for k in c["missing_observed"]).items())),
        "brazil_primary_miss_rows": len(result["brazil_primary_misses"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("output", type=Path, help="new JSON file outside the repository")
    parser.add_argument("--edition", default="21")
    args = parser.parse_args()
    with args.cases.open(newline="") as f:
        result = diagnose(csv.DictReader(f), args.edition)
    result["summary"] = summarize(result)
    with args.output.open("x") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
