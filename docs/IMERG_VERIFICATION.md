# IMERG Verification: Guarantees, Model, and Limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions for IMERG. It is the contract for interpreting every IMERG result.

**The Single Question.** Can the daily and monthly accumulations published in IMERG Final Run V07 granules mathematically agree with the half-hourly and daily values published alongside them in the same product family? This study is scoped to IMERG Final Run V07 (`GPM_3IMERGHH`, `GPM_3IMERGDF`, `GPM_3IMERGM`) under the versioned `imerg-v07-v1` interpretation in [`shared/imerg-contract-v1.json`](../shared/imerg-contract-v1.json).

**Not a Rainfall Accuracy Claim.** TitanSkies is not an alert, forecasting, or ground-truth service, and no result here should be read as one. Agreement is between the provider's own granules under the stated allowances; it does not establish rainfall accuracy, and a contradiction does not establish that observed rain did or did not fall.

**Public/Local Boundary.** The public confirmation surface for this product is `ingest/imerg/`, `shared/imerg-contract-v1.json`, `shared/product-contract-v1.json`, `tests/python/imerg/`, `lean/ImergMain.lean`, and this document. Everything under `docs/research/` and `research/pilot/` is local-only exploratory material: the pilot's float diagnostics there never enter the promoted checker.

**Contract Content Hash and Lean Recheck.** Every evidence record (`validator.contractContentSha256`) carries a SHA-256 over the canonical sorted-key JSON of the contract content, computed in `load_contract` (`ingest/imerg/contract.py`), alongside the contract, interpretation, and rule-set versions and the validator git revision. The Lean checker in [`lean/ImergMain.lean`](../lean/ImergMain.lean) independently re-decides the same concrete scaled-integer claims from the documented stdin formats built by `ingest/imerg/lean.py`; a missing binary fails the differential tests, never skips them.

## The Daily Claim

For each grid cell, let `S` be half the exact sum of the 48 half-hourly precipitation rates for the same day and grid (each rate applies for 0.5 hours, the pilot's accumulation), each converted exactly from float32 (`Fraction(float(np.float32(x)))` is exact). Let `D` be the published daily accumulation, converted exactly the same way. The cell is feasible if and only if `S` lies in the closed float32 rounding interval of `D`, `[nextafter(D, -inf), nextafter(D, +inf)]`, computed in float32 and converted exactly (`float32_interval` in `ingest/imerg/checker.py`).

Any missing or nonfinite half-hour makes the cell unavailable, never zero-filled. Negative half-hourly or daily values are likewise unavailable, mirroring the pilot's valid mask (finite and non-negative); they are counted, not silently dropped. The aggregate result reports feasible, infeasible, and unavailable counts plus the first counterexample cell with its exact values.

## The Monthly Claim Is Interval-Only

Monthly accumulations are gauge-calibration adjusted, so the monthly claim is feasibility inside the documented calibration ratio bounds, never exact equality. With `M` the published monthly accumulation — the monthly file's mean rate (mm/hr) multiplied by the hours in the month (the pilot used ×696 for February 2024) — the claim is feasible if and only if there exists a ratio `r` in `[1/5, 3]` (the contract `calibrationRatioBounds`, stated as string fractions) such that `M` lies within the float32 rounding interval of `r * (sum of published daily accumulations)`. The zero edge is included: when the daily sum is zero, the claim is feasible if and only if `M` rounds to zero.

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

The reader (`ingest/imerg/reader.py`) reads the calibrated precipitation field with netCDF4, returning exact `Fraction` rows (`None` for fill, masked, nonfinite, or negative values, with missing and negative counts). The pilot layout is `Grid/precipitationCal`; the current V07 GES DISC cloud distribution renames the same field to `precipitation` (under `Grid` in half-hourly granules, at the root in daily/monthly granules, with a leading single-time dimension), and the reader accepts both names. It mirrors the pilot essentials: the embedded CF time must be present and a single finite non-fill value, with a standard, Gregorian, proleptic Gregorian, or Julian calendar (the V07 half-hourly files use `julian`; decoded Julian-calendar dates are timestamps for ordering only, never Gregorian times); precipitation units, when present, must be among the pilot's recognised forms; latitude and longitude, when present, must appear together. Matching the decoded embedded time against the named granule interval remains the caller's check, as in the pilot.

Embedded CF times must fall inside the named granule intervals before any accumulation comparison is meaningful, and matching versions and grids are prerequisites, not results. A cell with incomplete half-hourly coverage contributes an unavailable count, never a partial sum.

## Real-Data Audit Status

A large-sample audit is scripted ([`scripts/audit_imerg.py`](../scripts/audit_imerg.py): six sampled days in 2025 with all 48 half-hourly granules plus the daily granule, and September 2025 daily granules against the monthly granule, each decided on a fixed spatial stride of 15, sampling 28,800 cells per granule set). It ran against real Final v07 granules downloaded from GES DISC after the operator accepted the GES DISC EULA. Real v07 files differ from the pilot's v06 layout in field and calendar names, which the reader now handles (`precipitationCal` or `precipitation`; `standard` or `julian` time).

Daily results over the six sampled days (2025-02-15 to 2025-09-15): 25,817–26,642 SAT cells per day, 1,918–2,743 UNSAT, and a recurring 240 UNKNOWN cells (one sampled row present as fill in the half-hourly granules). The UNSAT gaps are at float32 accumulation scale — on 2025-09-15 the median relative gap beyond the daily interval is 4.3e-8 and the maximum is 9.4e-7 — consistent with accumulated rounding from summing 48 stored float32 rates, not with a semantic disagreement between the half-hourly and daily products. The exact daily claim therefore fails on roughly 7–10% of real cells, but by rounding-scale amounts only.

Monthly results for September 2025: 27,435 SAT, 1,125 UNSAT, 240 UNAVAILABLE_NO_MONTHLY cells. The monthly-to-daily-sum ratio (after converting the monthly mean rate by the month's 720 hours) has median 1.001, so the products agree centrally; the UNSAT cells are dominated by zero- or near-zero-monthly cells with small positive daily sums (median monthly accumulation among outside-ratio cells is 0 mm), with a tail reaching 141 mm. Zero-daily-sum cells with positive monthly values (168 cells, up to 49 mm) also occur.

These are claim-level results against the frozen contract, reported with magnitudes rather than smoothed into a pass: the daily float32-interval claim is stricter than the provider's accumulation pipeline on real data, and the monthly ratio claim fails on a few percent of mostly dry cells. Neither result, by itself, establishes a provider defect.

## Limitations

- Agreement is internal to the provider's own granules under the stated allowances. Consistency does not establish rainfall accuracy, and a contradiction does not establish a provider root cause.
- The daily interval is the closed float32 neighbour interval stated in the contract; it is an allowance model, not a reconstruction of the provider's internal accumulation code.
- The monthly claim is interval feasibility under calibration ratios in `[1/5, 3]` only. Monthly exact equality is never claimed, and a feasible monthly result does not identify the calibration ratio actually applied.
- Lean decides one concrete scaled-integer claim per line. It does not prove anything about unbounded sequences, NASA software, or rainfall in the world.
- Solver timeouts surface as `TIMEOUT` or `UNKNOWN`, never coerced to a verdict. A missing Lean binary fails the test suite by design until the executable is built.
