"""Outcome-blind upper bounds on how many joint scores can ever differ."""

import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from .falsify import digest
from .falsify_joint import CORE, MODELS
from .falsify_proof import checked, vector
from .falsify_reconstruct import write


def contrast(rows):
    groups = defaultdict(dict)
    blocked = set()
    for r in rows:
        key = r["stamp"], r["sid"]
        if r["variable"] in groups[key]:
            raise ValueError("duplicate key")
        groups[key][r["variable"]] = r["variants"]
        if r.get("singleton_overlap"):
            blocked.add(key)
    counts = Counter()
    vectors = []
    for (t, sid), fields in sorted(groups.items()):
        if (t, sid) in blocked:
            counts["singleton"] += 1
        elif any(k not in fields or len(fields[k]) != 1 for k in CORE):
            counts["incomplete_or_conflict"] += 1
        else:
            values = [tuple(fields[k][0][j] for k in CORE) for j in (2, 3, 4)]
            counts["paired"] += 1
            for name, v in zip(MODELS[1:], values[1:], strict=True):
                counts[name] += values[0] != v
            vectors.append(dict(stamp=t, sid=sid, values=values))
    return counts, vectors


def certificate(vectors, counts, path):
    lines = [
        "import CorrectionEvidence",
        "open CorrectionEvidence CorrectionEvidence.Pilot",
        "set_option maxRecDepth 8192",
        "set_option maxHeartbeats 8000000",
    ]
    for j, name in enumerate(MODELS[1:], 1):
        pairs = []
        for r in vectors:
            a, b = r["values"][0], r["values"][j]
            if any(type(n) is not int and n is not None for n in a + b):
                raise ValueError("noninteger measurement")
            pairs.append(f"({int(r['stamp'])},{int(r['sid'])},{vector(a)},{vector(b)})")
        lines.append(f"def pairs{j} : List Pair := [\n" + ",\n".join(pairs) + "]")
        lines.append(
            f"example (score : Nat → Nat → Vector4 → Bool) : "
            f"(pairs{j}.filter (separates score)).length ≤ {counts[name]} := by\n"
            f"  exact Nat.le_trans (upper pairs{j} score) (by decide +kernel)"
        )
    with path.open("x") as stream:
        stream.write("\n".join(lines) + "\n")


def run(folder, expected, out, proof=None):
    manifest = checked(folder / "commitment.json", expected)
    forecast = checked(folder / "forecast.json", manifest["forecast_sha256"])
    if forecast["format"] != "source412-joint-pilot-v1" or forecast["source_sha256"] != manifest["ordered_sha256"]:
        raise ValueError("source binding")
    if any(
        digest(Path(__file__).with_name(k)) != manifest["code_sha256"][k]
        for k in ("trace_compare.py", "sigma_blind.py", "falsify_joint.py")
    ):
        raise ValueError("scoring dependencies")
    counts, vectors = contrast(forecast["rows"])
    weeks = sorted({datetime.strptime(r["stamp"], "%Y%m%d%H%M").isocalendar()[:2] for r in vectors})
    stats = dict(
        counts=counts,
        weeks=weeks,
        stations=len({r["sid"] for r in vectors}),
        raw_header_families=len(manifest["verified_header_families"]),
        manifest=expected,
        confirmatory_credit=False,
        paired=vectors,
    )
    if proof is not None:
        certificate(vectors, counts, proof)
        stats["proof"] = digest(proof)
    write(out, stats)
    print(counts, weeks, stats["stations"])


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), *map(Path, sys.argv[4:]))
