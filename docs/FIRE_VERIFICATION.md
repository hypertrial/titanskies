# Fire verification: guarantees, model, and limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions. It is the contract for interpreting every badge in the dashboard.

## The two layers are different kinds of claim

**Layer A — algorithm verification (proofs about our code).** The minimum reducer used to recompute statistics is specified as a pure state machine in `ingest/fire/reducer.py`. `scripts/fire.py prove` poses six obligations to Z3 as negated universally quantified lemmas (negation UNSAT = proved): (P1) empty input yields no measurement, (P2) rejected/absent inputs leave state unchanged, (P3) the first accepted measurement initializes the minimum, (P4) the minimum belongs to the accepted measurements, (P5) the minimum is ≤ every accepted measurement, (P6) all-positive accepted inputs imply a positive minimum. P4–P6 are encoded over bounded sequences (length ≤ 3, universally quantified) and complemented by exhaustive finite-domain checking in Python. The Z3 step encoding mirrors `reducer.py` and is equivalence-tested against the shipped `reduce_step` over an exhaustive finite domain; P1 uses `reducer.py`'s shared initial-state constants, so changing the reducer's initialization changes the proof obligation. The zero-initialized broken reducer is run through the same obligations as a negative control and must produce SAT counterexamples for P1/P4/P6. A proof here says something about *our reducer*, nothing about NOAA's software.

**Layer B — observation consistency (contradiction search in data).** For each actual file, decoded pixels become exact rational intervals and the reported statistics become claims about those intervals. Z3 decides satisfiability: SAT = compatible under the stated assumptions, UNSAT = contradictory under the stated assumptions. This layer never proves anything about NOAA's internal implementation or root cause, and consistency never establishes that a real-world fire occurred.

UNKNOWN, TIMEOUT, and solver ERROR are first-class outcomes, never coerced to SAT or UNSAT.

## Exact arithmetic and tolerance model (`fire-interpretation-v1`)

