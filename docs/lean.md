# Lean recheck of the aggregate quantity claim

TitanSkies Layer B (`ingest/fire/verification.py`) decides, for one quantity in one
file, whether the reported count/minimum/mean/maximum statistics can agree with the
decoded pixel intervals under the `fire-interpretation-v2` tolerance and clipping
model. Z3 remains the production solver. The small Lean executable in `lean/` is an
independent recheck of the *aggregate relaxation* of that claim: it recomputes the
same interval-feasibility verdict with plain integer arithmetic, so a bug in the Z3
encoding or in the Python reduction would show up as a disagreement in the
differential tests.

## What it decides

For a single quantity, given pixel intervals and claimed minimum/maximum/mean bands
(reported value ± tolerance), the checker decides whether there exist a true minimum,
a true maximum and a true sum such that:

- every pixel interval clipped to the claimed [minimum, maximum] bands is non-empty
  (an empty clip is infeasible), and some clipped pixel intersects the claimed
  minimum band and some clipped pixel intersects the claimed maximum band when those
  statistics are claimed;
- the true minimum lies in [smallest interval low, smallest interval high] intersected
  with the claimed minimum band, and symmetrically for the true maximum;
- minimum ≤ maximum;
- the true sum lies in the clipped sum interval and in the claimed mean band times
  the pixel count;
- for a single pixel, minimum = maximum = sum.

These are exactly the constraints `check_quantity_consistency` asserts in its
aggregate reduction (the path taken when the witness-pair count exceeds the cap;
`max_witness_pairs=0` forces it). An empty population with no claimed statistics is
feasible; an empty population with a claimed statistic is infeasible; a non-empty
population with no checked statistics is `UNKNOWN`, mirroring the Python checker.

## What it does not prove

- **Aggregate, not exact per-pixel.** When the witness-pair cap is not exceeded, the
  Python/Z3 path uses the exact witness-pair reduction (and the per-pixel reference
  encoding `explicit_consistency_sat` is test-only). The aggregate relaxation drops
  the witness-pair sum union: aggregate `SAT` does not imply exact per-pixel `SAT`,
  while aggregate `UNSAT` does imply exact `UNSAT` (every exact solution satisfies
  the relaxed constraints). Differential tests therefore compare the Lean verdict
  against Python with `max_witness_pairs=0`.
- **No unbounded induction.** The checker decides one concrete, finite claim per
  input line. It does not prove anything about the reducer over unbounded sequences,
  about NOAA's software, or about whether a real-world fire occurred. See
  [FIRE_VERIFICATION.md](FIRE_VERIFICATION.md) Limitations.
- **Same tolerances in, same tolerances out.** Rounding/clipping bands are computed
  by the Python bridge/decoders, not re-derived in Lean. The Lean side only checks
  that the scaled-integer bands are jointly feasible.

## Stdin format

One query per line; the executable loops until EOF and prints one verdict per line
(`SAT`, `UNSAT`, `UNKNOWN`, or `error`):

```
FIRE1 <n> <hasMin 0/1> <hasMax 0/1> <hasMean 0/1> <lo1 hi1 ... lon hin> <minValue minTolerance maxValue maxTolerance meanValue meanTolerance>
```

All numbers are scaled integers. The Python bridge (`ingest/fire/lean.py`) multiplies
every interval bound, reported statistic and tolerance by their common denominator
(the least common multiple of the `Fraction` denominators), which is exact because
Lean `Int` is arbitrary precision; scaling every quantity by the same positive factor
preserves every comparison, and the mean band scales as `(mean ± tolerance) × n`.
Absent statistics are sent as `0 0` with their `has*` flag `0` and are ignored.

Example (one pixel in [65, 66], all statistics claimed at 65 ± 1, scale 1):

```
$ printf 'FIRE1 1 1 1 1 65 66 65 1 65 1 65 1\n' | lean/.lake/build/bin/titanskies_lean
SAT
```

## Building and running

The toolchain is pinned in `lean/lean-toolchain` (`leanprover/lean4:v4.35.0`); with
[elan](https://github.com/leanprover/elan) installed, `lake build` resolves it
automatically:

```sh
make lean-build   # cd lean && lake build titanskies_lean
make lean-test    # build, then run tests/python/fire/test_lean.py
```

`make verify` builds the checker and runs the differential tests. A missing binary
fails `test_lean.py` (it never skips); the pre-existing skip for the real NOAA
regression file (`TITANSKIES_FIRE_REGRESSION_FILE`) is unrelated and remains.
`lean/setup.sh` installs the same pinned, checksum-verified release tarball outside
the repository for environments without elan.

GitHub CI installs Lean only where the full suite runs. The routine PR/push
`checks` job in `.github/workflows/ci.yml` runs with `lean: false` (and
`MINIMAL_CI`) and executes only a fixed subset of the Python tests, which excludes
`test_lean.py`, so it neither installs Lean nor needs the binary. The full-suite
jobs — `independent-checks` for high-risk PRs, the Heavy `web` and `verify-mac`
jobs, the Release `checks` job, and a manually dispatched CI `checks` run — pass
`lean: "true"` to `.github/actions/setup`, which installs the pinned toolchain via
`lean/setup.sh` and builds the checker with `make lean-build` before their
full-suite runs (`scripts/verify-checks`, directly or via `verify_release.sh`,
which includes `test_lean.py`). Locally, `make verify`
(or `make lean-build`) builds the checker first, so a missing binary fails
`test_lean.py` rather than skipping; that failure mode now applies only to a
full-suite run that has not built the checker, not to CI jobs that enable Lean.
This split is stated here and in [study.md](study.md) rather than hidden.
