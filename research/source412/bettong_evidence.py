"""Reconcile the frozen Source 412 Table 1 retrospective receipts.

This checks receipt assertions only. It does not read the underlying archives or
projection files, repeat the scientific calculations, or authorize promotion.
"""

import datetime as dt
import hashlib
import json
from collections import Counter

_RECEIPTS = (
    "8dadb79abbfe84f1d53e4098a9a09e73c30ddf86c49c830adbbe2a8ffa2ac23d",
    "6c17426ce6f62a10e26ac4d906cd0c9dd89679886bfd1b99e98a729861196c5a",
    "c95d1c734b0d9c76e40b3a8f8b59b90192223bab3a2476dbb7c404b1d3b7c3b6",
    "c4e955f72443bd204f3d51691b50de2c231f4710e938ceffd35b776e2c6b996e",
)


def _need(value):
    if not value:
        raise ValueError("Source 412 evidence reconciliation failed")


def _object(pairs):
    result = {}
    for key, value in pairs:
        _need(key not in result)
        result[key] = value
    return result


def _parse(raw, pin):
    _need(type(raw) is bytes and len(raw) <= 1_000_000 and hashlib.sha256(raw).hexdigest() == pin)
    result = json.loads(raw, object_pairs_hook=_object, parse_constant=lambda _: _need(False))
    _need(type(result) is dict)
    return result


def _count(value):
    _need(type(value) is int and value >= 0)
    return value


def reconcile(archive: bytes, candidates: bytes, targets: bytes, projection: bytes) -> dict:
    """Reconcile exact frozen receipt bytes; the resulting scope is retrospective."""
    a, c, t, p = [_parse(raw, pin) for raw, pin in zip((archive, candidates, targets, projection), _RECEIPTS, strict=True)]
    _need(a.get("schema") == "source412.archive-replay/1" and a.get("complete") is True)
    _need(t.get("schema") == "source412.target-audit/1" and t.get("edition") == "2026-12-18" and t.get("raw_recomputed") is False)
    _need(p.get("mode") == "full3")
    _need(type(a.get("days")) is list and type(c.get("days")) is list and len(a["days"]) == len(c["days"]) == 266)
    expected = [(dt.date(2026, 3, 30) + dt.timedelta(days=i)).strftime("%Y%m%d") for i in range(266)]
    valid = excluded = missing = 0
    for day, ar, ca in zip(expected, a["days"], c["days"], strict=True):
        _need(type(ar) is dict and type(ca) is dict and ar["day"] == ca["day"] == day)
        n, x, m = _count(ar["valid"]), _count(ar["excluded"]), _count(ca["missing_values"])
        _need(m <= n and ca["retained"] == n and ca["excluded"] == x)
        _need(ar["mask_counts"] == ca["masks"] == {"0": n, "3": x})
        _need(ar["archive"] == ca["archive_receipt_digest"] and ar["weather"] == ca["weather"])
        cycles = ar["cycles"]
        _need(type(cycles) is dict and set(cycles) == ({"00", "06", "12"} if day == "20260901" else {"00", "06", "12", "18"}))
        _need(ar["exception"] == ("18 UTC cycle absent" if day == "20260901" else None))
        for row in cycles.values():
            _need(type(row) is dict and set(row) == {"valid", "excluded", "messages"})
            for k in row:
                _count(row[k])
            _need(row["messages"] > 0)
        _need(sum(r["valid"] for r in cycles.values()) == n and sum(r["excluded"] for r in cycles.values()) == x)
        valid += n
        excluded += x
        missing += m
    _need((valid, excluded, missing) == (36_727_646, 8_347_896, 6_313_327))
    _need(c["rows"] == valid and c["missing_values"] == missing and p["excluded_identity"] == excluded and t["weather"] == valid)
    _need(
        a["reference"] == c["receipt_sha256"] and a["inventory"] == c["archive_inventory_sha256"] == p["pins"]["inventory/receipt02.json"]
    )
    outputs = p["outputs"]
    _need(set(outputs) == {"candidate-a", "candidate-b", "target-a", "target-b"})
    for name in ("candidate-a", "candidate-b"):
        _need(outputs[name] == {"rows": valid, "sha256": c["projection_sha256"], "size": 1_721_308_884})
    for name in ("target-a", "target-b"):
        _need(outputs[name] == {"rows": 708_786, "sha256": t["pins"]["targets"], "size": 30_227_529})
    cov = t["coverage"]
    reasons = {
        "field_exclusion": 2_197_005,
        "flagged": 230,
        "incomplete_fields": 7_834_800,
        "one": 267_397,
        "period": 146_019,
        "two": 89_306,
        "zero": 8_773_546,
    }
    _need(
        cov
        == {
            "excluded": 19_308_303,
            "exclusion_reasons": reasons,
            "projection_rows": 708_786,
            "raw_total": 20_017_089,
            "retained": 708_786,
            "unexplained": 0,
        }
    )
    _need(sum(reasons.values()) == cov["excluded"] and cov["excluded"] + cov["retained"] == cov["raw_total"] and t["fields"] == 49_247_689)
    months = t["months"]
    _need(type(months) is list and [m["month"] for m in months] == [f"2026-{i:02}" for i in range(3, 13)])
    terminal = Counter()
    field_total = selected = 0
    for month in months:
        selected += _count(month["selected"])
        for label, count in month["fields"]:
            _need(type(label) is str)
            field_total += _count(count)
        for reason, label, count, fields in month["terminal"]:
            _need(type(reason) is str and type(label) is str)
            terminal[reason] += _count(count)
            _count(fields)
    _need(selected == 708_786 and field_total == t["fields"] and terminal == Counter({**reasons, "selected": 708_786}))
    return {
        "schema": "source412.table1-reconciliation/1",
        "edition": t["edition"],
        "days": 266,
        "candidate_rows": valid,
        "missing_values": missing,
        "identity_excluded": excluded,
        "target_rows": selected,
        "target_exclusions": reasons,
        "candidate_sha256": c["projection_sha256"],
        "target_sha256": t["pins"]["targets"],
        "archive_reference_sha256": a["reference"],
        "archive_inventory_sha256": a["inventory"],
        "receipt_sha256": dict(zip(("archive", "candidates", "targets", "projection"), _RECEIPTS, strict=True)),
        "raw_recomputed": False,
        "scope": "frozen receipt reconciliation only; projection bytes and raw data not independently read, no promotion",
    }


