"""Input-driven rainfall calculations; these do not authenticate sources or review.

Amounts in observation and score functions are integer thousandths of a mm.
Callers must independently establish provenance, decoding and population coverage.
"""

import hashlib
import re
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from fractions import Fraction


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def amount(value):
    require(type(value) is int and value >= 0, "invalid amount")
    return value


def hourly_windows(hours, start, days, offset=0):
    """Sum consecutive hour-ending observations; start is an aware UTC datetime.

    hours maps UTC hour-ending datetimes to integer amounts. The first included
    label is start + offset + 1 hour. Every required label must be present.
    """
    require(
        isinstance(start, datetime) and start.utcoffset() == timedelta(0) and start.minute == start.second == start.microsecond == 0,
        "UTC start",
    )
    require(type(days) is int and days > 0 and type(offset) is int and 0 <= offset <= 24, "window")
    out = []
    for day in range(days):
        labels = [start + timedelta(hours=offset + day * 24 + h) for h in range(1, 25)]
        require(all(label in hours for label in labels), "missing hourly observation")
        out.append(sum(amount(hours[label]) for label in labels))
    return out


def contribution_days(rows):
    """Check position/strict predicates and sum on printed dates.

    Each input supplies day, published, own, kagoshima, named_tenths,
    named_reports, receiver_index, test_index, test_slot, donor_station, donor_amount,
    same_time, period_hours, blank_codes. Missing amounts are None. Index and
    group uniqueness are supplied by the caller's independently checked join.
    """
    days = {}
    counts = Counter()
    seen = set()
    for row in rows:
        day, stamp = row["day"], row["time"]
        require(type(day) is str and date.fromisoformat(day).isoformat() == day, "day")
        require(type(stamp) is str and stamp.startswith(day + "T") and stamp not in seen, "contribution time")
        seen.add(stamp)
        if stamp.endswith("T24:00:00"):
            datetime.fromisoformat(day)
        else:
            datetime.fromisoformat(stamp)
        pub = amount(row["published"])
        own, kag, named = (row[k] for k in ("own", "kagoshima", "named_tenths"))
        for v in (own, kag, named):
            if v is not None:
                amount(v)
        n = row["named_reports"]
        require(type(n) is int and n >= 0, "named reports")
        positional = False
        if n == 1:
            i = row["receiver_index"]
            require(type(i) is int and i >= 0 and (row["test_index"], row["test_slot"]) == divmod(i, 2), "position index")
            require(type(row["same_time"]) is bool, "same time")
            positional = row["donor_station"] == "47827" and row["same_time"] and row["period_hours"] == 6 and row["donor_amount"] == pub
        require(type(row["blank_codes"]) is bool, "flags")
        strict = positional and kag == pub and own is not None and named is not None and named * 100 == own and row["blank_codes"]
        values = days.setdefault(day, [0, 0])
        values[0] += pub
        values[1] += own if strict else pub
        counts["position"] += positional
        counts["strict"] += strict
        counts["different"] += strict and pub != own
        counts["changed_published_zero"] += strict and pub == 0 and own != pub
    return {"days": {k: tuple(v) for k, v in sorted(days.items())}, "counts": dict(counts)}


def total_rank(current, earlier):
    """Competition rank using only supplied populated, nonnegative totals."""
    amount(current)
    values = [amount(v) for v in earlier]
    return 1 + sum(v > current for v in values)


def validate_range(status, content_range, body, start, end, total, expected_sha256):
    """Validate a complete inclusive HTTP byte-range response and its digest."""
    require(all(type(x) is int for x in (start, end, total)) and 0 <= start <= end < total, "range")
    require(status == 206 and content_range == f"bytes {start}-{end}/{total}", "range response")
    require(type(body) is bytes and len(body) == end - start + 1, "range length")
    require(
        type(expected_sha256) is str
        and re.fullmatch("[0-9a-f]{64}", expected_sha256) is not None
        and hashlib.sha256(body).hexdigest() == expected_sha256,
        "range digest",
    )


