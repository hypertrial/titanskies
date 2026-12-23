"""Generate kernel checks for the locked December reconstruction and precedence audit."""

import json
import sys
from pathlib import Path

from .falsify_cert import bits, packet, quartet
from .falsify_reconstruct import GAPS, REPLAY
from .falsify_recovery import PIN, verified_bytes

POLICY = "c8cd37e276c02c9bda61637f84b7c1c761e09d4c057eb3eb01c389ca5d0e32ca"
SCORES = "7a88001c01ed4c6556ee268ff959e714f26a2ba8ac8278841fef3c9f16860451"


def vector(v):
    if len(v) != 4:
        raise ValueError("quartet")
    return "[" + ",".join("none" if n is None else f"some ({n} : Int)" for n in v) + "]"


def checked(path, pin):
    return json.loads(verified_bytes(path, pin))


def conflict(root, review, pairs, lines):
    path = review / "replay.jsonl"
    frames = {b["sha"]: b for b in map(json.loads, verified_bytes(path, REPLAY).splitlines())}
    examples = []
    for hour in ("05", "12"):
        stamp = "20261219" + hour + "00"
        (r,) = [r for r in pairs if r["sid"] == 86695 and r["stamp"] == stamp]
        a, b = [frames[k] for k in r["frames"]]
        if (r["header"], r["suffix"], r["delay"], len(a["rows"]), len(b["rows"])) != ("ISAI01 SBBR 19" + hour + "00", "CCD", 95, 424, 1):
            raise ValueError("regime change")
        if not all(len(s[3]) == 2 for s in a["rows"] + b["rows"]):
            raise ValueError("width")
        ids = []
        for frame, j, sid in ((a, 202, 86695), (a, 101, 81831), (b, 0, 86695)):
            if frame["rows"][j][:2] != [sid, stamp]:
                raise ValueError("identity")
            loc = frame["bit_offsets"][j]["sid"]
            ids.append(f"station {bits(packet(root, frame), loc, 17)} {sid} = true")
        av, bv = quartet(root, a, 101), quartet(root, b, 0)
        lines.append("-- " + stamp + " " + " ".join(r["frames"]))
        lines.append(
            "example : " + " ∧ ".join(ids) + f" ∧ {av} = {vector(r['original'])} ∧ {bv} = {vector(r['correction'])} := by decide +kernel"
        )
        examples.append((av, bv, r["observed"]))
    (a, b, u), (c, d, v) = examples
    for i in (0, 3):

        def field(x, ix=i):
            return f"({x}[{ix}]?.join)"

        args = [field(a), field(b), f"(some ({u[i]} : Int))", field(c), field(d), f"(some ({v[i]} : Int))"]
        x = f"[86695,81831,203,102,424,1,4,95,availability {a},availability {b},{i}]"
        y = f"[86695,81831,203,102,424,1,4,95,availability {c},availability {d},{i}]"
        lines.append(
            f"example : ¬ ∃ policy : List Nat → Bool, (if policy {x} then {args[1]} else {args[0]}) = {args[2]} ∧ "
            f"(if policy {y} then {args[4]} else {args[3]}) = {args[5]} := by\n"
            f"  exact incompatible {x} {y} (by decide +kernel) {' '.join(args)} (by decide +kernel) (by decide +kernel)"
        )


def run(root, review, locked, policy, out):
    predictions = checked(locked / "predictions.json", PIN)
    scores = checked(locked / "21.json", SCORES)
    pairs = checked(policy / "21.json", POLICY)
    lines = [
        "import CorrectionEvidence",
        "open CorrectionEvidence Source412Evidence SigmaIndependent",
        "set_option maxRecDepth 8192",
        "set_option maxHeartbeats 4000000",
    ]
    for stamp, suffix in GAPS.items():
        (group,) = [g for g in predictions if g["stamp"] == stamp and g["suffix"] == suffix]
        (option,) = [c for c in group["options"] if c["selected"]]
        ids = option["roster"]
        name = "ids" + stamp
        lines.append(f"def {name} : List Nat := {ids}")
        projected = [x for x in group["projected"] if x > 0]
        lines.append(f"example : embeds {projected} {name} = true := by decide +kernel")
        for r in scores:
            if r["stamp"] != stamp or r["status"] not in ("exact", "different"):
                continue
            symbol = "=" if r["status"] == "exact" else "≠"
            lines.append(
                f"example : routed {name} {r['sid']} {r['donor']} {r['position']} {r['origin']} = true ∧ "
                f"{vector(r['values'])} {symbol} {vector(r['obs'])} := by decide +kernel"
            )
    for r in pairs:
        if None in r["observed"]:
            continue
        a, b, v = r["original"], r["correction"], r["observed"]
        yes = str(15 in r["masks"]).lower()
        mixed = str(v != a and v != b).lower()
        lines.append(f"-- {r['sid']} {r['stamp']} " + " ".join(r["frames"]))
        lines.append(f"example : check {vector(a)} {vector(b)} {vector(v)} = (true,{yes},{mixed}) := by decide +kernel")
    conflict(root, review, pairs, lines)
    with out.open("x") as stream:
        stream.write("\n".join(lines) + "\n")
    print(sum(x.startswith("example") for x in lines), "examples")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
