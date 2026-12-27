"""Conditional independent arithmetic over the retained Osaka derived tables.

Not an independent acquisition, Bettong investigation, or source attestation.
"""

import csv
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from bettong.exact import format_rational, parse_rational

ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / "publications/papers/source412/evidence/Source412-v1/osaka"
MANIFEST = "91eb39be01979dc7a8511ef4a2061201c42b8a499d04aa6a5998b25a14ac29b2"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_inputs():
    manifest = (EVIDENCE / "SHA256SUMS").read_bytes()
    require(hashlib.sha256(manifest).hexdigest() == MANIFEST, "manifest digest")
    snapshots = {}
    for line in manifest.decode().splitlines():
        digest, name = line.split("  ", 1)
        require(Path(name).name == name, "manifest path")
        require(name not in snapshots, "duplicate manifest entry")
        snapshots[name] = (EVIDENCE / name).read_bytes()
        require(hashlib.sha256(snapshots[name]).hexdigest() == digest, "digest: " + name)

    def read(name):
        with io.StringIO(snapshots[name].decode("utf-8"), newline="") as f:
            return list(csv.DictReader(f))

    return read("daily.csv"), read("contributions.csv"), read("positions.csv")


def number(s):
    n = parse_rational(s)
    require(n.denominator == 1, "noninteger amount")
    return n.numerator


