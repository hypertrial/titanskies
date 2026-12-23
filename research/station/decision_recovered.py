"""Reproduce the first recovered Brazilian correction against the pre-recovery lock."""

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from .decision_rules import JOINED, classify
from .falsify import scale
from .falsify_bits import decode as direct
from .falsify_bits import definitions
from .falsify_bufr import decode, frames
from .falsify_cert import bits
from .falsify_proof import checked, vector
from .falsify_recovery import PIN, TABLES, verified_bytes

CONTAINER = "d948294db8c64d3559fa4587f656c5c0c73257580dea5d1c0681210942be5bf6"
FRAME = "ab7ff279d261b9e68cf22eca23c85787129f9eee3c9da854e55ebd5147ae4086"
STAMP = "202612161300"
HEADER = "ISAI01 SBBR 161300 CCC"


def validate(rows: list[Any], choice: dict[str, Any]) -> None:
    ids = [r[0] for r in rows]
    if ids != choice["roster"] or len(ids) != 11 or len(set(ids)) != 11 or any(r[1] != STAMP or len(r[3]) != 2 for r in rows):
        raise ValueError("roster, time or width")
    for j, p in zip(range(6), choice["predictions"], strict=True):
        if (p["sid"], p["position"], p["donor"], p["origin"]) != (ids[j * 2], j * 2 + 1, ids[j], j + 1):
            raise ValueError("positional prediction")
        if list(scale(rows[j][3][0])) != p["values"]:
            raise ValueError("quartet prediction")


def run(world: Path, tables: Path, locked: Path, joined: Path, out: Path) -> None:
    data = verified_bytes(world / "inputs/2026121614.bufr", CONTAINER)
    ((offset, msg),) = [(i, m) for i, h, m in frames(data) if h == HEADER]
    table = definitions(tables, 33)
    if table[2] != TABLES or hashlib.sha256(msg).hexdigest() != FRAME or msg[21] != 33:
        raise ValueError("unexpected frame or definitions")
    rows, offsets = direct(msg, table)
    status, other = decode(msg, True)
    if status != "decoded" or other != rows:
        raise ValueError("decoder disagreement")
    (group,) = [g for g in json.loads(verified_bytes(locked, PIN)) if g["challenge"] and g["stamp"] == STAMP]
    (choice,) = [c for c in group["options"] if c["selected"]]
    validate(rows, choice)
    lines = ["import DecisionEvidence", "open Source412Evidence SigmaIndependent", f"-- {HEADER} offset {offset} SHA256 {FRAME}"]
    for loc, sid in zip(offsets, choice["roster"], strict=True):
        lines.append(f"example : station {bits(msg, loc['sid'], 17)} {sid} = true := by decide +kernel")

    def primary(j: int) -> str:
        specs = [("temperature", 16), ("windSpeed", 12), ("windDirection", 9), ("pressure", 14)]
        return "(quartet " + " ".join(f"(extract {bits(msg, offsets[j][k], w)} {w})" for k, w in specs) + ")"

    publications = {ed: checked(joined / ed / "joined.json", pin) for ed, pin in JOINED.items()}
    for j, p in enumerate(choice["predictions"]):
        sid = p["sid"]
        obs = vector(p["values"])
        for edition in publications.values():
            fields = [r["fields"] for r in edition if r["stamp"] == STAMP and r["sid"] == sid]
            if sid == 81937 and not fields:
                continue
            (actual,) = fields
            expected = [("blank" if v is None else "numeric", v) for v in p["values"]]
            if [classify(cell, sid) for cell in actual] != expected or sid == 81937:
                raise ValueError("unexpected published row")
        name_check = "" if sid in (86649, 81937) else f" ∧ {primary(j * 2)} ≠ {obs}"
        lines.append(f"-- {sid} from {p['donor']}, " + ("no joined output" if sid == 81937 else "both editions"))
        lines.append(f"example : WorldSigma.donorIndex {2 * j + 1} = {j} ∧ {primary(j)} = {obs}{name_check} := by decide +kernel")
    with out.open("x") as stream:
        stream.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