- Raw packed values are read before scaling (`set_auto_maskandscale(False)`); `scale_factor`/`add_offset` are applied as exact `Fraction`s from the file's float32 attributes.
- Packed pixel interval: decoded ± half the packing quantum. Float32 pixel interval: decoded ± half a float32 ulp.
- Reported-statistic tolerance (shared by the deterministic validator and Layer B): pixel half-quantum/half-ulp + half-ulp of the reported value + half-ulp of the recomputed value; for means, plus the worst-case float32 sequential-summation bound `ulp32(sum)/2`.
- Eligibility (confirmed against the files' own `cell_methods` metadata and NOAA ABI documentation): fire classes are Mask 10–15 and 30–35. Temperature/Area statistics use DQF 0 with Mask 10/30. Power uses DQF 0 with Mask 10, 13, 14, 30, 33, 34. The Power population additionally carries NOAA's "adjacent region has sufficient non-fire clear pixels" condition in its metadata, which TitanSkies cannot recompute from this file alone; it is recorded as an assumption, not verified.
- Missing (`_FillValue`), invalid (outside declared `valid_range`), valid packed zero, clipped (at `valid_range` bound), saturated-mask, and qualified values are distinguished throughout. Only present values enter recomputation.

## Layer B reduction (why we never encode millions of pixels)

For a quantity with pixel intervals and claimed statistics, TitanSkies:

1. Clips every pixel interval to the claimed [minimum, maximum] bands — an empty clip is UNSAT.
2. Requires a witness pixel attaining the claimed minimum band and one attaining the maximum band.
3. Computes the exact achievable-sum set as the union, over witness pairs, of per-pair achievable sum intervals (each pair fixes its two witnesses into their bands and leaves the rest free in their clipped intervals). The claimed mean is consistent iff its band intersects this union.

This encoding is exact: for any fixed witness pair the achievable sum set is a single interval (continuous box), and every satisfying assignment has some witness pair, so the union over pairs is precisely the achievable set. The exported SMT-LIB contains aggregate variables (`true_minimum`, `true_maximum`, `true_sum`), band constraints, and the pair disjunction over the sum. If witness-pair enumeration would exceed the contract cap, the solver falls back to a labelled aggregate relaxation: UNSAT remains sound (a relaxation of an unsatisfiable exact problem is unsatisfiable), while SAT is reported as compatible *under the aggregate relaxation* with `reduction: "aggregate"` in the evidence. Property-based tests compare the reduced encoding against an explicit per-pixel Z3 encoding on randomized small cases (`tests/python/fire/test_verification.py`).

Empty populations: no eligible pixels plus any reported statistic is UNSAT; no eligible pixels and no reported statistics is vacuously SAT (reported as compatible with an empty population, never as evidence of fire).

## Mandatory regression (derived, never hard-coded)

File `OR_ABI-L2-FDCC-M6_G19_s20261450936183_...nc`, SHA-256 `63b8c63e…b01`. The pipeline derives: one eligible pixel (row 1204, col 421, Mask 30, DQF 0; lat/lon via the GOES fixed-grid ellipsoid intersection) with Temperature 649.302607 K vs reported mean/maximum 649.324585 K (diff 0.022 K < quantum/2 0.0275 K) and reported minimum 0 K; Area 7658.8 m² vs reported 7628.96 m² and minimum 0 m²; Power 65.222672 MW vs reported 65.222672 MW and minimum 0 MW. Layer B therefore returns SAT for pixel+mean+maximum, UNSAT when the minimum is added, and SAT again for the synthetic control replacing the minimum with the mean — for each quantity. Reproduce with:

```sh
scripts/run_python.sh scripts/fire.py fetch --regression
scripts/run_python.sh scripts/fire.py audit .cache/fire/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc --out /tmp/fire-audit
scripts/run_python.sh scripts/fire.py replay /tmp/fire-audit/evidence/evidence-*.json   # verification records
```

## Evidence records and replay

Every validation failure and every non-SAT verification result produces a sealed record (`ingest/fire/evidence.py`): source URL/SHA-256, satellite/product, scan timestamps, rule ID and versions, validator Git revision, raw and decoded values with units, pixel coordinates with Mask/DQF, reported and recomputed statistics, assumptions/tolerances/aggregates, the SMT-LIB constraint (verification) or rule expression (validation), solver name/version/result, a human explanation, and `digest` = SHA-256 of canonical JSON (sorted keys, compact separators, fractions as `num/den`). Replay verifies the digest (tamper-evident against alteration of a record) and re-solves the embedded SMT-LIB — integrity and self-consistency of the record. The digest is unkeyed, so replay does not by itself prove a record's provenance; to re-derive a finding from source, fetch the file by its recorded SHA-256 and re-audit it, then compare digests.

## Historical benchmark

`scripts/fire.py backfill --start … --end … [--max-scans N]` audits a bounded, resumable range (JSONL checkpoint; nothing is published) and reports, per quantity, how many scans with positive decoded minima reported a zero (or −9, for Area) minimum. The May 25–31, 2026 reference from the earlier investigation (2,016 scans; Temperature 1,904/1,904 zero, Power 1,947/1,947 zero, Area 1,858 zero + 46 at −9) is embedded **only** as `historicalReference` in the report for comparison — never in audit logic. Differences should be investigated via source hashes, extraction policy versions, and archive revisions, not assumed away. A full week is ~2,016 small files (~0.5 MB each); run it deliberately, e.g. overnight, with `--max-scans` for subsets. Default CI never runs it.

Validated locally during development: May 25, 09:00–11:00 UTC (36 scans) reproduced Temperature 35/35, Power 36/36, Area 35/35 reported-zero minima among positive-decoded-minimum scans.

## Limitations

- Interpretation policy v1 is an explicit, versioned assumption set. If NOAA documentation or file metadata changes the eligible populations, bump the policy version; old evidence remains interpretable under its recorded version.
- Tolerances bound packing and float32 rounding/summation only. They do not model NOAA's internal geolocation, background estimation, or adjacent-region test (see Power caveat above).
- Layer A bounded-sequence proofs cover sequences up to the stated length universally; the inductive one-step lemmas cover the step properties for arbitrary states. Together with exhaustive finite-domain checks they are strong evidence, but they are not a mechanized induction over unbounded sequences in a proof assistant.
- S3 listings are eventually consistent; late/revised objects are handled by creation-time ordering and re-audit on new keys, but a scan may briefly appear unavailable before its object lands.
- Solver timeouts (default 30 s/quantity from the contract) surface as TIMEOUT, never as a verdict.