def calculate(daily, contributions, positions):
    require(len(daily) == 30 and [r["day"] for r in daily] == [f"2026-09-{i:02}" for i in range(1, 31)], "daily frame")
    require(len(contributions) == len(positions) == 560, "contribution frame")
    require(len({r["time"] for r in contributions}) == 560, "duplicate time")
    original, changed, counts = [0] * 30, [0] * 30, Counter()
    sep27 = []
    timing = []
    for c, p in zip(contributions, positions, strict=True):
        day = number(c["day"])
        require(1 <= day <= 30 and c["time"] == p["time"] and c["time"].startswith(f"2026-09-{day:02}T"), "time alignment")
        stamp = c["time"]
        if stamp.endswith("T24:00:00"):
            normalized = datetime.fromisoformat(stamp[:10]) + timedelta(days=1)
            timing.append({"printed": stamp, "normalized_utc": normalized.isoformat()})
        else:
            datetime.fromisoformat(stamp)
        require(c["position"] in ("True", "False") and c["strict"] in ("True", "False"), "boolean")
        require(p["named_reports"] in ("0", "1") and p["blank_codes"] in ("0", "1"), "flags")
        positional = False
        if p["named_reports"] == "1":
            index = number(p["receiver_index"])
            require(index >= 0 and (number(p["test_index"]), number(p["test_slot"])) == divmod(index, 2), "position index")
            require(all(p[k] in ("0", "1") for k in ("is_kagoshima", "same_time", "amount_matches")), "position predicates")
            positional = p["is_kagoshima"] == p["same_time"] == p["amount_matches"] == "1" and p["period_hours"] == "6"
        require(positional == (c["position"] == "True"), "position mismatch")
        pub = number(c["pub"])
        own = number(c["own"]) if c["own"] not in ("", "None") else None
        kag = number(c["kag"]) if c["kag"] not in ("", "None") else None
        named = number(c["named10"]) if c["named10"] not in ("", "None") else None
        strict = (
            positional
            and kag == pub
            and own is not None
            and named is not None
            and named >= 0
            and named * 100 == own
            and p["blank_codes"] == "1"
        )
        require(strict == (c["strict"] == "True"), "strict mismatch")
        original[day - 1] += pub
        changed[day - 1] += own if strict else pub
        counts["position"] += positional
        counts["strict"] += strict
        counts["different"] += strict and pub != own
        counts["changed_published_zero"] += strict and pub == 0 and own != pub
        if day == 6:
            counts["six_terms"] += 1
            if strict:
                counts["six_strict"] += 1
                counts["six_original"] += pub
                counts["six_replacement"] += own
        if day == 27 and strict and pub > 0:
            sep27.append((stamp, pub, own))
    d = [{k: number(row[k]) for k in ("ssod", "ref", "alt", "gfs", "ifs", "matched6h")} for row in daily]
    require(original == [r["ssod"] for r in d] and changed == [r["matched6h"] for r in d], "daily substitution mismatch")
    require(
        dict(counts)
        == {
            "position": 371,
            "strict": 367,
            "different": 167,
            "changed_published_zero": 81,
            "six_terms": 20,
            "six_strict": 12,
            "six_original": 75500,
            "six_replacement": 0,
        },
        "selection totals",
    )
    require(
        [s[0][11:13] for s in sep27] == ["16", "17", "19", "20"]
        and sum(s[1] for s in sep27) == 329000
        and sum(s[2] for s in sep27) == 8500,
        "four terms",
    )
    require(timing == [{"printed": "2026-09-03T24:00:00", "normalized_utc": "2026-09-04T00:00:00"}], "24 hour label")
    four = original.copy()
    four[26] += sum(s[2] - s[1] for s in sep27)
    scenarios = {
        "ssod": original,
        "four_terms": four,
        "all_qualifying": changed,
        "jma_01_24": [r["ref"] for r in d],
        "jma_00_23": [r["alt"] for r in d],
    }
    result = {}
    for name, values in scenarios.items():
        errors = {model: [abs(row[model] - value) for row, value in zip(d, values, strict=True)] for model in ("gfs", "ifs")}
        sums = {m: sum(e) for m, e in errors.items()}
        result[name] = {
            "total_mm": format_rational(parse_rational(sum(values)) / 1000),
            "gfs_mae_mm": format_rational(parse_rational(sums["gfs"]) / 30000),
            "ifs_mae_mm": format_rational(parse_rational(sums["ifs"]) / 30000),
            "gap_mm": format_rational(parse_rational(sums["gfs"] - sums["ifs"]) / 30000),
        }
    events = {}
    for i in (5, 27):
        row = d[i]
        events[daily[i]["day"]] = {
            "ssod": original[i],
            "substitution": changed[i],
            "jma_01_24": row["ref"],
            "jma_00_23": row["alt"],
            "gfs": row["gfs"],
            "ifs": row["ifs"],
            "classification": {
                m: {
                    "before": ("hit" if original[i] >= 50000 else "false_alarm"),
                    "after": ("hit" if changed[i] >= 50000 else "false_alarm"),
                }
                for m in ("gfs", "ifs")
                if row[m] >= 50000
            },
        }
    require([daily[i]["day"] for i, r in enumerate(d) if max(r["gfs"], r["ifs"]) >= 50000] == ["2026-09-06", "2026-09-28"], "event dates")
    require((original[5], changed[5], original[27], changed[27]) == (115000, 39500, 2000, 61500), "event substitutions")
    expected = {
        "ssod": ("1328", "627781/15000", "21523/500", "-17909/15000"),
        "four_terms": ("2015/2", "246203/7500", "504787/15000", "-4127/5000"),
        "all_qualifying": ("2241/2", "427469/15000", "223267/7500", "-1271/1000"),
        "jma_01_24": ("244", "49927/5000", "27419/3000", "6343/7500"),
        "jma_00_23": ("244", "150281/15000", "28019/3000", "5093/7500"),
    }
    require(
        all(tuple(result[k][f] for f in ("total_mm", "gfs_mae_mm", "ifs_mae_mm", "gap_mm")) == v for k, v in expected.items()),
        "table 4 exact scores",
    )
    return {
        "scope": "conditional derived-table arithmetic; not independent source verification",
        "source_manifest_sha256": MANIFEST,
        "selection_counts": dict(counts),
        "four_positive_terms": sep27,
        "time_normalization": timing,
        "table4_exact_mm": result,
        "figure1_millimetre_thousandths": events,
    }


def main():
    daily, contributions, positions = read_inputs()
    result = calculate(daily, contributions, positions)
    # Deliberately corrupt distinct assumptions and demand rejection.
    for name, rows, index, field, replacement in [
        ("frame", daily, 0, "day", "2026-09-02"),
        ("alignment", positions, 0, "time", "2026-09-02T01:00:00"),
        ("selection", contributions, 0, "strict", "False"),
        ("amount", daily, 0, "gfs", "251"),
    ]:
        altered = [dict(r) for r in rows]
        altered[index][field] = replacement
        arguments = [daily, contributions, positions]
        arguments[{"frame": 0, "alignment": 2, "selection": 1, "amount": 0}[name]] = altered
        try:
            calculate(*arguments)
        except (ValueError, KeyError):
            continue
        raise AssertionError("negative test accepted: " + name)
    result["negative_tests"] = ["frame", "alignment", "selection", "amount"]
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
