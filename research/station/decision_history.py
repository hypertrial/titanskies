"""Read-only reconciliation of the 37 pinned historical challenge windows."""

import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import eccodes as ec

from .falsify import scale
from .falsify_bits import decode as direct
from .falsify_bits import definitions
from .falsify_bufr import decode, frames
from .falsify_reconstruct import TARGET, write
from .falsify_recovery import TABLES
from .falsify_transfer import CHALLENGES

TRANSFER = "bc29e816c542b55d7efc89e745751a556e97a9342652c647f0bdec803d98cefb"


def checked(path: Path, expected: str) -> Any:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"digest mismatch: {path}")
    return json.loads(data)


def compare(rows: Any, challenge: dict[str, Any], transfer: dict[str, Any]) -> dict[str, Any]:
    ids = [r[0] for r in rows]
    result = {"order": ids, "widths": [len(r[3]) for r in rows], "rows": rows}
    if any(r[1] != challenge["stamp"] for r in rows) or ids.count(TARGET) != 1:
        return dict(result, status="inconclusive_target_or_time")
    i = ids.index(TARGET)
    slots = [(j, k, cell) for j, row in enumerate(rows) for k, cell in enumerate(row[3])]
    if i >= len(slots):
        return dict(result, status="inconclusive_slots")
    j, k, cell = slots[i]
    vals = list(scale(cell))
    actual = dict(target_position=i + 1, donor=ids[j], origin=j + 1, occurrence=k + 1, values=vals)
    best = [c for c in transfer["candidates"] if c["shortest"]]
    prediction = best[0] if len(best) == 1 else None
    old = challenge["donor_record"]
    result.update(
        actual=actual,
        historical_donor=old["sid"],
        historical_values=old["values"],
        historical_identity_match=ids[j] == old["sid"] and k == 0,
        historical_values_match=None if None in vals or None in old["values"] else vals == old["values"],
        projected_order_match=ids == transfer["projected"],
        predicted_address=(None if prediction is None else {key: prediction[key] for key in ("position", "donor", "origin", "occurrence")}),
        predicted_order_match=None if prediction is None else ids == prediction["roster"],
        predicted_address_match=None,
    )
    if prediction is not None:
        result["predicted_address_match"] = (i + 1, ids[j], j + 1, k + 1) == tuple(
            prediction[x] for x in ("position", "donor", "origin", "occurrence")
        )
    result["status"] = "inconclusive_identity_or_value" if not ids[j] or ids.count(ids[j]) != 1 or None in vals else "compared"
    return result


def run(inventory: Path, transfer_path: Path, inputs: Path, tables: Path, out: Path) -> None:
    challenges = checked(inventory, CHALLENGES)
    transfer = checked(transfer_path, TRANSFER)
    if len(challenges) != 37 or len({c["stamp"] for c in challenges}) != 37 or transfer["inventory"] != CHALLENGES:
        raise ValueError("unexpected inventory")
    predictions = {x["stamp"]: x for x in transfer["keys"]}
    if set(predictions) != {x["stamp"] for x in challenges}:
        raise ValueError("transfer keys")
    table = definitions(tables, 33)
    if table[2] != TABLES:
        raise ValueError("table digest")
    ledger_data = (inputs / ".sigma-collect.json").read_bytes()
    ledger = json.loads(ledger_data)
    windows: dict[str, Any] = {}
    for c in challenges:
        t = datetime.strptime(c["stamp"], "%Y%m%d%H%M")
        for h in (0, 1):
            name = "historical/" + (t + timedelta(hours=h)).strftime("%Y%m%d%H.bufr")
            windows.setdefault(name, None)
    cache = {}
    for name in windows:
        entry = ledger["files"].get(name)
        if not entry:
            windows[name] = {
                "status": "unavailable" if name in ledger.get("unavailable", {}) else "pending",
                "detail": ledger.get("unavailable", {}).get(name),
            }
            continue
        data = (inputs / name).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if sha != entry["sha256"] or len(data) != entry["size"]:
            raise ValueError(f"container mismatch: {name}")
        windows[name] = {"status": "verified", "sha256": sha, "source": entry.get("source")}
        cache[name] = list(frames(data))
    results = []
    for c in challenges:
        stamp = c["stamp"]
        t = datetime.strptime(stamp, "%Y%m%d%H%M")
        names = ["historical/" + (t + timedelta(hours=h)).strftime("%Y%m%d%H.bufr") for h in (0, 1)]
        prefix = "ISAI01 SBBR " + stamp[6:]
        records = {}
        for name in names:
            for offset, header, msg in cache.get(name, []):
                if not msg or not (header == prefix or header.startswith(prefix + " ")):
                    continue
                sha = hashlib.sha256(msg).hexdigest()
                key = header + "/" + sha
                if key not in records:
                    try:
                        if msg[21] != 33:
                            raise ValueError(f"unverified table version {msg[21]}")
                        status, rows = decode(msg, True)
                        other, _ = direct(msg, table)
                        if status != "decoded" or rows != other:
                            raise ValueError("decoders disagree or unsupported profile")
                        item = compare(rows, c, predictions[stamp])
                    except (ec.CodesInternalError, ValueError, KeyError, IndexError, OverflowError) as e:
                        item = {"status": "unsupported", "reason": str(e)}
                    records[key] = dict(
                        header=header,
                        sha256=sha,
                        suffix_matches=(header == prefix + ("" if c["target_record"]["bbb"] == "-" else " " + c["target_record"]["bbb"])),
                        **item,
                        copies=[],
                    )
                records[key]["copies"].append({"file": name, "offset": offset})
        results.append(dict(stamp=stamp, windows=names, records=list(records.values())))
    report = dict(
        inventory=CHALLENGES,
        transfer=TRANSFER,
        tables=TABLES,
        ledger_sha256=hashlib.sha256(ledger_data).hexdigest(),
        windows=windows,
        results=results,
        counts=dict(Counter(w["status"] for w in windows.values())),
    )
    write(out, report)
    print(
        json.dumps(
            {
                "challenges": len(results),
                "windows": len(windows),
                "coverage": report["counts"],
                "frames": sum(len(x["records"]) for x in results),
            }
        )
    )


def watch(inventory: Path, transfer_path: Path, inputs: Path, tables: Path, out: Path) -> None:
    """Observe historical receipts for one day without taking the collector lock."""
    out.mkdir()
    previous = None
    deadline = time.monotonic() + 86400
    sequence = 0
    while time.monotonic() < deadline:
        state = json.loads((inputs / ".sigma-collect.json").read_bytes())
        current = [{k: v for k, v in state.get(column, {}).items() if k.startswith("historical/")} for column in ("files", "unavailable")]
        if current != previous:
            path = out / f"{sequence:04}.json"
            run(inventory, transfer_path, inputs, tables, path)
            if not json.loads(path.read_bytes())["counts"].get("pending"):
                return
            previous = current
            sequence += 1
        time.sleep(60)
    raise SystemExit("Historical watch expired with pending windows.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--watch"] and len(sys.argv) == 7:
        watch(*map(Path, sys.argv[2:]))
        sys.exit(0)
    if len(sys.argv) != 6:
        raise SystemExit("usage: decision_history INVENTORY TRANSFER INPUTS TABLES OUTPUT")
    run(*map(Path, sys.argv[1:]))
