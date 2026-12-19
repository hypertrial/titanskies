# TitanSkies public study

## Question

Can the statistics published in a satellite observation file mathematically agree
with the measurements contained in that same file? The public study is scoped to
GOES-19 `ABI-L2-FDCC` files under the versioned `fire-interpretation-v2` policy in
`shared/fire-contract-v1.json`. Consistency is not ground truth: a compatible file
does not prove a real-world fire occurred, and a contradiction does not prove one
did not. TitanSkies is not an alert or emergency service.

## Frozen protocol

The protocol is frozen by versioned artifacts, not by prose: `fire-interpretation-v2`
(`shared/fire-contract-v1.json`, policy version 2, validation `ruleSetVersion` 2),
the contract content hash recorded on every evidence record (below), and the
SHA-256-pinned regression file in the contract (`63b8c63e…b01`).

Confirmation for the public study is **sealed evidence replay plus the SHA-pinned
regression**: replay the recorded evidence (digest check plus SMT-LIB re-solve) and
re-audit the pinned NOAA file, whose single eligible pixel must reproduce
temperature/area compatible and power contradictory solely because of the reported
0 MW minimum. It is explicitly **not a holdout cohort**: there is no discovery/
confirmation split of scans, and no scan used to develop the checks is reserved as
confirmation. Local research under `docs/research/` is never public confirmation.

Evidence records carry the contract version, interpretation id/version, rule-set
version, validator git revision, contract content SHA-256
(`validator.contractContentSha256`: SHA-256 over the canonical sorted-key JSON of
`shared/fire-contract-v1.json`, computed in `load_contract`), and the source file
SHA-256, so a replayed record pins the exact policy bytes it was produced under.

## Exact arithmetic

All pixel decoding, statistics, tolerances and solver inputs use exact `Fraction`
rational arithmetic (`ingest/fire/decoder.py`, `observations.py`, `validation.py`,
`verification.py`, `policies.py`). Float32 attributes and packing scale/offset are
converted to exact rationals; no floating-point rounding enters a verdict. The Lean
bridge preserves this by scaling rationals by their common denominator into
arbitrary-precision integers.

## Independent solver

Layer A (reducer properties P1–P6, including a deliberately broken negative control)
and Layer B (per-quantity observation consistency) are posed to Z3
(`scripts/fire.py prove`; `solver: z3` in the contract). `SAT` means compatible
under the stated assumptions and `UNSAT` contradictory; `UNKNOWN`, `TIMEOUT` and
solver `ERROR` are inconclusive outcomes, never coerced.

Honest caveat: replay re-solves the recorded SMT-LIB with the **same Z3**, so replay
is a sealed-evidence integrity check, not an independent-solver confirmation. The
exact per-pixel reference encoding (`explicit_consistency_sat`) is **test-only** and
is not used in production or in evidence records.

## Lean recheck

`lean/` contains a minimal Lean 4.35.0 executable (pinned toolchain, mirroring the
`epa-verification`/`clinicaltrials-verification` pattern in the Hypertrial standards
family) that decides the aggregate-relaxation feasibility claim for one quantity:
clipping, minimum/maximum witness existence, extremum and sum intervals, the mean
band times the count, and the single-pixel equality. The Python bridge
(`ingest/fire/lean.py`) builds the documented scaled-integer `FIRE1` stdin line from
exact `Fraction`s (see [lean.md](lean.md) for the format); `test_lean.py` compares
Lean verdicts with the Python aggregate checker (`max_witness_pairs=0`) on feasible,
infeasible and boundary synthetic quantities, and fails — never skips — when the
binary is missing. `make verify` builds the checker and runs those tests.

The Lean checker decides only the aggregate relaxation: its `SAT` does not imply
exact per-pixel feasibility, whereas its `UNSAT` does imply the exact claim is
infeasible. It proves nothing about unbounded sequences (no mechanised induction),
NOAA's internal software, or real-world fires. GitHub CI installs Lean where the
full suite runs — `lean: "true"` via `.github/actions/setup` (pinned
`lean/setup.sh` + `make lean-build`) in the high-risk `independent-checks`,
Heavy `web`/`verify-mac`, Release `checks`, and manually dispatched CI jobs,
which run `test_lean.py` via `scripts/verify-checks` (directly or via
`verify_release.sh`); the routine PR/push `checks` job runs `lean: false` with
the `MINIMAL_CI` subset excluding `test_lean.py` (see [lean.md](lean.md)).
Locally `make verify` builds the checker first.

## Limits

