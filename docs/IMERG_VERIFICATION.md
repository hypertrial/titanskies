# IMERG Verification: Guarantees, Model, and Limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions for IMERG. It is the contract for interpreting every IMERG result.

**The Single Question.** Can the daily and monthly accumulations published in IMERG Final Run V07 granules mathematically agree with the half-hourly and daily values published alongside them in the same product family? This study is scoped to IMERG Final Run V07 (`GPM_3IMERGHH`, `GPM_3IMERGDF`, `GPM_3IMERGM`) under the versioned `imerg-v07-v1` interpretation in [`shared/imerg-contract-v1.json`](../shared/imerg-contract-v1.json).

**Not a Rainfall Accuracy Claim.** TitanSkies is not an alert, forecasting, or ground-truth service, and no result here should be read as one. Agreement is between the provider's own granules under the stated allowances; it does not establish rainfall accuracy, and a contradiction does not establish that observed rain did or did not fall.

**Public/Local Boundary.** The public confirmation surface for this product is `ingest/imerg/`, `shared/imerg-contract-v1.json`, `shared/product-contract-v1.json`, `tests/python/imerg/`, `lean/ImergMain.lean`, and this document. Everything under `docs/research/` and `research/pilot/` is local-only exploratory material: the pilot's float diagnostics there never enter the promoted checker.

**Contract Content Hash and Lean Recheck.** Every evidence record (`validator.contractContentSha256`) carries a SHA-256 over the canonical sorted-key JSON of the contract content, computed in `load_contract` (`ingest/imerg/contract.py`), alongside the contract, interpretation, and rule-set versions and the validator git revision. The Lean checker in [`lean/ImergMain.lean`](../lean/ImergMain.lean) independently re-decides the same concrete scaled-integer claims from the documented stdin formats built by `ingest/imerg/lean.py`; a missing binary fails the differential tests, never skips them.

## The Daily Claim

For each grid cell, let `S` be the exact sum of the 48 half-hourly `precipitationCal` values for the same day and grid, each converted exactly from float32 (`Fraction(float(np.float32(x)))` is exact). Let `D` be the published daily accumulation, converted exactly the same way. The cell is feasible if and only if `S` lies in the closed float32 rounding interval of `D`, `[nextafter(D, -inf), nextafter(D, +inf)]`, computed in float32 and converted exactly (`float32_interval` in `ingest/imerg/checker.py`).

Any missing or nonfinite half-hour makes the cell unavailable, never zero-filled. Negative half-hourly or daily values are likewise unavailable, mirroring the pilot's valid mask (finite and non-negative); they are counted, not silently dropped. The aggregate result reports feasible, infeasible, and unavailable counts plus the first counterexample cell with its exact values.

## The Monthly Claim Is Interval-Only

Monthly accumulations are gauge-calibration adjusted, so the monthly claim is feasibility inside the documented calibration ratio bounds, never exact equality. With `M` the published monthly value, the claim is feasible if and only if there exists a ratio `r` in `[1/5, 3]` (the contract `calibrationRatioBounds`, stated as string fractions) such that `M` lies within the float32 rounding interval of `r * (sum of published daily values)`. The zero edge is included: when the daily sum is zero, the claim is feasible if and only if `M` rounds to zero.

## Exact Arithmetic and the Pilot

The pilot (`research/pilot/imerg.py`) integrated half-hourly rates over 0.5-hour steps, compared daily totals under mm/hr and mm/day unit factors, and reported float residuals as exploratory diagnostics, including a monthly diagnostic that allowed calibration ratios of 0.2 to 3. None of that float arithmetic carries over. The promoted checker compares exact `Fraction` sums against closed float32 rounding intervals only, and the monthly side claims interval feasibility only.

## Z3 Encodings and Lean Recheck

Z3 re-solves the two concrete claims with exact rational arithmetic (`ingest.verification.core.z3_real`): the first infeasible daily cell (`sum == S` inside `D`'s interval) and the month sum (a ratio variable bounded by `[1/5, 3]` with `r * sumDaily` inside `M`'s interval). Both encodings export standalone SMT-LIB, like the fire checker, and are carried on the sealed evidence records.

The Lean checker decides the same claims from scaled integers:

- Daily: `IMERG1 <scale> <lo> <hi> <n> <x1> ... <xn>` — `SAT` if and only if `lo <= sum(x) <= hi` (scaled).
- Monthly: `IMONTH1 <scale> <sumDailyScaled> <lo> <hi>` — `SAT` if and only if the scaled achievable interval `[sum/5, 3*sum]` intersects `[lo, hi]`, decided without division as `lo <= 3*sum` and `sum <= 5*hi`.

`UNKNOWN` is returned for a daily line with no values; `error` is returned for malformed lines (unknown prefix, wrong token count, non-integer token, non-positive scale, `lo > hi`, a negative scaled daily sum, or a value count differing from `n`). Unavailable cells are never sent to Lean: the Python bridge raises instead of zero-filling.

## Evidence Records and Replay

Each infeasible daily grid and each non-feasible monthly claim has a sealed JSON record (`kind: "imerg-evidence"`) with the source identification supplied by the caller, its SHA-256 when known, the rule and policy versions, the validator revision, the exact values and interval endpoints as fraction strings, the aggregate counts, the exported SMT-LIB, and an explanation. The record's digest covers canonical JSON without the digest field (`seal_record`); `verify_seal` recomputes it. The digest detects changes but cannot authenticate the source.

## Reading the Files

The reader (`ingest/imerg/reader.py`) reads `Grid/precipitationCal` with netCDF4, returning exact `Fraction` rows (`None` for fill, masked, nonfinite, or negative values, with missing and negative counts). It mirrors the pilot essentials: the embedded CF time must be present, a single finite non-fill value with a standard, Gregorian, or proleptic Gregorian calendar; precipitation units, when present, must be among the pilot's recognised forms; latitude and longitude, when present, must appear together. Matching the decoded embedded time against the named granule interval remains the caller's check, as in the pilot.

Embedded CF times must fall inside the named granule intervals before any accumulation comparison is meaningful, and matching versions and grids are prerequisites, not results. A cell with incomplete half-hourly coverage contributes an unavailable count, never a partial sum.

## Real-Data Audit Status

A large-sample audit is scripted ([`scripts/audit_imerg.py`](../scripts/audit_imerg.py): six sampled days in 2025 with all 48 half-hourly granules plus the daily granule, and September 2025 daily granules against the monthly granule, each decided on a fixed spatial stride) but has not yet run. GES DISC downloads currently return `EULA Acceptance Failure` for the operator's Earthdata token until the GES DISC application EULA is accepted at Earthdata URS. A CMR inventory confirms Final v07 half-hourly, daily, and monthly granules exist through September 2025 (2026 Final granules are not yet published). No real-data IMERG numbers are claimed yet; the synthetic demonstrations remain the only executed real-claim evidence for this product.

## Limitations

- Agreement is internal to the provider's own granules under the stated allowances. Consistency does not establish rainfall accuracy, and a contradiction does not establish a provider root cause.
- The daily interval is the closed float32 neighbour interval stated in the contract; it is an allowance model, not a reconstruction of the provider's internal accumulation code.
- The monthly claim is interval feasibility under calibration ratios in `[1/5, 3]` only. Monthly exact equality is never claimed, and a feasible monthly result does not identify the calibration ratio actually applied.
- Lean decides one concrete scaled-integer claim per line. It does not prove anything about unbounded sequences, NASA software, or rainfall in the world.
- Solver timeouts surface as `TIMEOUT` or `UNKNOWN`, never coerced to a verdict. A missing Lean binary fails the test suite by design until the executable is built.