def _bridge(raw, archive, target):
    bridge = json.loads(raw, object_pairs_hook=_object, parse_constant=lambda _: _need(False))
    _need(type(bridge) is dict and set(bridge) == {"archive_receipt_sha256", "days", "parquet_sha256", "rows", "schema", "scope"})
    _need(bridge["scope"] == "physical row order per filename against daily PSV; no raw archive recomputation")
    _need(type(bridge["days"]) is list)
    _need(bridge["schema"] == "source412.weather-bridge/1" and bridge["archive_receipt_sha256"] == _RECEIPTS[0])
    _need(bridge["parquet_sha256"] == target["pins"]["weather"] and _count(bridge["rows"]) == target["weather"])
    for day, physical in zip(archive["days"], bridge["days"], strict=True):
        _need(type(physical) is dict and _count(physical["rows"]) == day["valid"])
        _need(physical == {"day": day["day"], "rows": day["valid"], "weather_sha256": day["weather"]})
    return bridge


def linked_report(files):
    """Connect the archived census and weather checks to the two audited projections."""
    files = {name: files[name] for name in files}
    _need(all(type(raw) is bytes and 0 < len(raw) <= 1_000_000 for raw in files.values()))
    _need(set(files) == {"archive", "candidates", "targets", "projection", "census", "bridge", "inventory", "locations"})
    summary = reconcile(files["archive"], files["candidates"], files["targets"], files["projection"])
    _need(hashlib.sha256(files["census"]).hexdigest() == "0888fe3512b7c597921a32069b76b8a2cac87f34000d36aee7af054cebb4c29f")
    original, corrected = [json.loads(row, object_pairs_hook=_object) for row in files["census"].splitlines()]
    _need((original["edition"], corrected["edition"]) == ("18", "21"))
    target = json.loads(files["targets"])
    archive = json.loads(files["archive"])
    _need(original["pins"]["../../titanskies-data/source412-v2/18.psv"] == target["pins"]["census"])
    _need(original["pins"]["../../titanskies-data/source412-v2/18.log"] == original["counts"])
    inventory = _parse(files["inventory"], archive["inventory"])["records"]
    inventory = [r for r in inventory if r["basis"] == "archive_set"]
    _need(hashlib.sha256(files["locations"]).hexdigest() == archive["reference"])
    locations = [json.loads(row, object_pairs_hook=_object) for row in files["locations"].splitlines()]
    totals = locations.pop()
    _need(totals["complete"] is True and totals["days"] == 266 and totals["valid"] == summary["candidate_rows"])
    _need(totals["excluded"] == summary["identity_excluded"] and totals["locations"] == archive["locations"])
    _need(totals["inventory"] == archive["inventory"])
    bridge = _bridge(files["bridge"], archive, target)
    for day, source, location in zip(archive["days"], inventory, locations, strict=True):
        _need(source["file"] == day["day"] + ".tar.gz" and source["sha256"] == day["archive"])
        _need(location["locations"] == archive["locations"])
        for key in ("archive", "day", "weather", "cycles", "mask_counts", "valid", "excluded", "occurrence_sha256", "exception"):
            _need(location[key] == day[key])
    return {
        **summary,
        "census_sha256": target["pins"]["census"],
        "weather_sha256": bridge["parquet_sha256"],
        "linked_receipts": {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()},
    }


def bound_search(directory, output, receipts, session, trusted):
    """Run a private retrospective search against an independently supplied manifest digest."""
    import os
    import stat
    from dataclasses import asdict

    from bettong.canonical import digest_of
    from bettong.ledger import Actor
    from bettong.population import Projection, Search
    from bettong.population_bound import run_bound

    def read(path):
        with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
            info = os.fstat(stream.fileno())
            _need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 1_000_000)
            raw = stream.read(info.st_size + 1)
            _need(len(raw) == info.st_size)
            return raw

    receipt = directory / "full3-receipt.json"
    _need("projection" not in receipts)
    files = {name: read(path) for name, path in {**receipts, "projection": receipt}.items()}
    report = linked_report(files)
    pins = report["linked_receipts"].copy()
    outputs = json.loads(files["projection"])["outputs"]
    spec = Search(
        pins.pop("projection"), Projection(**outputs["target-a"]), Projection(**outputs["candidate-a"]), 3, (-1440, 0, 1440), 512_000_000
    )
    actor = Actor("operator", "source412-search", session)
    study = "source412-table1"
    contract = digest_of({"schema": "bettong.population/1", **asdict(spec)})
    _need(
        digest_of(
            dict(schema="bettong.population-evidence/1", investigation=study, operator=actor.to_dict(), contract=contract, evidence=pins)
        )
        == trusted
    )
    head = run_bound(
        spec,
        study,
        actor,
        output,
        (directory / "full2-target-a.tsv", directory / "full3-target-b.tsv"),
        (directory / "full3-audit-candidate-a.tsv", directory / "full3-candidate-b.tsv"),
        provenance_path=receipt,
        evidence=receipts,
        trusted=trusted,
    )
    return dict(report=report, manifest=trusted, lifecycle_head=head, contract=contract, raw_recomputed=False)
