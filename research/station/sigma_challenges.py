"""Generate Lean statements for the supplied same-group Brazilian discrepancies."""

import json
import sys
from collections import Counter
from pathlib import Path


def generate(cases, destination):
    proofs = ["import Source412Evidence", "open Source412Evidence"]
    counts = Counter()
    seen = set()
    with cases.open() as stream:
        for line in stream:
            case = json.loads(line)
            if case["category"] != "same_violation":
                continue
            stamp = case["stamp"]
            roster = case["roster"]
            j, t, n = (roster[key] for key in ("donor_position", "target_position", "size"))
            if not (
                stamp.isdecimal()
                and len(stamp) == 12
                and stamp not in seen
                and roster["same_group"]
                and all(type(x) is int for x in (j, t, n))
                and 1 <= j <= n
                and 1 <= t <= n
                and j != t
                and t != 2 * j - 1
            ):
                raise ValueError("invalid challenge")
            seen.add(stamp)
            counts[t - (2 * j - 1)] += 1
            proofs.append(f"-- {stamp}")
            if j <= t <= 2 * j - 1:
                proofs.append(f"example : ∃ xs, Primary xs {j} {t} := primary_exists _ _ (by decide) (by decide) (by decide)")
            elif t > 2 * j - 1:
                proofs.append(f"example : ¬ ∃ xs, Primary xs {j} {t} := beyond_primary _ _ (by decide)")
            else:
                proofs.append(f"example : ¬ ∃ xs, Primary xs {j} {t} := by rintro ⟨x,h⟩; have := primary_bounds x _ _ h; omega")
            if n <= 2:
                counts["no_permutation"] += 1
                proofs.append(f"example : ¬ ∃ j t : Nat, 0 < j ∧ t ≤ {n} ∧ t ≠ j ∧ t = 2*j - 1 := excludes_permutation _ (by decide)")
    if not seen:
        raise ValueError("no challenges")
    with destination.open("x") as f:
        print("\n".join(proofs), file=f)
    print(counts)


if __name__ == "__main__":
    generate(*map(Path, sys.argv[1:]))
