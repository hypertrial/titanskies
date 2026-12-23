"""One shared precedence choice per pair of payloads. Retain all numeric fields."""

import sys
from collections import Counter, defaultdict
from pathlib import Path

from .falsify import digest
from .falsify_policy import combine
from .falsify_proof import POLICY, checked, vector
from .falsify_reconstruct import write


def compatible(v, pred):
    return all(x is None or x == y for x, y in zip(v, pred, strict=True))


def shared(rows):
    models = [[], [], [], []]
    for r in rows:
        a, b, v = r["original"], r["correction"], r["observed"]
        for votes, pred in zip(models, (a, b, combine(a, b, 0), combine(a, b, 15)), strict=True):
            votes.append(compatible(v, pred))
    return tuple(map(all, models))


def run(policy, out):
    groups = defaultdict(list)
    for r in checked(policy / "21.json", POLICY):
        groups[tuple(r["frames"])].append(r)
    out.mkdir()
    lines = ["import CorrectionEvidence", "open CorrectionEvidence", "set_option maxHeartbeats 8000000", "set_option maxRecDepth 8192"]
    counts = Counter()
    report = []
    for i, (frames, rows) in enumerate(sorted(groups.items())):
        a, b, first, second = shared(rows)
        if not (first or second):
            raise ValueError("inconsistent precedence")
        category = "either" if first and second else "original" if first else "correction"
        counts[category] += 1
        counts["groups"] += 1
        counts["rows"] += len(rows)
        counts["numerical"] += sum(x is not None for r in rows for x in r["observed"])
        counts["no_numeric"] += sum(all(x is None for x in r["observed"]) for r in rows)
        counts["drop_or_override_fails"] += not a and not second
        counts["whole_version_fails"] += not a and not b
        counts["exact_missingness_possible"] += any(
            all(combine(r["original"], r["correction"], m) == r["observed"] for r in rows) for m in (0, 15)
        )
        counts["predicted_numeric_unobserved"] += sum(
            x is None and (y is not None or z is not None)
            for r in rows
            for x, y, z in zip(r["observed"], r["original"], r["correction"], strict=True)
        )
        report.append(dict(frames=frames, header=rows[0]["header"], suffix=rows[0]["suffix"], keys=len(rows), fits=[a, b, first, second]))
        data = ",".join(f"({vector(r['original'])},{vector(r['correction'])},{vector(r['observed'])})" for r in rows)
        k = f"pair{i}"
        lines.append("-- " + " ".join(frames))
        lines.append(f"def {k} : List Versions := [{data}]")
        lines.append(
            f"example : (fits {k} false false, fits {k} true false, fits {k} false true, fits {k} true true) "
            f"= ({str(a).lower()},{str(b).lower()},{str(first).lower()},{str(second).lower()}) := by decide +kernel"
        )
        if not a and not second:
            lines.append(
                f"example : ∀ accept : Bool, fits {k} accept accept = false := "
                f"no_drop_or_override {k} (by decide +kernel) (by decide +kernel)"
            )
    proof = out / "Shared.lean"
    proof.write_text("\n".join(lines) + "\n")
    write(out / "groups.json", dict(stats=counts, groups=report, source=POLICY, proof=digest(proof)))
    print(counts)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