def forecast_endpoint(meta, value, model, init, lead):
    """Validate decoded message metadata and return cumulative mm as a Fraction.

    The caller decodes one complete GRIB message and verifies response identity.
    `modified` must be a timezone-aware UTC datetime earlier than target midnight.
    """
    require(model in ("GFS", "IFS") and type(init) is date and lead in (24, 48), "forecast key")
    target = init + timedelta(days=lead // 24)
    expected = {
        "shortName": "tp",
        "units": "kg m**-2" if model == "GFS" else "m",
        "dataDate": int(init.strftime("%Y%m%d")),
        "dataTime": 0,
        "startStep": 0,
        "endStep": lead,
        "stepType": "accum",
        "typeOfLevel": "surface",
        "gridType": "regular_ll",
        "Ni": 1440,
        "Nj": 721,
        "iDirectionIncrementInDegrees": 0.25,
        "jDirectionIncrementInDegrees": 0.25,
        "validityDate": int(target.strftime("%Y%m%d")),
        "validityTime": 0,
        "numberOfMissing": 0,
        "message_count": 1,
        "latitude": 34.75,
        "longitude": 135.5,
    }
    require(all(meta.get(k) == v for k, v in expected.items()), "message metadata")
    require(meta.get("centre") == ("kwbc" if model == "GFS" else "ecmf"), "message centre")
    modified = meta.get("modified")
    require(
        isinstance(modified, datetime)
        and modified.utcoffset() is not None
        and modified < datetime.combine(init + timedelta(days=1), time(), UTC),
        "message availability",
    )
    require(type(value) in (int, float, Fraction), "forecast value")
    try:
        exact = Fraction(value)
    except (ValueError, OverflowError, ZeroDivisionError):
        raise ValueError("forecast value") from None
    require(exact >= 0, "forecast value")
    return exact * (1000 if model == "IFS" else 1)


def forecast_day(end24, end48):
    """Return rounded integer thousandths, or None for a negative difference."""
    require(isinstance(end24, Fraction) and isinstance(end48, Fraction), "forecast endpoints")
    difference = end48 - end24
    return None if difference < 0 else round(difference * 1000)


def paired_forecasts(endpoints, target):
    """Pair the two models for a date, excluding both for either negative."""
    require(type(target) is date, "target")
    init = target - timedelta(days=1)
    values = {}
    for model in ("GFS", "IFS"):
        pair = []
        for lead in (24, 48):
            meta, value = endpoints[(model, init, lead)]
            pair.append(forecast_endpoint(meta, value, model, init, lead))
        values[model] = forecast_day(*pair)
    return None if None in values.values() else values


def scores(rows, threshold=50000):
    """Score explicit paired rows (date, reference, GFS, IFS), in thousandths."""
    require(type(threshold) is int and threshold >= 0 and bool(rows), "score frame")
    require(len({r[0] for r in rows}) == len(rows), "duplicate date")
    ordered = sorted(rows)
    require(all(type(r[0]) is date for r in ordered), "date")
    result = {}
    for model, index in (("GFS", 2), ("IFS", 3)):
        errors = [amount(r[index]) - amount(r[1]) for r in ordered]
        absolute = [abs(v) for v in errors]
        counts = Counter(
            ("hit" if r[index] >= threshold else "miss")
            if r[1] >= threshold
            else ("false_alarm" if r[index] >= threshold else "correct_negative")
            for r in ordered
        )
        hit, false, miss = (counts[k] for k in ("hit", "false_alarm", "miss"))

        def ratio(numerator, denominator):
            return Fraction(numerator, denominator) if denominator else None

        result[model] = {
            "absolute_sum": sum(absolute),
            "squared_sum": sum(v * v for v in errors),
            "events": dict(counts),
            "absolute_by_day": absolute,
            "detection": ratio(hit, hit + miss),
            "false_alarm_ratio": ratio(false, hit + false),
            "critical_success": ratio(hit, hit + false + miss),
        }
    a, b = result["GFS"]["absolute_by_day"], result["IFS"]["absolute_by_day"]
    result["gap_sum"] = sum(a) - sum(b)
    result["mae_rank"] = (sum(a) > sum(b)) - (sum(a) < sum(b))
    x, y = result["GFS"]["squared_sum"], result["IFS"]["squared_sum"]
    result["rmse_rank"] = (x > y) - (x < y)
    result["leave_one_out_gap_sums"] = [result["gap_sum"] - x + y for x, y in zip(a, b, strict=True)]
    result["dates"] = [r[0].isoformat() for r in ordered]
    return result


def _index_array(rng, length):
    """Generate one historical 10,000 by 30 circular-block index frame."""
    import numpy as np

    require(length in (3, 7), "bootstrap length")
    starts = rng.integers(0, 30, size=(10000, (30 + length - 1) // length, 1))
    return (starts + np.arange(length)).reshape(10000, -1)[:, :30] % 30


def bootstrap_scenario_indices():
    """One scenario: seed 412 once, generate length 3, then length 7."""
    import numpy as np

    rng = np.random.default_rng(412)
    return {length: _index_array(rng, length) for length in (3, 7)}


def bootstrap_paired_indices(length):
    """One paired-change row: restart seed 412 for its selected length."""
    import numpy as np

    return _index_array(np.random.default_rng(412), length)


def _validated_indices(indices, length):
    import numpy as np

    require(
        length in (3, 7) and isinstance(indices, np.ndarray) and indices.shape == (10000, 30) and indices.dtype.kind in "iu",
        "bootstrap frame",
    )
    require(bool(np.all((indices >= 0) & (indices < 30))), "bootstrap index")
    for offset in range(30):
        if offset % length:
            require(bool(np.all(indices[:, offset] == (indices[:, offset - 1] + 1) % 30)), "bootstrap block")
    return indices


def validate_scenario_indices(groups):
    """Check both required groups and their exact seeded stream separately."""
    import numpy as np

    require(type(groups) is dict and set(groups) == {3, 7}, "bootstrap groups")
    expected = bootstrap_scenario_indices()
    for length in (3, 7):
        actual = _validated_indices(groups[length], length)
        require(bool(np.array_equal(actual, expected[length])), "bootstrap stream")


def validate_paired_indices(indices, length):
    """Check the fresh seeded stream for one paired-change row."""
    import numpy as np

    actual = _validated_indices(indices, length)
    require(bool(np.array_equal(actual, bootstrap_paired_indices(length))), "bootstrap stream")


def _bootstrap_rows(rows):
    """Validate a complete ordered 30-day score frame for resampling."""
    rows = list(rows)
    require(len(rows) == 30 and all(len(r) == 4 and type(r[0]) is date for r in rows), "bootstrap dates")
    rows.sort(key=lambda r: r[0])
    require(all((b[0] - a[0]).days == 1 for a, b in zip(rows, rows[1:], strict=False)), "bootstrap dates")
    scores(rows)
    require(all(v <= 10**12 for row in rows for v in row[1:]), "bootstrap amount bound")
    return rows


def bootstrap_gaps(rows, indices, length):
    """Calculate a scenario's 10,000 paired MAE gaps, in mm/day.

    `rows` contains (date, reference, GFS, IFS), each in thousandths.
    Use the separately generated scenario index frame for this length.
    """
    import numpy as np

    rows = _bootstrap_rows(rows)
    idx = _validated_indices(indices, length)
    z = np.array([abs(r[2] - r[1]) - abs(r[3] - r[1]) for r in rows], dtype=np.int64)
    return z[idx].mean(axis=1) / 1000


def bootstrap_paired_changes(rows, indices, length):
    """Calculate one model's comparison-minus-published paired loss changes.

    `rows` contains (date, published, comparison, forecast), in thousandths.
    Use a separately seeded `bootstrap_paired_indices` frame for each row.
    """
    import numpy as np

    rows = _bootstrap_rows(rows)
    idx = _validated_indices(indices, length)
    z = np.array([(abs(r[3] - r[2]) - abs(r[3] - r[1])) / 1000 for r in rows])
    return {"change": float(z.mean()), "draws": z[idx].mean(axis=1)}


def bootstrap_interval(draws):
    """NumPy's default linear 2.5% and 97.5% quantiles of 10,000 draws."""
    import numpy as np

    values = np.asarray(draws)
    require(values.shape == (10000,) and values.dtype.kind in "iuf" and bool(np.all(np.isfinite(values))), "bootstrap draws")
    return tuple(float(v) for v in np.quantile(values, [0.025, 0.975], method="linear"))


def bootstrap_scenario_ranges(rows, groups):
    """Calculate both ranges after validating the complete index obligation."""
    validate_scenario_indices(groups)
    rows = _bootstrap_rows(rows)
    return {length: bootstrap_interval(bootstrap_gaps(rows, groups[length], length)) for length in (3, 7)}


def bootstrap_paired_range(rows, indices, length):
    """Calculate one paired-change row after checking its own seeded frame."""
    validate_paired_indices(indices, length)
    result = bootstrap_paired_changes(rows, indices, length)
    return {"change": result["change"], "interval": bootstrap_interval(result["draws"])}


def eligible_station_days(records, references):
    """Select complete 00–23 UTC station-days with unambiguous hourly references.

    Records contain station, time (aware UTC datetime), sid, report, kind,
    measurement_code and quality_code. References map (sid, time) to a list
    of candidate one-hour amounts; duplicates and missing values exclude a day.
    Return a distinct candidate frame and eligible totals with clean flags.
    """
    groups = {}
    copies = Counter()
    for row in records:
        if row["kind"] != "0":
            continue
        stamp = row["time"]
        require(isinstance(stamp, datetime) and stamp.utcoffset() == timedelta(0), "record UTC")
        key = (row["station"], stamp.date())
        groups.setdefault(key, []).append(row)
        copies[(row["sid"], stamp)] += 1
    candidates, eligible = [], {}
    for key, group in sorted(groups.items()):
        sids = {r["sid"] for r in group}
        times = {r["time"] for r in group}
        if (
            len(group) != 24
            or len(times) != 24
            or len(sids) != 1
            or not all(
                r["time"].minute == r["time"].second == r["time"].microsecond == 0
                and r["report"] == "FM94_1"
                and isinstance(r["sid"], str)
                and re.fullmatch(r"WMO-[0-9]+", r["sid"])
                and copies[(r["sid"], r["time"])] == 1
                for r in group
            )
        ):
            continue
        candidates.append(key)
        sid = next(iter(sids))
        values = [references.get((sid, r["time"]), []) for r in sorted(group, key=lambda r: r["time"])]
        if any(type(v) is not list or len(v) != 1 or type(v[0]) is not int or v[0] < 0 for v in values):
            continue
        eligible[key] = {
            "sid": sid,
            "total": sum(v[0] for v in values),
            "clean": all(r["measurement_code"] in ("", None) and r["quality_code"] in ("", None) for r in group),
        }
    return {"candidates": candidates, "eligible": eligible}


def forecast_panel(targets, endpoints):
    """Return paired forecasts and separate missing and negative exclusions.

    Missing endpoint identities are (model, initialization date, lead). Every
    supplied endpoint in the requested frame is validated, including endpoints
    for dates that are incomplete. Unknown endpoint keys are rejected.
    """
    targets = list(targets)
    require(bool(targets) and all(type(d) is date for d in targets) and len(set(targets)) == len(targets), "target frame")
    require(type(endpoints) is dict, "endpoint frame")
    keys = {target: [(model, target - timedelta(days=1), lead) for model in ("GFS", "IFS") for lead in (24, 48)] for target in targets}
    expected = {key for group in keys.values() for key in group}
    require(set(endpoints) <= expected, "unexpected endpoint")
    decoded = {}
    for key, endpoint in endpoints.items():
        require(type(endpoint) in (tuple, list) and len(endpoint) == 2, "endpoint")
        model, init, lead = key
        decoded[key] = forecast_endpoint(endpoint[0], endpoint[1], model, init, lead)
    pairs, missing, negative = {}, {}, []
    for target in sorted(targets):
        absent = [key for key in keys[target] if key not in decoded]
        if absent:
            missing[target] = absent
            continue
        init = target - timedelta(days=1)
        values = {model: forecast_day(decoded[(model, init, 24)], decoded[(model, init, 48)]) for model in ("GFS", "IFS")}
        if None in values.values():
            negative.append(target)
        else:
            pairs[target] = values
    return {"pairs": pairs, "missing_exclusions": missing, "negative_exclusions": negative}


def monthly_summary(daily, historical, thresholds=(25400, 50000, 100000)):
    """Summarize one already selected population and its supplied history."""
    require(bool(daily) and all(type(k) is date for k in daily), "daily frame")
    days = sorted(daily)
    require(all((b - a).days == 1 for a, b in zip(days, days[1:], strict=False)), "daily gap")
    values = [amount(daily[d]) for d in days]
    require(all(type(t) is int and t >= 0 for t in thresholds), "threshold")
    total = sum(values)
    maximum = max(values)
    return {
        "total": total,
        "maximum": maximum,
        "maximum_dates": [d for d in days if daily[d] == maximum],
        "threshold_counts": {t: sum(v >= t for v in values) for t in thresholds},
        "rank": total_rank(total, historical),
    }


def named10_value(raw):
    """Interpret a retained-table lexeme without discarding its provenance."""
    require(type(raw) is str, "named10 lexeme")
    reasons = {"": "empty", "None": "missing", "-9999": "sentinel_-9999", "-1": "sentinel_-1"}
    if raw in reasons:
        return {"raw": raw, "value": None, "reason": reasons[raw]}
    require(re.fullmatch(r"[0-9]+", raw) is not None, "named10 lexeme")
    return {"raw": raw, "value": int(raw), "reason": "value"}


def retained_contributions(contributions, positions, month="2026-09"):
    """Recompute retained-table flags; this is not original-source verification."""
    require(type(month) is str and re.fullmatch(r"\d{4}-\d{2}", month) is not None, "month")
    date.fromisoformat(month + "-01")
    contributions, positions = list(contributions), list(positions)
    require(bool(contributions) and len(contributions) == len(positions), "retained frame")

    def keyed(rows):
        out = {}
        for row in rows:
            require(type(row) is dict and type(row.get("time")) is str and row["time"] not in out, "retained time")
            out[row["time"]] = row
        return out

    cs, ps = keyed(contributions), keyed(positions)
    require(cs.keys() == ps.keys(), "retained alignment")
    totals, counts, metadata = {}, Counter(), []
    for stamp in sorted(cs):
        c, p = cs[stamp], ps[stamp]
        clock = r"(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d|24:00:00"
        require(re.fullmatch(r"\d{4}-\d{2}-\d{2}T(?:" + clock + ")", stamp) is not None, "retained time")
        day = date.fromisoformat(stamp[:10])
        require(stamp.startswith(month + "-") and c["day"] == str(day.day), "retained day")
        require(c["position"] in ("True", "False") and c["strict"] in ("True", "False"), "retained flags")
        require(p["named_reports"] in ("0", "1") and p["blank_codes"] in ("0", "1"), "retained flags")

        def number(raw, optional=False):
            if optional and raw in ("", "None"):
                return None
            require(type(raw) is str and re.fullmatch(r"[0-9]+", raw) is not None, "retained amount")
            return int(raw)

        pub = number(c["pub"])
        own, kag = number(c["own"], True), number(c["kag"], True)
        named = named10_value(c["named10"])
        positional = False
        if p["named_reports"] == "1":
            index = number(p["receiver_index"])
            require((number(p["test_index"]), number(p["test_slot"])) == divmod(index, 2), "position index")
            require(all(p[k] in ("0", "1") for k in ("is_kagoshima", "same_time", "amount_matches")), "position flags")
            positional = p["is_kagoshima"] == p["same_time"] == p["amount_matches"] == "1" and p["period_hours"] == "6"
        strict = (
            positional
            and kag == pub
            and own is not None
            and named["value"] is not None
            and named["value"] * 100 == own
            and p["blank_codes"] == "1"
        )
        require(positional == (c["position"] == "True") and strict == (c["strict"] == "True"), "retained flag discrepancy")
        daily = totals.setdefault(day.isoformat(), {"published": 0, "substitution": 0, "contributions": 0, "position": 0, "strict": 0})
        daily["published"] += pub
        daily["substitution"] += own if strict else pub
        daily["contributions"] += 1
        daily["position"] += positional
        daily["strict"] += strict
        counts["contributions"] += 1
        counts["position"] += positional
        counts["strict"] += strict
        counts["different"] += strict and pub != own
        counts["changed_published_zero"] += strict and pub == 0 and own != pub
        counts["named_reports"] += int(p["named_reports"])
        counts["blank_codes"] += int(p["blank_codes"])
        metadata.append({"time": stamp, **named})
    return {
        "scope": "retained derived tables; not original-source verification",
        "dates": list(totals),
        "daily": totals,
        "counts": dict(counts),
        "named10": metadata,
    }
