"""Decode the frozen GDAS weather profile independently from the raw message bytes.

The supervisor authenticates the complete member and the dictionary. Exhaust the
iterator before accepting a cycle. Unknown templates and ambiguous fields fail.
"""

import time

import bettong_adpsfc as adpsfc


def _check(ok):
    if not ok:
        raise ValueError("unsupported weather message or ambiguous observation")


def line(record, message):
    """Render the canonical location, exclusion mask and weather projection."""

    def scalar(name):
        values = [item["value"] for item in record["occurrences"] if item["name"] == name]
        _check(len(values) == 1)
        return values[0]

    ids = list(map(scalar, adpsfc.FIELDS[:7]))
    mask = sum((v is None) << i for i, v in enumerate(ids))
    prefix = f"{message} {record['subset']} {mask} "
    if mask:
        return (prefix + "-\n").encode("ascii")
    sid = ids[0] * 1000 + ids[1]
    _check(sid <= 99999)
    identity = f"{sid:05} {ids[2]:04}" + "".join(f"{v:02}" for v in ids[3:])
    meta = [scalar(name) for name in ("BORG", "BUHD", "SEQNUM")]
    _check(all(isinstance(text, str) and text.isascii() and text.isprintable() for text in meta))
    _check(len(record["precipitation"]) <= 30)
    rain = [
        f"{-p['hours'] if p['hours'] is not None else -999} {p['tenths'] if p['tenths'] is not None else -9999}"
        for p in record["precipitation"]
    ]
    values = [scalar(k) for k in ("TMDB", "WSPD", "PRES")] + [record["wind_period_raw"]]
    result = prefix + " ".join([identity, *meta, *rain]).rstrip(" ") + "".join("|" + str(-1 if v is None else v) for v in values)
    return (result + "\n").encode("ascii")


def _render(subset, values, duplicates, pairs, wind_period, message):
    def scalar(name):
        _check(name in values and name not in duplicates)
        return values[name]

    ids = list(map(scalar, adpsfc.FIELDS[:7]))
    mask = sum((v is None) << i for i, v in enumerate(ids))
    prefix = f"{message} {subset} {mask} "
    if mask:
        return (prefix + "-\n").encode("ascii")
    sid = ids[0] * 1000 + ids[1]
    _check(sid <= 99999)
    identity = f"{sid:05} {ids[2]:04}" + "".join(f"{v:02}" for v in ids[3:])
    meta = [scalar(name) for name in ("BORG", "BUHD", "SEQNUM")]
    _check(all(isinstance(text, str) and text.isascii() and text.isprintable() for text in meta))
    _check(len(pairs) <= 30)
    rain = [
        f"{-hours if hours is not None else -999} {tenths if tenths is not None else -9999}"
        for hours, tenths in pairs
    ]
    values = [scalar(k) for k in ("TMDB", "WSPD", "PRES")] + [wind_period]
    result = prefix + " ".join([identity, *meta, *rain]).rstrip(" ") + "".join("|" + str(-1 if v is None else v) for v in values)
    return (result + "\n").encode("ascii")


def _time(deadline):
    if not time.monotonic() < deadline:
        raise TimeoutError("weather deadline")


def messages(raw, deadline=float("inf")):
    """Validate all message boundaries including inter-message and terminal fill."""
    _check(0 < len(raw) < 100_000_000)
    at = 0
    while at < len(raw):
        _time(deadline)
        _check(raw[at : at + 4] == b"BUFR")
        size = int.from_bytes(raw[at + 4 : at + 7], "big")
        end = at + size
        _check(24 <= size and end <= len(raw) and raw[end - 4 : end] == b"7777")
        _check(raw[at + 7] == 3)
        if raw[at + 16 : at + 18] == b"\0e":
            yield at, raw[at:end]
        pad = 8 - size % 8
        _check(raw[end : end + pad] == bytes(pad))
        at = end + pad
    _time(deadline)


def rows(raw, table, deadline):
    _time(deadline)
    count = 0
    for message, (offset, data) in enumerate(messages(raw, deadline), 1):
        for record in adpsfc.iter_decode(data, table):
            _time(deadline)
            count += 1
            yield offset, line(record, message)
            _time(deadline)
    _check(count > 0)
    _time(deadline)


def compiled_rows(raw, table, deadline):
    """Use a fresh dictionary program for each independently reread cycle."""
    count = 0
    for message, offset, record in adpsfc.compact_messages(messages(raw, deadline), table, deadline):
        _time(deadline)
        count += 1
        yield offset, _render(*record, message)
    _check(count > 0)
    _time(deadline)
