"""Independent analysis, versioned evidence and blinded follow-up selection."""

import json
import math
from collections import defaultdict
from datetime import datetime
from importlib import import_module
from pathlib import Path
from typing import Any

from research.protocol import ROOT, digest, sha, timestamp

from .sampling import GOES, TARGETS, rank
from .transfer import source_path


def policy() -> str:
    files = [Path(__file__), ROOT / "uv.lock", *(ROOT / "research" / f for f in ("independent.py", "fire.py", "fire_rules.py"))]
    files.extend(Path(__file__).with_name(p + ".py") for p in (*TARGETS, "overlap", "scalars"))
    return digest([sha(p) for p in files])


def validate(path: Path, asset: dict) -> dict:
    import netCDF4

    with netCDF4.Dataset(path) as ds:
        if ds.dataset_name != path.name or ds.platform_ID != asset["sat"]:
            raise ValueError("GOES filename or platform mismatch")
        for field, key in [("time_coverage_start", "start"), ("time_coverage_end", "end")]:
            if datetime.fromisoformat(getattr(ds, field)) != timestamp(asset[key]):
                raise ValueError("GOES coverage mismatch")
        if asset["band"] and "band_id" in ds.variables and int(ds["band_id"][...].item()) != int(asset["band"]):
            raise ValueError("GOES channel mismatch")
        versions = {}
        for name in ("algorithm_product_version_container", "processing_parm_version_container"):
            if name in ds.variables:
                data = ds[name]
                versions[name] = {k: str(data.getncattr(k)) for k in data.ncattrs() if "version" in k}
        return {"site": getattr(ds, "production_site", None), "versions": versions}


def agree(left: dict, right: dict | None) -> bool:
    if not right or left["status"] != right["status"] or left.get("units") != right.get("units"):
        return False
    if left["status"] == "candidate":
        return all(left.get(k) == right.get(k) for k in ("reported", "calculated", "details"))
    if left.get("reported") != right.get("reported"):
        return False
    return equivalent(left.get("calculated"), right.get("calculated")) and equivalent(left.get("details", {}), right.get("details", {}))


def equivalent(a: Any, b: Any) -> bool:
    """Compare every numeric diagnostic, reserving exact equality for proof claims."""
    if isinstance(a, dict) and isinstance(b, dict):
        keys = a.keys() - {"reader"}
        return keys == b.keys() - {"reader"} and all(equivalent(a[k], b[k]) for k in keys)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equivalent(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=2**-20)
    return bool(a == b)


def combine(first: list[dict], second: list[dict]) -> list[dict]:
    rows = {x["rule"]: x for x in second}
    if len(rows) != len(second) or len(set(x["rule"] for x in first)) != len(first):
        raise ValueError("Ambiguous rule")
    checks = []
    for item in first:
        row = dict(item)
        other = rows.pop(row["rule"], None)
        row["agreement"] = agree(row, other)
        if row["status"] == "candidate":
            if row["agreement"] and row["rule"] in {
                "fire_power_zero_minimum",
                "landsat.clear_bit",
                "landsat.pixel.preserved",
                "landsat.radsat.preserved",
            }:
                row["status"] = "contradiction"
            else:
                row["status"] = "inconclusive"
        if not row["agreement"] and row["status"] == "consistent":
            row["status"] = "inconclusive"
        if not row["agreement"]:
            row["reason"] = "Reader disagreement. " + row["reason"]
        checks.append(row)
    for item in rows.values():
        checks.append(dict(item, agreement=False, status="inconclusive", reason="Independent-only result"))
    if not checks:
        raise ValueError("No checks")
    return checks


def base(u: dict, state: str = "pending", error: str = "") -> dict:
    return {
        **{k: u[k] for k in ("id", "product", "phase", "stratum")},
        "names": [x["name"] for x in u["assets"]],
        "state": state,
        "error": error,
        "checks": [],
        "hashes": [],
    }


def analyze(folder: Path, u: dict, hashes: list[str]) -> dict:
    record = base(u, "done")
    paths = [source_path(folder, n) for n in record["names"]]
    if [sha(p) for p in paths] != hashes:
        raise ValueError("Source digest mismatch")
    record["hashes"] = hashes
    if u["product"] in GOES:
        record["metadata"] = [validate(p, a) for p, a in zip(paths, u["assets"], strict=True)]
    fn = import_module("research.pilot." + u["product"]).analyze
    first = fn(paths)
    second = fn(paths, independent=True)
    record["checks"] = combine(first, second)
    if u["product"] == "landsat" and not all(a.get("provider_sha256") == h for a, h in zip(u["assets"], hashes, strict=True)):
        for check in record["checks"]:
            if check["status"] == "contradiction":
                check.update(status="exploratory", reason="Source identity lacks independent provider checksum confirmation.")
    record["independent"] = second
    json.dumps(record, allow_nan=False)
    return record


def signal(c: dict) -> bool:
    if not c["agreement"]:
        return False
    if c["status"] == "contradiction":
        return True
    if c["status"] != "exploratory":
        return False
    rule = c["rule"]
    if rule == "imagery.transform":
        return c["details"].get("outside_empirical_interval", 0) > 0
    if rule.endswith("_energy_sum"):
        return c["details"].get("quantization_nonoverlap", 0) > 0
    if rule in ("winds.vector_count", "cloud.binary", "cloud.total") or rule.startswith("cloud.count.") or rule.endswith("_count"):
        return c.get("reported") != c.get("calculated")
    if rule == "viirs.duplicate_records":
        return bool(c["details"]["duplicates"])
    if rule == "viirs.power":
        return bool(c["details"]["negative_values"])
    if rule.startswith("landsat."):
        return bool(c.get("reported"))
    return rule.endswith(("_parent_link", "_id_unique")) or rule in ("flash_time_order", "flash_event_time_bounds")


def expand(plan: dict, records: list[dict]) -> list[dict]:
    hits: dict[tuple[str, str], set[str]] = defaultdict(set)
    proven = set()
    affected: dict[tuple[str, str], list[str]] = defaultdict(list)
    for r in records:
        if r["phase"] != "screen" or "historical" in r["stratum"]:
            continue
        for c in r["checks"]:
            if signal(c):
                key = r["product"], c["rule"]
                hits[key].add(r["id"])
                affected[key].append(r["stratum"])
                if c["status"] == "contradiction":
                    proven.add(key)
    selected: list[dict] = []
    for product, target in TARGETS.items():
        tags = {t for k, ids in hits.items() if k[0] == product and (len(ids) >= 3 or k in proven) for t in affected[k]}
        if not tags:
            continue
        rows = sorted((u for u in plan["extras"] if u["product"] == product), key=lambda u: rank(u["id"]))
        matched = [u for u in rows if u["stratum"] in tags]
        controls = [u for u in rows if u["stratum"] not in tags]
        n = target // 4
        keep = controls[: n // 4]
        selected += matched[: n - len(keep)] + keep
    return selected
