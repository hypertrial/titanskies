"""Reconcile raw Brazilian bulletins against both retained Source 412 projections."""

import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from .falsify import digest, frozen_manifest
from .falsify_bits import decode as direct
from .falsify_bits import definitions
from .falsify_bufr import decode, frames
from .falsify_reconstruct import write
from .falsify_recovery import TABLES, verified_bytes
from .falsify_release import FIELDS

SNAPSHOT = "619828dfbb8db93d62512937a137f29ab54f8cc76b569d26adf09dfe2b74f9fc"
PROJECTIONS = {
    "18": "7c1816d4f8b65be340abb2fb8a9153b80fa1d068b066498220d2ba8d287de719",
    "21": "72ce6982e5be7abf79f288e10edf7215fe0363d16087f0354027c6de7fa68ce4",
}
OLDER = "100819 100820 101418 101013 101014 101015 101018 101019 101020 101021 101111 101112 101116 101117 101622 101623".split()


def inventory(world: Path, ledger: dict[str, Any], expand: bool) -> dict[str, str]:
    pins = frozen_manifest(world / "five.56kKAH")
    names = ["20261216" + h + ".bufr" for h in ("14", "16", "17")] + ["historical/2026" + h + ".bufr" for h in OLDER]
    for name in names:
        pins[name] = ledger["files"][name]["sha256"]
    if hashlib.sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest() != SNAPSHOT:
        raise ValueError("baseline changed")
    for name, entry in ledger["files"].items():
        if not re.fullmatch(r"(?:historical/)?2026[0-9]{6}\.bufr", name):
            raise ValueError("unexpected ledger path")
        if name in pins and entry["sha256"] != pins[name]:
            raise ValueError("receipt mismatch")
        if expand:
            pins[name] = entry["sha256"]
    return pins


def extract(world: Path, pins: dict[str, str], ledger: dict[str, Any], tables: Path, out: Path) -> set[str]:
    table = definitions(tables, 33)
    if table[2] != TABLES:
        raise ValueError("table digest")
    seen: set[tuple[str, str]] = set()
    times = set()
    counts: Counter[str] = Counter()
    with (out / "frames.jsonl").open("x") as stream:
        for name, pin in sorted(pins.items()):
            path = world / "inputs" / name
            if path.is_symlink() or path.parent.is_symlink():
                raise ValueError("linked input")
            data = verified_bytes(path, pin)
            if name in ledger["files"] and ledger["files"][name]["size"] != len(data):
                raise ValueError("receipt size")
            for offset, header, msg in frames(data):
                if not msg or not header.startswith("ISAI01 SBBR "):
                    continue
                sha = hashlib.sha256(msg).hexdigest()
                counts["copies"] += 1
                entry: dict[str, Any] = dict(file=name, offset=offset, header=header, sha=sha)
                if (header, sha) in seen:
                    entry["status"] = "repeat"
                else:
                    seen.add((header, sha))
                    if msg[21] != 33:
                        raise ValueError("unsupported bulletin version")
                    rows, offsets = direct(msg, table)
                    status, decoded = decode(msg, True)
                    if status != "decoded" or decoded != rows or not rows:
                        raise ValueError("independent decode failed")
                    stamp = rows[0][1]
                    if any(row[1] != stamp for row in rows) or stamp[6:] != header.split()[2]:
                        raise ValueError("time inconsistency")
                    ids = [row[0] for row in rows]
                    if len(set(ids)) != len(ids) or any(len(row[3]) != 2 for row in rows):
                        raise ValueError("ambiguous address or unsupported width")
                    times.add(stamp)
                    entry.update(status="match", rows=rows, bit_offsets=offsets, version=33, stamp=stamp)
                    counts["subsets"] += len(rows)
                counts[entry["status"]] += 1
                print(json.dumps(entry, separators=(",", ":")), file=stream)
    print(counts, len(times), flush=True)
    write(out / "inventory.json", dict(files=pins, counts=counts, times=sorted(times)))
    return times


def publications(root: Path, ed: str, times: set[str]) -> list[dict[str, Any]]:
    path = root / "projections" / (ed + ".parquet")
    if digest(path) != PROJECTIONS[ed]:
        raise ValueError("Source 412 projection")
    utc = {datetime.strptime(t, "%Y%m%d%H%M").isoformat(): t for t in times}
    by_key: dict[tuple[str, int], list[Any]] = defaultdict(list)
    with duckdb.connect(config={"threads": 2}) as db:
        records = db.execute(
            """SELECT utc,native_id,station,file_no,row_no,variable,value_raw,mc,qc
        FROM read_parquet(?) WHERE utc IN (SELECT unnest(?)) AND variable IN (SELECT unnest(?))
        AND report='FM94_1' AND regexp_full_match(native_id,'WMO-[0-9]{5}')
        ORDER BY utc,native_id,file_no,row_no,variable""",
            [str(path), sorted(utc), list(FIELDS)],
        ).fetchall()
    for t, native, *rest in records:
        by_key[utc[t], int(native[4:])].append(rest)
    result = []
    for (stamp, sid), group in sorted(by_key.items()):
        status = "complete"
        values: list[int | None] = [None] * 4
        if len({tuple(row[:3]) for row in group}) != 1 or len({row[3] for row in group}) != len(group):
            status = "ambiguous"
        else:
            for _, _, _, field, v, m, q in group:
                if not m and not q and re.fullmatch(r"-?\d+(?:\.\d{1,3})?", v or ""):
                    values[FIELDS.index(field)] = int(Decimal(v) * 1000)
            if None in values:
                status = "partial" if any(v is not None for v in values) else "unresolved"
        result.append(dict(stamp=stamp, sid=sid, status=status, obs=values, source=group))
    return result


def run(world: Path, tables: Path, out: Path, expand: bool = False) -> None:
    ledger = json.loads((world / "inputs/.sigma-collect.json").read_bytes())
    pins = inventory(world, ledger, expand)
    out.mkdir()
    times = extract(world, pins, ledger, tables, out)
    for ed in PROJECTIONS:
        pubs = publications(world / "five.56kKAH", ed, times)
        write(out / (ed + ".json"), pubs)
        print(ed, Counter(r["status"] for r in pubs))
    write(
        out / "summary.json",
        dict(expanded=expand, code=digest(Path(__file__)), projections=PROJECTIONS, sha={p.name: digest(p) for p in out.iterdir()}),
    )


if __name__ == "__main__":
    if len(sys.argv) != 4 and not (len(sys.argv) == 5 and sys.argv[4] == "--expand"):
        raise SystemExit("usage: challenge_archive WORLD TABLES OUTPUT [--expand]")
    run(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), expand=len(sys.argv) == 5)
