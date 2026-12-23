"""Pool pinned, outcome-blind Source 412 pilot forecasts and certify bounds."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .falsify_feasibility import certificate, contrast
from .falsify_proof import checked
from .sigma_blind import canonical, make_forecasts

HEADER = re.compile(rb"(IS[A-Z]{2}[0-9]{2}) ([A-Z0-9]{4}) [0-9]{6}(?: [A-Z]{3})?\r\r\n")


def check_inventory(raw: Path, manifest: dict[str, Any]) -> None:
    if hashlib.sha256((raw / "index.csv").read_bytes()).hexdigest() != manifest["index_sha256"]:
        raise ValueError("capture index digest mismatch")
    payloads = manifest["payloads"]
    names = {p["file"] for p in payloads}
    files = list(raw.glob("*.bin"))
    if (
        not names
        or len(names) != len(payloads)
        or len({p["sha512"] for p in payloads}) != len(payloads)
        or {p.name for p in files} != names
        or any(p.is_symlink() or not p.is_file() for p in files)
    ):
        raise ValueError("raw payload inventory mismatch")


def load(folder: Path, pin: str, raw: Path) -> Any:
    m = checked(folder / "commitment.json", pin)
    if m["format"] != "source412-input-commitment-v1":
        raise ValueError("commitment format")
    f = checked(folder / "forecast.json", m["forecast_sha256"])
    data = (folder / "decoded.jsonl").read_bytes()
    if (
        hashlib.sha256(data).hexdigest() != m["ordered_sha256"]
        or f["source_sha256"] != m["ordered_sha256"]
        or f["format"] != "source412-joint-pilot-v1"
    ):
        raise ValueError("forecast source binding")
    check_inventory(raw, m)
    protocol = Path(__file__).resolve().parents[2] / "docs/research/source412/validation-gates.md"
    if hashlib.sha256(protocol.read_bytes()).hexdigest() != m["protocol_sha256"]:
        raise ValueError("validation protocol changed")
    for name in (
        "trace_compare.py",
        "sigma_blind.py",
        "falsify_joint.py",
        "boundary_order.py",
        "trace_wis.py",
        "falsify_prospective.py",
        "sigma_prospective.py",
        "boundary_fetch.py",
    ):
        if hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() != m["code_sha256"][name]:
            raise ValueError("forecast dependency changed: " + name)
    envelopes = [json.loads(line) for line in data.splitlines()]
    if [(e["file"], e["sha512"]) for e in envelopes] != [(p["file"], p["sha512"]) for p in m["payloads"]]:
        raise ValueError("payload inventory")
    singles = {
        (r["stamp"], r["sid"])
        for e in envelopes
        for frame in e["frames"]
        if frame.get("status") == "decoded" and frame.get("n") == 1
        for r in frame["rows"]
    }
    replay, _ = make_forecasts(data)
    for r in replay:
        if (r["stamp"], r["sid"]) in singles:
            r["singleton_overlap"] = True
    if replay != f["rows"]:
        raise ValueError("forecast replay mismatch")
    families = defaultdict(set)
    for e in envelopes:
        name = e["file"]
        if Path(name).name != name or not name.endswith(".bin"):
            raise ValueError("unsafe payload name")
        blob = (raw / name).read_bytes()
        if hashlib.sha512(blob).hexdigest() != e["sha512"]:
            raise ValueError("payload digest mismatch")
        match = HEADER.match(blob)
        if not match:
            raise ValueError("invalid bulletin header")
        family = tuple(s.decode("ascii") for s in match.groups())
        if list(family) not in m["verified_header_families"]:
            raise ValueError("header outside commitment")
        try:
            rows, _ = make_forecasts(canonical(e))
        except ValueError as exc:
            if str(exc) != "no eligible predictions":
                raise
            continue
        for row in rows:
            families[(row["stamp"], row["sid"])].add(family)
    return f["rows"], singles, families, m


def run(captures: list[tuple[str, str, str]], output: Path) -> None:
    slots: dict[tuple[str, int, str], dict[str, Any]] = {}
    singles, families = set(), defaultdict(set)
    duplicates, conflicts = 0, set()
    inventory = []
    seen = set()
    for folder, pin, raw in captures:
        if pin in seen:
            raise ValueError("duplicate commitment")
        seen.add(pin)
        rows, single, family, manifest = load(Path(folder), pin, Path(raw))
        singles.update(single)
        for key, values in family.items():
            families[key].update(values)
        local = set()
        for row in rows:
            key = row["stamp"], row["sid"], row["variable"]
            if key in local:
                raise ValueError("duplicate slot within capture")
            local.add(key)
            if key in slots:
                duplicates += 1
                if slots[key]["variants"] != row["variants"]:
                    conflicts.add(key[:2])
                    # Force abstention even if an overlapping set has a unique union.
                continue
            slots[key] = dict(row)
        inventory.append(
            dict(folder=folder, pin=pin, raw=raw, rows=len(rows), verified_header_families=len(manifest["verified_header_families"]))
        )
    for key, row in slots.items():
        if key[:2] in singles:
            row["singleton_overlap"] = True
        if key[:2] in conflicts:
            row["variants"] = []
    counts, vectors = contrast(slots.values())
    eligible = {(r["stamp"], r["sid"]) for r in vectors}
    if any(key not in families for key in eligible):
        raise ValueError("missing eligible family provenance")
    eligible_families = set().union(*(families[k] for k in eligible)) if eligible else set()
    by_family = {}
    for family in sorted(eligible_families):
        subset = [r for r in vectors if family in families[(r["stamp"], r["sid"])]]
        by_family[" ".join(family)] = dict(
            station_minutes=len(subset),
            named_disagreements=sum(r["values"][0] != r["values"][1] for r in subset),
            donor_disagreements=sum(r["values"][0] != r["values"][2] for r in subset),
        )
    output.mkdir(parents=True, exist_ok=False)
    proof = output / "Pooled.lean"
    certificate(vectors, counts, proof)
    report = dict(
        format="source412-pooled-pilot-v1",
        captures=inventory,
        slots=len(slots),
        duplicate_slots=duplicates,
        cross_capture_conflict_station_minutes=len(conflicts),
        counts=counts,
        eligible_stations=len({r["sid"] for r in vectors}),
        eligible_weeks=sorted({datetime.strptime(r["stamp"], "%Y%m%d%H%M").isocalendar()[:2] for r in vectors}),
        eligible_header_families=by_family,
        paired=vectors,
        proof_sha256=hashlib.sha256(proof.read_bytes()).hexdigest(),
        confirmatory_credit=False,
    )
    (output / "report.json").write_bytes(canonical(report))
    print(json.dumps({k: v for k, v in report.items() if k not in ("paired", "captures")}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", nargs=3, action="append", metavar=("SEALED", "PIN", "RAW"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.capture, args.output)


if __name__ == "__main__":
    main()
