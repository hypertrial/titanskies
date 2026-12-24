"""Test every selected pre-recovery Brazilian roster and each forecastable primary slot."""

import json
import sys
from pathlib import Path
from typing import Any

from .challenge_policy import SUMMARY
from .falsify import digest, scale
from .falsify_cert import bits, packet, quartet
from .falsify_proof import checked, vector
from .falsify_reconstruct import GAPS, write
from .falsify_recovery import PIN, verified_bytes


def compare(frame: dict[str, Any], choice: dict[str, Any]) -> list[dict[str, Any]]:
    rows = frame["rows"]
    ids = [r[0] for r in rows]
    if not ids or len(set(ids)) != len(ids) or any(len(r[3]) != 2 or r[1] != frame["stamp"] for r in rows):
        raise ValueError("layout")
    if ids != choice["roster"]:
        raise ValueError("roster differs from forecast")
    results = []
    for i, p in zip(range(0, len(ids), 2), choice["predictions"], strict=True):
        j = i // 2
        if (p["sid"], p["position"], p["donor"], p["origin"]) != (ids[i], i + 1, ids[j], j + 1):
            raise ValueError("address")
        if (p["values"] is None) != (p["record"] is None):
            raise ValueError("record presence")
        raw = list(scale(rows[j][3][0]))
        status = "unavailable" if p["values"] is None else "exact" if p["values"] == raw else "different"
        results.append(dict(prediction=p, raw=raw, status=status))
    return results


def run(world: Path, archive: Path, out: Path) -> None:
    summary = checked(archive / "summary.json", SUMMARY)
    frames = [
        f
        for f in map(json.loads, verified_bytes(archive / "frames.jsonl", summary["sha"]["frames.jsonl"]).splitlines())
        if f["status"] == "match"
    ]
    locked = checked(world / "next/locked/predictions.json", PIN)
    lines = ["import DecisionEvidence", "open Source412Evidence SigmaIndependent"]
    evidence = {}
    for stamp, suffix in GAPS.items():
        (group,) = [g for g in locked if g["challenge"] and (g["stamp"], g["suffix"]) == (stamp, suffix)]
        (choice,) = [c for c in group["options"] if c["selected"]]
        header = "ISAI01 SBBR " + stamp[6:] + (" " + suffix if suffix != "-" else "")
        (frame,) = [f for f in frames if f["stamp"] == stamp and f["header"] == header]
        results = compare(frame, choice)
        msg = packet(world, frame)
        lines.append(f"-- {header} {frame['sha']}")
        for off, sid in zip(frame["bit_offsets"], choice["roster"], strict=True):
            raw = bits(msg, off["sid"], 17)
            # A missing WMO identifier occupies a real slot. Never call it a station.
            check = f"station {raw} {sid} = true" if sid else f"extract {raw} 17 = 131071"
            lines.append(f"example : {check} := by decide +kernel")
        for j, r in enumerate(results):
            v = r["prediction"]["values"]
            claim = f"WorldSigma.donorIndex {2 * j + 1} = {j}"
            if v is not None:
                op = "=" if r["status"] == "exact" else "≠"
                claim += f" ∧ {quartet(world, frame, j)} {op} {vector(v)}"
            lines.append(f"example : {claim} := by decide +kernel")
        evidence[stamp] = dict(header=header, sha=frame["sha"], slots=results)
        print(header, len(choice["roster"]), {k: sum(x["status"] == k for x in results) for k in ("exact", "different", "unavailable")})
    out.mkdir()
    proof = out / "Rosters.lean"
    proof.write_text("\n".join(lines) + "\n")
    write(out / "report.json", dict(archive=SUMMARY, predictions=PIN, proof=digest(proof), evidence=evidence))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
