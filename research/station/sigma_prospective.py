"""Prepare a local timestamp request for two input-only pilot forecasts.

No network, publication outcomes, or claim of prospective credit is involved.
"""

import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from .sigma_blind import canonical, make_forecasts


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_pilot(source, forecast, code):
    data = source.read_bytes()
    frozen = json.loads(forecast.read_bytes())
    if frozen.get("format") != "sigma-blind-v1" or frozen.get("source_sha256") != hashlib.sha256(data).hexdigest():
        raise ValueError("forecast source digest mismatch")
    expected_code = frozen.get("code_sha256", {})
    if set(expected_code) != set(code) or any(sha(code[name]) != expected_code[name] for name in code):
        raise ValueError("forecast code digest mismatch")
    rows, counts = make_forecasts(data)
    if rows != frozen.get("rows") or counts != frozen.get("counts"):
        raise ValueError("forecast replay mismatch")
    return rows, counts


def metrics(rows, counts):
    variables = Counter(r["variable"] for r in rows)
    comparisons = Counter()
    for r in rows:
        if len(r["variants"]) != 1:
            comparisons["conflicting_slots"] += 1
            continue
        shifted, named, donor = r["variants"][0][2:]
        for name, a, b in (("shifted_named", shifted, named), ("shifted_donor", shifted, donor)):
            if a is None or b is None:
                comparisons[name + "_missing"] += 1
            elif a == b:
                comparisons[name + "_equal"] += 1
            else:
                comparisons[name + "_different"] += 1
    stamps = sorted({r["stamp"] for r in rows})
    weeks = sorted({datetime.strptime(s, "%Y%m%d%H%M").date().isocalendar()[:2] for s in stamps})
    return {
        "counts": counts,
        "stations": len({r["sid"] for r in rows}),
        "station_minutes": len({(r["stamp"], r["sid"]) for r in rows}),
        "stamps": stamps,
        "iso_weeks": weeks,
        "variables": dict(sorted(variables.items())),
        "model_comparisons": dict(sorted(comparisons.items())),
    }


def overlap(first, second):
    def keyed(rows):
        result = {(r["stamp"], r["sid"], r["variable"]): r["variants"] for r in rows}
        if len(result) != len(rows):
            raise ValueError("duplicate forecast key")
        return result

    a, b = keyed(first), keyed(second)
    common = a.keys() & b.keys()
    equal = sum(a[k] == b[k] for k in common)
    return {
        "shared_stations": len({r["sid"] for r in first} & {r["sid"] for r in second}),
        "shared_station_minutes": len({(r["stamp"], r["sid"]) for r in first} & {(r["stamp"], r["sid"]) for r in second}),
        "shared_slots": len(common),
        "identical_variant_sets": equal,
        "different_variant_sets": len(common) - equal,
        "first_only_slots": len(a.keys() - b.keys()),
        "second_only_slots": len(b.keys() - a.keys()),
    }


def audit_payloads(source, folders):
    results = Counter()
    for line in source.read_bytes().splitlines():
        envelope = json.loads(line)
        name = envelope["file"]
        if Path(name).name != name or not name.endswith(".bin"):
            raise ValueError("unsafe envelope filename")
        candidates = [folder / name for folder in folders if (folder / name).is_file()]
        if any(hashlib.sha512(p.read_bytes()).hexdigest() == envelope["sha512"] for p in candidates):
            results["verified"] += 1
        elif candidates:
            results["digest_not_found"] += 1
        else:
            results["missing"] += 1
    return dict(results)


def prepare(root, output):
    here = Path(__file__).parent
    source1 = root / "blind-early/ordered.jsonl"
    source2 = root / "envelopes/20261223T150718.661267Z/ordered.jsonl"
    forecast1, forecast2 = root / "blind-early/forecast.json", root / "blind-15/forecast.json"
    common_code = {name: here / name for name in ("boundary_order.py", "trace_compare.py", "trace_wis.py")}
    code1 = {**common_code, "sigma_blind.py": root / "blind-early/frozen-code.py"}
    code2 = {**common_code, "sigma_blind.py": here / "sigma_blind.py"}
    first, count1 = read_pilot(source1, forecast1, code1)
    second, count2 = read_pilot(source2, forecast2, code2)
    files = {
        "early_source": source1,
        "early_forecast": forecast1,
        "early_model": code1["sigma_blind.py"],
        "later_source": source2,
        "later_forecast": forecast2,
        "later_model": code2["sigma_blind.py"],
        "later_index": source2.parent / "index.csv",
        "protocol": Path("docs/research/source412/trace-validation.md"),
        "commitment_code": Path(__file__),
        **{f"dependency_{k}": v for k, v in common_code.items()},
    }
    payloads = {
        "early": audit_payloads(source1, sorted((root / "envelopes").iterdir())),
        "later": audit_payloads(source2, [source2.parent]),
    }
    first_payloads = {json.loads(line)["sha512"] for line in source1.read_bytes().splitlines()}
    second_payloads = {json.loads(line)["sha512"] for line in source2.read_bytes().splitlines()}
    payloads["shared_sha512"] = len(first_payloads & second_payloads)
    report = {
        "payloads": payloads,
        "format": "sigma-prospective-local-v1",
        "files_sha256": {k: sha(v) for k, v in sorted(files.items())},
        "pilots": {"early": metrics(first, count1), "later": metrics(second, count2)},
        "overlap": overlap(first, second),
        "gates": {
            "confirmatory_credit": False,
            "independent_timestamp_verified": False,
            "release_cutoff_verified": False,
            "independent_blinded_team": False,
            "independent_families_verified": False,
            "primary_power_at_least_90_percent_verified": False,
            "independent_weeks_minimum_30": False,
            "note": ("Local request only; outcome exposure, shared stations, unknown release times and unverified design prevent credit."),
        },
    }
    output.mkdir(parents=True, exist_ok=False)
    manifest = output / "commitment.json"
    manifest.write_bytes(canonical(report))
    subprocess.run(
        ["openssl", "ts", "-query", "-sha256", "-digest", sha(manifest), "-cert", "-out", str(output / "request.tsq")], check=True
    )
    print(
        json.dumps(
            {
                "commitment_sha256": sha(manifest),
                "pilots": report["pilots"],
                "overlap": report["overlap"],
                "payloads": payloads,
                "gates": report["gates"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))
