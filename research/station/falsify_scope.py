"""Audit necessary component availability even when subset pairing is unknown."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import eccodes as ec

from .falsify import digest, frozen_manifest, frozen_report
from .falsify_bufr import FIELDS
from .falsify_cert import verified_rows
from .falsify_reconstruct import GAPS, write

LEDGER = "cae49e7d6c24e1acf46e22c52d8dee92349721f28fe33e2feab0017b6bed032b"


def components(sid, stamp):
    return (*divmod(sid, 1000), int(stamp[:4]), *(int(stamp[j : j + 2]) for j in (4, 6, 8, 10)))


def possible(values, key):
    """No alignment or rank assumed. Even unrelated subsets may supply components."""
    return all(v in col for v, col in zip(key, values, strict=True))


def screen(msg, targets):
    h = ec.codes_new_from_message(msg)
    try:
        ec.codes_set(h, "unpack", 1)
        n = ec.codes_get(h, "numberOfSubsets")
        cols = []
        for key in FIELDS:
            arr = ec.codes_get_array(h, key) if ec.codes_is_defined(h, key) else []
            cols.append(set(map(int, arr)))
        available = [s for s in (86695, 86971) if possible(cols[:2], divmod(s, 1000))]
        gaps = [t for t in GAPS if possible(cols, components(86971, t))]
        potential = []
        for block in cols[0] & targets.keys():
            for sid, stamp, key in targets[block]:
                if possible(cols, key):
                    potential.append((sid, stamp))
        return dict(
            n=n,
            br_ids=available,
            br_times=gaps,
            potential=potential,
            absent=[key for key, v in zip(FIELDS, cols, strict=True) if not v],
            blocks=sorted(v for v in cols[0] if 0 <= v < 100),
            numbers=sorted(v for v in cols[1] if 0 <= v < 1000),
        )
    finally:
        ec.codes_release(h)


def run(root, ledger, census, out):
    if digest(ledger) != LEDGER:
        raise ValueError("residual message inventory")
    targets = {}
    for r in verified_rows(census, frozen_report(census), "21"):
        key = components(r["sid"], r["stamp"])
        targets.setdefault(key[0], []).append((r["sid"], r["stamp"], key))
    manifest = frozen_manifest(root)
    counts = Counter()
    signatures = Counter()
    out.mkdir()
    prev = None
    with ledger.open() as source, (out / "scope.jsonl").open("x") as log:
        for line in source:
            x = json.loads(line)
            if x["file"] != prev:
                prev = x["file"]
                data = (root / "inputs" / prev).read_bytes()
                if hashlib.sha256(data).hexdigest() != manifest[prev]:
                    raise ValueError("container digest")
            j = x["offset"]
            msg = data[j : j + int.from_bytes(data[j + 4 : j + 7], "big")]
            if hashlib.sha256(msg).hexdigest() != x["sha"]:
                raise ValueError("message digest")
            result = screen(msg, targets)
            signatures[tuple(result["blocks"]), tuple(result["numbers"])] += 1
            counts["messages"] += 1
            counts["subsets"] += result["n"]
            counts["absent_identity_descriptor"] += bool(set(result["absent"]) & set(FIELDS[:2]))
            for k in ("br_ids", "br_times", "potential"):
                counts[k] += bool(result[k])
            print(json.dumps(dict(sha=x["sha"], header=x["header"], **result)), file=log)
    proof = out / "Scope.lean"
    with proof.open("x") as stream:
        print("import CorrectionEvidence\nopen CorrectionEvidence\nset_option maxRecDepth 8192", file=stream)
        for (blocks, numbers), freq in sorted(signatures.items()):
            print(f"-- multiplicity {freq}", file=stream)
            print(f"example : excludesBrazil {list(blocks)} {list(numbers)} = true := by decide +kernel", file=stream)
    counts["identity_signatures"] = len(signatures)
    write(
        out / "summary.json",
        dict(counts=counts, ledger=LEDGER, proof=digest(proof), version=ec.codes_get_api_version(), evidence=digest(out / "scope.jsonl")),
    )
    print(counts)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