- A contradiction is a mathematical inconsistency inside one file. It is not a
  cause, not a NOAA root-cause finding, and not evidence about any real-world fire;
  consistency likewise does not establish that a fire occurred.
- TitanSkies is not an alert, forecasting, smoke or emergency service.
- Intervals and tolerances model packing, clipping and float32 rounding/summation.
  They do not model NOAA's internal geolocation, background estimation, or the
  adjacent-region clear-pixel test for the power population (recorded as an
  assumption).
- Layer A proofs are bounded-sequence (length ≤ 3) plus one-step lemmas and
  exhaustive finite-domain checks — strong evidence, not a proof-assistant induction
  over unbounded sequences.
- Solver timeouts (default 30 s/quantity) are inconclusive, never verdicts.

## Replay

Evidence records are sealed JSON with a SHA-256 digest over canonical JSON
(digest excluded), and arithmetic findings carry replayable SMT-LIB. Offline replay
(`scripts/fire.py replay <record>`, `ingest/fire/cli.py`) re-checks the digest and
re-solves the query with Z3; `SAT`/`UNSAT` must reproduce exactly, while recorded
inconclusive outcomes assert no logical claim. `make verify` replays the committed
synthetic demo evidence under `public/demo/fire/`. The real-file regression is
SHA-pinned in the contract; its test skips unless `TITANSKIES_FIRE_REGRESSION_FILE`
points at the downloaded NOAA file — that skip is specific to the real file. As
noted above, replay uses the same Z3 that produced the record.

## Boundary

The public confirmation surface is exactly: `ingest/fire/`, `scripts/fire.py`,
`shared/fire-contract-v1.json` and `shared/fire-contract-v2.json`,
`tests/python/fire/`, `docs/FIRE_VERIFICATION.md`, this study, `docs/lean.md`, and
`public/demo/fire/`. The promoted NASA products add `ingest/verification/`,
`ingest/landsat/`, `ingest/viirs/`, `ingest/imerg/`, `ingest/glm/`,
`ingest/sentinel2/`, their
`shared/*-contract-v1.json` contracts (Landsat's promoted contract is
`shared/landsat-contract-v2.json`: the v1 cloud-cover verdict claim was
retired to a diagnostic in Dec 2026 after the 480-scene audit measured it as
a quantity mismatch — median gap 3.08pp — leaving the QA_RADSAT reserved-bit
discipline as Landsat's sole verdict claim; IMERG's promoted contract is
`shared/imerg-contract-v2.json`, widening only its daily claim by a derived
sequential-float32 accumulation-error bound),
`tests/python/landsat|viirs|imerg|glm|sentinel2|rrqpe/`
(the RRQPE checker under `ingest/rrqpe/` is promoted under contract v2 for
its counts+maximum claim only, after passing a pre-registered withheld audit
of 320 files — see its verification doc),
`scripts/generate_nasa_demo.py`, and synthetic demo evidence under
`public/demo/<product>/` (listed in `public/demo/nasa/manifest.json`); those
demo records are synthetic demonstrations, not live publications. Large
real-data audits (the 90-day GOES-19 confirmation and the December 2026
Landsat/VIIRS samples, run by `scripts/audit_*.py`) keep their raw archives
local-only under the same rule as `docs/research/`: counts and methods are
reported in the verification docs, raw government data is not redistributed.
Everything under `docs/research/` — studies, caches, reports
and live evidence — is local-only: it is excluded from Git, is not imported as
public confirmation, and no research data is committed. The private
`titanskies-vercel` wrapper that builds the hosted dashboard is outside this
repository and outside this study; pushing here does not deploy it.

### Promotion Checklist for NASA Products

A local research product (IMERG, VIIRS fire, Landsat, GLM, Sentinel-2 — see
`docs/research/nasa-promotion.md`) joins the public surface only when all of
these hold:

1. Its claim spec names the published statistic and the pixels it must agree
   with, including every rounding, clipping, or calibration allowance.
2. The claim is decided by exact arithmetic (scaled integers or `Fraction`),
   with the Z3 encoding and an executable Lean checker deciding the same
   concrete claim.
3. Evidence is sealed JSON with source SHA-256, contract content hash, and
   validator revision, replayable offline from stored SMT-LIB.
4. A frozen contract (version plus content hash) names discovery and
   confirmation populations before outcomes are inspected.
5. Synthetic fixtures exercise feasible, infeasible, and boundary cases in
   tests that run under `make verify` with no account and no private data.
6. At least 80 percent of target units were processed, with blocked,
   pending, and quarantined units accounted for separately.
