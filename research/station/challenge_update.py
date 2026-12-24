"""Measure how the next pinned archive hour affects the frozen 75-file case set."""

import json
import sys
from collections import Counter
from pathlib import Path

from .challenge_archive import extract
from .challenge_limits import PANEL, certificate, classify
from .challenge_policy import SUMMARY, versions
from .falsify_cert import bits, packet, quartet
from .falsify_proof import checked, vector
from .falsify_reconstruct import write
from .falsify_recovery import verified_bytes

FILE = "historical/2026101419.bufr"
PIN = "09eaa2b6beee868d356a8bbe889e15ebd0106f346848da586d3f39e319b52470"


def run(world: Path, tables: Path, archive: Path, policy: Path, out: Path) -> None:
    meta = checked(archive / "summary.json", SUMMARY)
    old = list(map(json.loads, verified_bytes(archive / "frames.jsonl", meta["sha"]["frames.jsonl"]).splitlines()))
    panel = checked(policy / "21.json", PANEL)
    ledger = json.loads((world / "inputs/.sigma-collect.json").read_bytes())
    if ledger["files"][FILE]["sha256"] != PIN:
        raise ValueError("supplementary receipt")
    out.mkdir()
    extract(world, {FILE: PIN}, ledger, tables, out)
    files = list(map(json.loads, (out / "frames.jsonl").read_text().splitlines()))
    frames = {f["sha"]: f for f in old + files if f["status"] == "match"}
    merged = versions(list(frames.values()))
    counts: Counter[str] = Counter()
    changed = []
    updated = []
    for r in panel:
        if r["status"] != "complete":
            continue
        new = merged[r["stamp"], r["sid"]]
        if not r["versions"].items() <= new.items():
            raise ValueError("original version lost")
        if any(not v["source"] for v in new.values()):
            raise ValueError("anonymous donor")
        updated.append(dict(r, versions=new))
        before, after = classify(r), classify(updated[-1])
        counts[before + "/" + after] += 1
        if before != after:
            changed.append([r["stamp"], r["sid"], before, after])
    certificate(updated, out / "Limits.lean")
    stamp = "202610141800"
    (row,) = [r for r in panel if r["stamp"] == stamp and r["sid"] == 86971]
    addr = merged[stamp, 86971]["CCC"]
    frame = frames[addr["sha"]]
    if frame["file"] != FILE or addr["occurrence"] != 1 or addr["flat"] != row["obs"]:
        raise ValueError("correction evidence")
    i, j = addr["pos"], addr["origin"]
    msg = packet(world, frame)
    a, b = [bits(msg, frame["bit_offsets"][k]["sid"], 17) for k in (i, j)]
    proof = (
        "import DecisionEvidence\nopen Source412Evidence SigmaIndependent\n"
        f"-- {frame['header']} {frame['sha']}\n"
        f"example : station {a} 86971 = true ∧ station {b} {addr['source']} = true ∧ "
        f"{i} = 2 * {j} ∧ {quartet(world, frame, j)} = {vector(row['obs'])} := by decide +kernel\n"
    )
    (out / "Update.lean").write_text(proof)
    write(out / "update.json", dict(snapshot=SUMMARY, extra=PIN, panel=PANEL, transitions=counts, changed=changed, target=addr))
    print(counts, addr)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
