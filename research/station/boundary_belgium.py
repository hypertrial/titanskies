"""Pin the observed 23 December EBUM transmission against individual national messages."""

import json
import sys
from hashlib import sha512
from pathlib import Path

from .boundary_order import frames
from .trace_pilot import ROSTER
from .trace_wis import decode

PREFIX = b"ISND10 EBUM 231100\r\r\n"
STAMP = "202612231100"
HEADER = bytes.fromhex("425546520011ee040000160000e300000000000001270007ea0c170b000000000b00000d00c196c7600011c100")


def payload(group, reports):
    if len(group) != 4590 or len(reports) != 13 or any(len(b) != 399 for b in reports):
        raise ValueError("fixed profile lengths")
    if group[:45] != HEADER or group[-4:] != b"7777":
        raise ValueError("unexpected group header or trailer")
    expected = 0
    for report in reports:
        if group[7:35] != report[7:35] or group[36:41] != report[36:41]:
            raise ValueError("profile or time")
        x = int.from_bytes(report[45:-4], "big")
        if x % 64:
            raise ValueError("padding")
        expected = (expected << 2794) + (x >> 6)
    if int.from_bytes(group[45:-4], "big") != expected << 6:
        raise ValueError("ordered bit mismatch")


def witness(directory, national, output):
    page = json.loads(national.read_bytes())
    if not len(page["features"]) == page["numberMatched"] == page["numberReturned"]:
        raise ValueError("incomplete page")
    singles = {}
    for feature in page["features"]:
        props = feature["properties"]
        if (props.get("gts") or {}).get("cccc") != "EBUM":
            continue
        b, h, cells = decode(props)
        if h[0] != STAMP or h[4] != "ISND10" or h[1] in singles:
            raise ValueError("identity or time")
        singles[h[1]] = (b, cells)
    if tuple(sorted(singles)) != ROSTER:
        raise ValueError("incomplete reports")
    found = []
    for line in (directory / "ordered.jsonl").read_text().splitlines():
        entry = json.loads(line)
        raw = (directory / entry["file"]).read_bytes()
        if raw.startswith(PREFIX):
            if sha512(raw).hexdigest() != entry["sha512"]:
                raise ValueError("integrity")
            (group,) = frames(raw, "ISND10EBUM231100")
            (d,) = entry["frames"]
            found.append((group, d["rows"]))
    ((group, rows),) = found
    if tuple(r["sid"] for r in rows) != ROSTER:
        raise ValueError("unexpected transmitted order")
    for r in rows:
        if r["stamp"] != STAMP or r["cells"] != singles[r["sid"]][1]:
            raise ValueError("fields")
    reports = [singles[sid][0] for sid in ROSTER]
    payload(group, reports)
    with output.open("x") as f:
        print(
            """import Trace412
open Trace412
set_option maxRecDepth 16384
set_option maxHeartbeats 8000000
set_option exponentiation.threshold 40000
""",
            file=f,
        )
        print(f"def collective : Nat := 0x{group.hex()}", file=f)
        print("example : collective % 2^38 = 0x37373737 := by decide +kernel", file=f)
        print("example : collective / 2^(4545*8) = 0x" + HEADER.hex() + " := by decide +kernel", file=f)
        for i, sid in enumerate(ROSTER):
            raw, cells = singles[sid]
            print(f"def single{sid} : Nat := 0x{raw.hex()}", file=f)
            print(f"def bytes{sid} : ByteArray := ⟨#{list(raw)}⟩", file=f)
            print(f"example : collective / 2^{38 + 2794 * (12 - i)} % 2^2794 = single{sid} / 2^38 % 2^2794 := by decide +kernel", file=f)
            print(f"example : single{sid} % 2^38 = 0x37373737 := by decide +kernel", file=f)
            print(f"example : single{sid} / 2^2651 % 2^17 = {sid // 1000 * 1024 + sid % 1000} := by decide +kernel", file=f)
            vals = [(cells[0][0] - 27315) * 10, cells[1][0] * 100, None if cells[2][0] is None else cells[2][0] * 100]
            triple = ",".join("none" if x is None else f"some ({x})" for x in vals)
            print(f"example : decode bytes{sid} = some ((155,{sid}),([{triple}],[none,none,none])) := by decide +kernel", file=f)
        print("example : roster[6]? = some 6455 ∧ roster[6/2]? = some 6438 := by decide +kernel", file=f)
    print("verified exact payload bits", 2794 * len(reports))


if __name__ == "__main__":
    witness(*map(Path, sys.argv[1:]))
