"""Check headline evidence conditional on archived, preprocessed CSV inputs.

Trusted: decoding, spatial matching, prior-cap flags, site labels, routing and
CSV serialization. These checks do not establish physical attribution,
independent observations, operational replay, or forecast/warning impacts.
"""

import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import z3

from .water_proof import check_lean


def _rows(path):
    with path.open(newline="") as handle:
        yield from csv.DictReader(handle)


def _bool(value):
    if value not in ("True", "False"):
        raise ValueError(f"Invalid boolean: {value!r}")
    return value == "True"


def _prove(name, claim):
    solver = z3.Solver()
    solver.add(z3.Not(claim))
    result = solver.check()
    if result != z3.unsat:
        raise ValueError(f"Unproved {name}: {result}")


def _real(value):
    return z3.RealVal(str(value))


@lru_cache(maxsize=65536)
def _radar_hit(peak, ring):
    if min(peak, ring) < 0:
        raise ValueError("Negative radar precipitation")
    claim = z3.And(_real(peak) >= 5, _real(ring) < 1)
    result = z3.simplify(claim)
    if not (z3.is_true(result) or z3.is_false(result)):
        raise ValueError("Unresolved radar threshold")
    return z3.is_true(result)


def _valid_gap(time, error):
    return time == "2024111520" and error == (
        "{'pass1': '404 Client Error: Not Found for url: https://noaa-mrms-pds.s3.amazonaws.com/CONUS/"
        "MultiSensor_QPE_01H_Pass1_00.00/20241115/MRMS_MultiSensor_QPE_01H_Pass1_00.00_20241115-200000.grib2.gz'}"
    )


def verify_evidence(root: Path) -> None:
    """Verify archived headline claims; raise ValueError when any check fails."""
    base = Path(root) / "baker-full"
    coverage = {}
    start = datetime(2024, 1, 1)
    for i, row in enumerate(_rows(base / "national/coverage.csv")):
        time = row["utc"]
        if time != (start + timedelta(hours=i)).strftime("%Y%m%d%H") or not _bool(row["paired"]):
            raise ValueError("Invalid coverage sequence or missing pair")
        if int(row["wet"]) != int(row["checked"]) or (row["error"] and not _valid_gap(time, row["error"])):
            raise ValueError("Incomplete coverage")
        coverage[time] = row
    if len(coverage) != 17544:
        raise ValueError("Incomplete coverage hours")
    keys, eligible, hits = set(), set(), set()
    per_hour = Counter()
    hit_count = Counter()
    baker_cells = Counter()
    eligible_sites = Counter()
    isolated = Counter()
    capped = Counter()
    for row in _rows(base / "national/cells.csv"):
        time = row["time"]
        key = (time, int(row["y"]), int(row["x"]))
        if key in keys or time not in coverage:
            raise ValueError("Duplicate cell or unknown hour")
        keys.add(key)
        capped[time] += 1
        snow = Fraction(row["snow"])
        if not 0 <= snow <= 200:
            raise ValueError("Invalid snow")
        if snow < 1:
            continue
        per_hour[time] += 1
        if not _bool(row["complete"]):
            raise ValueError("Incomplete radar neighborhood")
        peak, ring = Fraction(row["peak"]), Fraction(row["ring"])
        hit = _radar_hit(peak, ring)
        if _bool(row["hit"]) != hit:
            raise ValueError("Radar threshold mismatch")
        isolated[time] += int(hit)
        if not _bool(row["prior"]):
            continue
        eligible_sites[row["site"]] += 1
        if row["site"] == "Baker":
            eligible.add(time)
            baker_cells[time] += int(hit)
        if hit:
            hit_count[row["site"]] += 1
            if row["site"] == "Baker":
                hits.add(time)
    if eligible_sites != {"Baker": 42695, "Adams": 1177, "Hood": 283, "Olympus": 2411, "Rainier": 18644, "StHelens": 574}:
        raise ValueError("Unexpected eligible cell population")
    if any((per_hour[t], isolated[t], capped[t]) != (int(r["wet"]), int(r["isolated"]), int(r["capped"])) for t, r in coverage.items()):
        raise ValueError("Cell coverage mismatch")
    longest = run = 0
    for time in coverage:
        run = run + 1 if time in hits else 0
        longest = max(longest, run)
    if (len(eligible), len(hits), hit_count, longest) != (10474, 7261, {"Baker": 19666}, 253):
        raise ValueError("National screen results changed")
    check_lean(["S " + " ".join(str(int(t in eligible) + baker_cells[t]) for t in coverage)])
    share = 100 * _real(len(hits)) / len(eligible)
    _prove("share rounded to 69.3%", z3.And(share > _real("69.25"), share < _real("69.35")))

    _verify_routing(base)
    print("Verified 7261 of 10474 Baker hours, 253 consecutive, zero hits elsewhere; two headwaters passed, neither gauge resolved")


def _verify_routing(base):
    archives, controls = {}, {}
    groups = defaultdict(list)
    seen = set()
    for row in _rows(base / "forecast/event2024/routed.csv"):
        width, scale = Fraction(row["width"]), Fraction(row["scale"])
        reach, step = int(row["reach"]), int(row["step"])
        key = (reach, step, width, scale)
        if (
            row["date"] != "20240101"
            or key in seen
            or width not in (Fraction(1, 10), Fraction(1, 2), 1)
            or scale not in (0, Fraction(1, 2), 1)
            or step not in range(1, 38)
        ):
            raise ValueError("Invalid routing key")
        seen.add(key)
        archive, control, paired, delta = (Fraction(row[k]) for k in ("archive", "control", "paired", "delta"))
        if archives.setdefault((reach, step), archive) != archive or controls.setdefault((reach, step, width), control) != control:
            raise ValueError("Inconsistent routing baseline")
        if abs((control - paired) - delta) > Fraction(1, 10**12):
            raise ValueError("Routing delta mismatch")
        if scale == 0 and (delta != 0 or control != paired):
            raise ValueError("Nonzero sham")
        groups[(reach, width, scale)].append((step, abs(control - archive), abs(delta)))
    reaches = {key[0] for key in groups}
    if len(reaches) != 226 or any(
        len(groups[(r, w, s)]) != 37 for r in reaches for w in (Fraction(1, 10), Fraction(1, 2), 1) for s in (0, Fraction(1, 2), 1)
    ):
        raise ValueError("Incomplete routing grid")
    for reach, expected in ((23956206, True), (23956410, True), (24256025, False), (24256031, False), (23956170, False), (23955772, False)):
        for width in (Fraction(1, 10), Fraction(1, 2), 1):
            for scale in (Fraction(1, 2), 1):
                forecast = [v for v in groups[(reach, width, scale)] if v[0] > 19]
                error = _real(max(v[1] for v in forecast))
                change = _real(max(v[2] for v in forecast))
                claim = z3.And(error < _real(Fraction(1, 100)), change > error)
                _prove(f"routing {reach} {width} {scale}", claim if expected else z3.Not(claim))
                if reach in (23956170, 23955772):
                    _prove(f"gauge {reach}", error > change)
