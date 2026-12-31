"""Conditional Bettong arithmetic over the published derived Source 412 evidence.

This does not authenticate inputs, reproduce source selection, or establish independent
acquisition. The caller must authenticate the archive and run the independent checks.
"""

import csv
import gzip
from collections import Counter
from decimal import Decimal
from pathlib import Path

from bettong.correspondence import compare
from bettong.exact import format_rational, parse_rational
from bettong.sensitivity import substitution


def require(condition, label):
    if not condition:
        raise ValueError(label)


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


EXAMPLE_FIELDS = ("temperature", "wind_speed", "station_level_pressure", "sea_level_pressure")
EXAMPLE_COLUMNS = ("field", "ghcnh_26544_tenths", "gdas_26544_tenths", "gdas_26346_tenths")
EXAMPLE_FRAME = ("published", "named", "alternative")


def example_comparison(primary_path, secondary_path):
    """Two parsers of the same retained projection; not independent acquisition."""
    with primary_path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == list(EXAMPLE_COLUMNS), "example header")
        primary_fields = list(reader)
    require(tuple(row["field"] for row in primary_fields) == EXAMPLE_FIELDS, "example fields")
    primary = []
    for name, column in zip(EXAMPLE_FRAME, EXAMPLE_COLUMNS[1:], strict=True):
        raw = tuple(row[column] for row in primary_fields)
        primary.append((name, raw, tuple(int(token) for token in raw)))

    with secondary_path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        require(next(reader, None) == list(EXAMPLE_COLUMNS), "secondary example header")
        secondary_fields = list(reader)
    require(
        len(secondary_fields) == 4 and all(len(row) == 4 for row in secondary_fields),
        "secondary example shape",
    )
    require(tuple(row[0] for row in secondary_fields) == EXAMPLE_FIELDS, "secondary example fields")
    secondary = []
    for index, name in enumerate(EXAMPLE_FRAME, 1):
        raw = tuple(row[index] for row in secondary_fields)
        secondary.append((name, raw, tuple(int(token) for token in raw)))
    result = compare(EXAMPLE_FRAME, primary, secondary, fields=3)
    require(result.matches == ("alternative",), "example matching report")
    require(result.differences == ((26, 15, -121, 0), (0, 0, 0, 3)), "example differences")
    return result


