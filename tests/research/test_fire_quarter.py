import copy
from datetime import UTC, datetime, timedelta

import pytest
from research.fire_capacity.frame import digest as _digest
from research.fire_capacity.quarter import reconcile
from research.fire_capacity.synthetic import name


def artifact(value):
    return {"sha256": _digest(value), "value": value}


@pytest.fixture(scope="module")
def inputs():
    start = datetime(2026, 9, 1, tzinfo=UTC)
    weeks = []
    for w in range(13):
        slots = []
        for i in range(2016):
            utc = (start + timedelta(minutes=5 * (w * 2016 + i))).strftime("%Y-%m-%dT%H:%M:%SZ")
            when = datetime.fromisoformat(utc)
            key = when.strftime("ABI-L2-FDCC/%Y/%j/%H/") + name(when, True)
            slots.append(
                {"utc": utc, "sha256": _digest(w) if i == 0 else None, "mode": "M4" if i == 0 else None, "key": key if i == 0 else None}
            )
        weeks.append({"week": w + 1, "slots": slots})
    plan = {
        "schema": "fire-frame/v1",
        "manifest_sha256": _digest("manifest"),
        "weeks_sha256": _digest("weeks"),
        "policy_sha256": "b" * 64,
        "software_sha256": "c" * 64,
        "weeks": weeks,
    }
    digest = _digest(plan)
    receipts = []
    for week in weeks:
        rows = [
            {
                "utc": week["slots"][0]["utc"],
                "quantity": q,
                "source_sha256": week["slots"][0]["sha256"],
                "claim_sha256": "d" * 64,
                "status": "SAT",
            }
            for q in ("power", "temperature", "area")
        ]
        receipt = {
            "schema": "fire-week-receipt/v1",
            "week": week["week"],
            "plan_sha256": digest,
            "contract": artifact(
                {
                    "plan_sha256": digest,
                    "frame_sha256": _digest(week),
                    "policy_sha256": plan["policy_sha256"],
                    "software_sha256": plan["software_sha256"],
                }
            ),
            "result": artifact(rows),
            "archive": artifact(
                {
                    "manifest_sha256": _digest(week),
                    "attestation_sha256": _digest(["a", week["week"]]),
                    "kit_sha256": _digest(["k", week["week"]]),
                }
            ),
            "gaps": artifact([s["utc"] for s in week["slots"][1:]]),
        }
        receipt["replay"] = artifact(
            {
                "verified": True,
                **{f"{n}_sha256": receipt[n]["sha256"] for n in ("contract", "result", "archive", "gaps")},
                "results": copy.deepcopy(rows),
            }
        )
        receipts.append(receipt)
    return plan, receipts, digest


def test_complete_deterministic(inputs):
    plan, receipts, digest = inputs
    result = reconcile(plan, receipts, expected_plan_sha256=digest)
    assert result == reconcile(plan, list(reversed(receipts)), expected_plan_sha256=digest)
    assert result["all_observed_decided"] and not result["complete_coverage"]
    assert result["totals"] == {
        q: {"SAT": 13, "UNSAT": 0, "UNKNOWN": 0, "UNAVAILABLE": 0, "TIMEOUT": 0, "ERROR": 0, "missing": 26195}
        for q in ("power", "temperature", "area")
    }


@pytest.mark.parametrize("mutation", ["duplicate_week", "archive", "gap", "source", "duplicate", "replay", "contract", "digest"])
def test_rejects_tampering(inputs, mutation):
    plan, receipts, digest = copy.deepcopy(inputs)
    r = receipts[0]
    if mutation == "duplicate_week":
        receipts[1] = r
    elif mutation == "archive":
        r["archive"]["value"]["kit_sha256"] = receipts[1]["archive"]["value"]["kit_sha256"]
        r["archive"] = artifact(r["archive"]["value"])
        r["replay"]["value"]["archive_sha256"] = r["archive"]["sha256"]
        r["replay"] = artifact(r["replay"]["value"])
    elif mutation == "gap":
        r["gaps"] = artifact(r["gaps"]["value"][:-1])
    elif mutation == "contract":
        r["contract"]["value"]["software_sha256"] = "e" * 64
        r["contract"] = artifact(r["contract"]["value"])
    elif mutation == "digest":
        digest = "0" * 64
    else:
        rows = r["result"]["value"]
        if mutation == "source":
            rows[0]["source_sha256"] = "f" * 64
        elif mutation == "duplicate":
            rows.append(copy.deepcopy(rows[0]))
        elif mutation == "replay":
            r["replay"]["value"]["results"][0]["claim_sha256"] = "e" * 64
            r["replay"] = artifact(r["replay"]["value"])
        if mutation != "replay":
            r["result"] = artifact(rows)
            r["replay"]["value"]["result_sha256"] = r["result"]["sha256"]
            r["replay"]["value"]["results"] = copy.deepcopy(rows)
            r["replay"] = artifact(r["replay"]["value"])
    with pytest.raises(ValueError):
        reconcile(plan, receipts, expected_plan_sha256=digest)


def test_inconclusive_never_closes(inputs):
    plan, receipts, digest = copy.deepcopy(inputs)
    r = receipts[0]
    r["result"]["value"][0]["status"] = "UNKNOWN"
    r["result"] = artifact(r["result"]["value"])
    r["replay"]["value"]["result_sha256"] = r["result"]["sha256"]
    r["replay"]["value"]["results"] = copy.deepcopy(r["result"]["value"])
    r["replay"] = artifact(r["replay"]["value"])
    result = reconcile(plan, receipts, expected_plan_sha256=digest)
    assert result["all_observed_decided"] is False
    assert result["totals"]["power"]["UNKNOWN"] == 1