def attribution(root):
    base = root / "attribution"
    table = base / "tables"
    areas, hits, shifts = Counter(), Counter(), [Counter(), Counter(), Counter()]
    with gzip.open(base / "decisions.csv.gz", "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            slot, size = int(row["slot"]), int(row["size_n"])
            require(1 <= slot <= size, "invalid slot")
            require(
                all(
                    row[k] in ("0", "1") for k in ("other_id", "eq_t", "eq_w", "eq_p", "predicted")
                ),
                "invalid decision flag",
            )
            selected = (
                slot > 1
                and slot % 2 == 1
                and all(row[k] == "1" for k in ("other_id", "eq_t", "eq_w", "eq_p"))
            )
            require(selected == (row["predicted"] == "1"), "decision disagreement")
            areas[row["area"]] += 1
            hits[row["area"]] += selected
            for count, key in zip(shifts, ("prev", "now_n", "following"), strict=True):
                value = int(row[key])
                require(value >= 0, "negative match count")
                count[min(value, 2)] += 1
    require(sum(areas.values()) == 708786, "selected denominator")
    require(
        [(x[1], x[2]) for x in shifts] == [(286, 0), (684069, 214), (234, 1)], "shifted comparisons"
    )
    countries = rows(table / "country-results.csv")
    require(len(countries) == 57 and len({r["country"] for r in countries}) == 57, "country frame")
    require(set(areas) == {r["country"] for r in countries}, "country coverage")
    for r in countries:
        require(
            (areas[r["country"]], hits[r["country"]]) == (int(r["n"]), int(r["hits"])),
            "country counts",
        )
    require(
        (areas["LG"], hits["LG"], sum(hits.values()) - hits["LG"]) == (54690, 54690, 276717),
        "geographical totals",
    )
    require(sum(v > 0 for v in hits.values()) == 14, "geographical coverage")
    published_areas = (
        ("LG", 54690, 54690),
        ("BR", 400518, 68794),
        ("MX", 92453, 92436),
        ("EN", 37670, 37666),
        ("CI", 36239, 21734),
        ("BE", 24624, 22588),
    )
    require(
        all((areas[a], hits[a]) == (n, h) for a, n, h in published_areas),
        "published geographical rows",
    )
    example = table / "example-fields.csv"
    result = example_comparison(example, example)
    expected_names = EXAMPLE_FIELDS
    differences = result.differences
    displayed = rows(table / "daugavpils.csv")
    require(len(displayed) == 4, "example display")
    for i, row in enumerate(displayed):
        require(
            row["field"] == expected_names[i]
            and tuple(
                Decimal(row[k]) * 10 for k in ("ghcnh_minus_gdas_26544", "ghcnh_minus_gdas_26346")
            )
            == (differences[0][i], differences[1][i]),
            "displayed difference",
        )
    return (
        {
            "denominator": 708786,
            "shifts_unique_and_multiple": [[x[1], x[2]] for x in shifts],
            "same_minute_any": shifts[1][1] + shifts[1][2],
        },
        {
            "fields": list(expected_names),
            "matches": list(result.matches),
            "differences_tenths": [list(x) for x in differences],
        },
        {
            "published_rows": [list(x) for x in published_areas],
            "area_count": len(areas),
            "areas_with_hits": 14,
            "latvia": {"selected": areas["LG"], "hits": hits["LG"]},
            "outside_latvia": {
                "selected": 708786 - areas["LG"],
                "hits": sum(hits.values()) - hits["LG"],
            },
        },
    )


def temperature(root):
    table = root / "attribution" / "tables"
    totals = Counter()
    stations = set()
    previous = None
    frame = tuple(f"{h:02d}:00" for h in range(24))
    with (
        (table / "daily.csv").open(encoding="utf-8", newline="") as f,
        gzip.open(table / "hourly-changes.csv.gz", "rt", encoding="utf-8", newline="") as h,
        gzip.open(table / "hourly-changes.csv.gz", "rt", encoding="utf-8", newline="") as second,
    ):
        details = iter(csv.DictReader(h))
        independent_parser = csv.reader(second)
        require(
            next(independent_parser, None) == ["station", "date", "time", "hit", "dt", "dw", "dp"],
            "hourly header",
        )
        for day in csv.DictReader(f):
            key = (day["station"], day["dt"])
            require(previous is None or previous < key, "daily key order")
            previous = key
            pairs, second_pairs = [], []
            for hour in frame:
                r = next(details)
                require((r["station"], r["date"], r["time"]) == (*key, hour), "hour alignment")
                require(r["hit"] in ("true", "false"), "hour selection")
                delta = tuple(int(r[k]) for k in ("dt", "dw", "dp"))
                selected = r["hit"] == "true"
                require(selected or delta == (0, 0, 0), "unselected change")
                pairs.append((hour, (0, 0, 0), delta, selected))
                other = next(independent_parser)
                require(
                    len(other) == 7 and tuple(other[:3]) == (*key, hour), "secondary hour alignment"
                )
                require(other[3] in ("true", "false"), "secondary hour selection")
                other_delta = tuple(map(int, other[4:]))
                other_selected = other[3] == "true"
                require(other_selected or other_delta == (0, 0, 0), "secondary unselected change")
                second_pairs.append((other[2], (0, 0, 0), other_delta, other_selected))
            # Zero origins express retained changes; neither parser reconstructs raw observations.
            result = substitution(frame, pairs, second_pairs, published=(0, 0, 0), tolerance=1)
            require(
                result.selected == int(day["hits"]) and 1 <= result.selected <= 24,
                "daily selection",
            )
            require(int(day["hours"]) == int(day["distinct_hours"]) == 24, "daily denominator")
            require(
                result.shift == tuple(int(day[k]) for k in ("dt_sum", "dw_sum", "dp_sum")),
                "daily shift",
            )
            require(
                result.lower == tuple(int(day[k]) for k in ("lo_t", "lo_w", "lo_p"))
                and result.upper == tuple(int(day[k]) for k in ("hi_t", "hi_w", "hi_p")),
                "daily bounds",
            )
            agreement = all(day[k] == "24" for k in ("code_t", "code_w", "code_p")) and all(
                abs(Decimal(day[s]) - 24 * Decimal(day[m])) < 1200
                for s, m in zip(("st", "sw", "sp"), ("temp", "speed", "pressure"), strict=True)
            )
            require(
                day["reproduces"] in ("true", "false")
                and agreement == (day["reproduces"] == "true"),
                "daily mean agreement",
            )
            totals.update(days=1, hits=result.selected)
            if agreement:
                stations.add(key[0])
                totals.update(
                    reproduced=1,
                    lower=int(result.shift[0] <= -24000),
                    higher=int(result.shift[0] >= 24000),
                )
        require(
            next(details, None) is None and next(independent_parser, None) is None,
            "extra hourly rows",
        )
    require(
        (
            totals["days"],
            totals["hits"],
            totals["reproduced"],
            len(stations),
            totals["lower"],
            totals["higher"],
        )
        == (4204, 59116, 3723, 248, 840, 493),
        "daily totals",
    )
    return {
        "days": 4204,
        "reproduced_denominator": 3723,
        "at_least_one_degree": 1333,
        "lower": 840,
        "higher": 493,
        "stations": 248,
    }


def osaka(root):
    base = root / "osaka"
    daily, terms, positions = (
        rows(base / name) for name in ("daily.csv", "contributions.csv", "positions.csv")
    )
    require(
        [r["day"] for r in daily] == [f"2026-09-{i:02}" for i in range(1, 31)], "forecast frame"
    )
    require(
        len(terms) == len(positions) == 560 and len({r["time"] for r in terms}) == 560, "term frame"
    )
    original, changed = [0] * 30, [0] * 30
    counts = Counter()
    four = []
    for t, p in zip(terms, positions, strict=True):
        day = int(t["day"])
        require(
            1 <= day <= 30
            and t["time"] == p["time"]
            and t["time"].startswith(f"2026-09-{day:02}T"),
            "term alignment",
        )
        require(
            t["position"] in ("True", "False")
            and t["strict"] in ("True", "False")
            and p["named_reports"] in ("0", "1")
            and p["blank_codes"] in ("0", "1"),
            "term flags",
        )
        position = False
        if p["named_reports"] == "1":
            index = int(p["receiver_index"])
            require(
                index >= 0 and (int(p["test_index"]), int(p["test_slot"])) == divmod(index, 2),
                "position index",
            )
            require(
                all(p[k] in ("0", "1") for k in ("is_kagoshima", "same_time", "amount_matches")),
                "position flags",
            )
            position = (
                p["is_kagoshima"] == p["same_time"] == p["amount_matches"] == "1"
                and p["period_hours"] == "6"
            )
        pub = int(t["pub"])
        own = int(t["own"]) if t["own"] not in ("", "None") else None
        kag = int(t["kag"]) if t["kag"] not in ("", "None") else None
        named = int(t["named10"]) if t["named10"] not in ("", "None") else None
        strict = (
            position
            and kag == pub
            and own is not None
            and named is not None
            and named >= 0
            and named * 100 == own
            and p["blank_codes"] == "1"
        )
        require(
            position == (t["position"] == "True") and strict == (t["strict"] == "True"),
            "term predicates",
        )
        original[day - 1] += pub
        changed[day - 1] += own if strict else pub
        counts.update(
            position=int(position),
            strict=int(strict),
            different=int(strict and pub != own),
            zero=int(strict and pub == 0 and pub != own),
        )
        if day == 6 and strict:
            counts.update(six=1, six_original=pub, six_replacement=own)
        if day == 27 and strict and pub > 0:
            four.append((t["time"], pub, own))
    require(
        (
            counts["position"],
            counts["strict"],
            counts["different"],
            counts["zero"],
            counts["six"],
            counts["six_original"],
            counts["six_replacement"],
        )
        == (371, 367, 167, 81, 12, 75500, 0),
        "term totals",
    )
    require(
        [x[0][11:13] for x in four] == ["16", "17", "19", "20"]
        and sum(x[1] for x in four) == 329000
        and sum(x[2] for x in four) == 8500,
        "four event terms",
    )
    require(
        original == [int(r["ssod"]) for r in daily]
        and changed == [int(r["matched6h"]) for r in daily],
        "daily totals",
    )
    require(
        (original[5], changed[5], original[27], changed[27]) == (115000, 39500, 2000, 61500),
        "figure events",
    )
    adjusted = original.copy()
    adjusted[26] += sum(own - pub for _, pub, own in four)
    scenarios = {
        "ssod": original,
        "four_terms": adjusted,
        "all_qualifying": changed,
        "jma_01_24": [int(r["ref"]) for r in daily],
        "jma_00_23": [int(r["alt"]) for r in daily],
    }
    expected = {
        "ssod": ("1328", "627781/15000", "21523/500", "-17909/15000"),
        "four_terms": ("2015/2", "246203/7500", "504787/15000", "-4127/5000"),
        "all_qualifying": ("2241/2", "427469/15000", "223267/7500", "-1271/1000"),
        "jma_01_24": ("244", "49927/5000", "27419/3000", "6343/7500"),
        "jma_00_23": ("244", "150281/15000", "28019/3000", "5093/7500"),
    }
    scores = {}
    for name, values in scenarios.items():
        errors = [
            sum(abs(int(row[m]) - value) for row, value in zip(daily, values, strict=True))
            for m in ("gfs", "ifs")
        ]
        scores[name] = [
            format_rational(parse_rational(n) / d)
            for n, d in (
                (sum(values), 1000),
                (errors[0], 30000),
                (errors[1], 30000),
                (errors[0] - errors[1], 30000),
            )
        ]
        require(tuple(scores[name]) == expected[name], "forecast scores")
    switches = {}
    for name in ("ssod", "all_qualifying", "jma_01_24", "jma_00_23"):
        gaps = [
            abs(int(row["gfs"]) - value) - abs(int(row["ifs"]) - value)
            for row, value in zip(daily, scenarios[name], strict=True)
        ]
        total = sum(gaps)
        require(total != 0 and all(total - gap != 0 for gap in gaps), "tied forecast rank")
        switches[name] = [
            row["day"] for row, gap in zip(daily, gaps, strict=True) if total * (total - gap) < 0
        ]
        require(
            switches[name] == (["2026-09-07"] if name in ("all_qualifying", "jma_00_23") else []),
            "leave-one-day rankings",
        )
    events = {
        daily[i]["day"]: {
            k: int(daily[i][k]) for k in ("ssod", "matched6h", "ref", "alt", "gfs", "ifs")
        }
        for i in (5, 27)
    }
    require(
        events
        == {
            "2026-09-06": {
                "ssod": 115000,
                "matched6h": 39500,
                "ref": 0,
                "alt": 0,
                "gfs": 66250,
                "ifs": 76653,
            },
            "2026-09-28": {
                "ssod": 2000,
                "matched6h": 61500,
                "ref": 21000,
                "alt": 18000,
                "gfs": 29188,
                "ifs": 58098,
            },
        },
        "figure event values",
    )
    require(
        [r["day"] for r in daily if max(int(r["gfs"]), int(r["ifs"])) >= 50000]
        == ["2026-09-06", "2026-09-28"],
        "forecast event dates",
    )
    return {
        "leave_one_day_rank_reversals": switches,
        "figure_values_thousandths_mm": events,
        "score_columns": ["total_mm", "gfs_mae_mm", "ifs_mae_mm", "gap_mm"],
        "scores_exact": scores,
        "selection": dict(counts),
        "four_terms": [list(x) for x in four],
        "event_values_thousandths_mm": {
            "2026-09-06": [original[5], changed[5]],
            "2026-09-28": [original[27], changed[27]],
        },
        "uncertainty": "requires separate archived resample.py verification",
    }


def audit(root: Path) -> dict:
    table1, table2, table3 = attribution(root)
    return {
        "table1": table1,
        "table2": table2,
        "table3": table3,
        "temperature": temperature(root),
        "osaka": osaka(root),
    }
