# TitanSkies findings summary

This page summarizes what TitanSkies' verification work has found across all
products. It is a plain-language index; the per-product verification documents
are the contract for interpreting any individual result.

**The single question.** Can the statistics published inside a satellite file
mathematically agree with the measurements stored in that same file?
Consistency is not ground truth: a compatible file does not prove a real-world
fire, lightning strike, rainfall, or cloud occurred, and a contradiction does
not prove one did not. TitanSkies is not an alert or emergency service, and no
finding here identifies a provider root cause.

## Findings by product

| Product | What was checked | Headline result | Status |
| --- | --- | --- | --- |
| GOES-19 fire (`ABI-L2-FDCC`) | Count/minimum/mean/maximum of temperature, area, and power against the file's own pixels | Power minimum is 0 MW in 100% of usable scans (1,947/1,947 in May 2026; 23,370/23,370 in Sep–Nov 2026) while the recomputed minimum is never 0; every scan becomes compatible when that one field is omitted. Temperature and area show no contradictions (their minima are unavailable throughout). | Public study. Onset bracketed to slot level: GOES-R Ground System DO.15.00.00 writer change (2025-05-21; GOES-18 1701Z slot, GOES-19 bracketed 17:26–17:56Z) — minima behave as a running minimum seeded at 0 over producer-internal values (FDCC and FDCF alike); pre-DO.15 minima are correct. See the downstream note below. |
| Landsat Collection 2 | `CLOUD_COVER` metadata vs the `QA_PIXEL` clear-bit fraction; QA_RADSAT reserved bits | Cloud-cover: 349 of 480 scenes disagreed in the v1 audit (median gap 3.08 points vs a 0.5-point allowance) — adjudicated a quantity mismatch (scene-level CFMask percentage vs clear-bit fraction over usable pixels), not provider error. Reserved bits: 480/480 clean. | Contract v2: cloud-cover comparison is **diagnostic-only**; QA_RADSAT reserved-bit claim is the verdict claim. |
| VIIRS 375 m active fire | Fire-mask class counts and exact FRP sums against mask pixels | 144 granules: 128 SAT, 16 UNKNOWN (no fire records), 0 UNSAT under the pinned 0-based record indexing. The wrong indexing base produces 127 false contradictions. | Promoted. |
| IMERG Final Run V07 | Daily accumulations vs the sum of 48 half-hourly rates; monthly vs daily sums inside calibration-ratio bounds | Under v1, ~7–10% of daily cells were UNSAT at pure rounding scale (median gap 4.3e-8) — the single-neighbour interval was stricter than the provider's accumulation. Under the derived accumulation-error bound (v2): all 14,184 discovery UNSAT cells collapse, and 4,579 withheld-frame cells collapse with 0 survivors. Monthly claim unchanged (interval-only). | Contract v2. |
| GOES-19 GLM lightning | Event→group→flash hierarchy closure: counts, ID uniqueness, parent-reference sets | 350/350 files SAT (5,606,450 events), 0 Lean disagreements. Packed energies remain diagnostic-only. | Promoted. |
| Sentinel-2 L2A SCL | Ten published SCL class percentages vs the SCL band in the same tile | 339/340 SAT on the discovery frame (1 empty tile UNKNOWN), 340/340 SAT on the withheld frame, 0 Lean disagreements, zero verified contradictions. | Promoted (Dec 2026), zero-yield gate clause. |
| GOES-19 RRQPE rainfall | Stored counts, minimum, maximum, mean, and standard deviation vs good-quality pixels | Original audit: counts and maximum passed 352/352; mean/std/min failed because NOAA changed the moments definition at the DO.15 go-live (positive-only pixels before 2025-05-21; empirical era markers exist but are undocumented). Under contract v2 (counts + maximum verdict-bearing, moments diagnostic): withheld audit 320/320 SAT, 0 Lean disagreements. | Promoted in scoped v2 form. |

## How the checking is done

- **Exact arithmetic.** Pixel decoding, statistics, tolerances, and solver
  inputs use exact rational (`Fraction`) or scaled-integer arithmetic; no
  floating-point rounding decides a verdict.
- **Two solvers per claim.** Z3 decides each concrete claim in production. A
  small pinned Lean 4.35 executable independently re-decides the same claim
  from integers; differential tests fail (never skip) on disagreement or a
  missing binary.
- **Reducer proofs (fire).** Six Z3 obligations (P1–P6) cover the minimum
  reducer over bounded sequences (length ≤ 3) plus exhaustive finite-domain
  checks; a deliberately broken reducer must produce counterexamples, and does.
- **Sealed evidence.** Findings carry SHA-256-sealed records pinning the source
  hash, the contract content hash, and rule versions, with replayable SMT-LIB.
  Replay re-solves with the same Z3 (an integrity check); independence comes
  from the Lean re-decider.
- **Unknown stays unknown.** Solver timeouts, missing provenance, empty
  populations, and unpinned conventions are reported as `UNKNOWN`, never
  coerced to a verdict. Contradictions require verified supplier provenance
  (now reproducible for Landsat via Planetary Computer Content-MD5 and for
  Sentinel-2 via CDSE checksum forms, verified on real bytes).
- **Known limits.** Lean provides executable re-checkers with example theorems
  (`by decide` on single cases for some products), not general
  correctness proofs; the Python bridges and tolerance models are stated
  assumptions, not verified code. Bounded-sequence proofs are strong evidence,
  not a mechanised induction over unbounded sequences.

## Downstream investigation: the GOES-19 power-minimum finding

Exhaustive searches (scholarly literature, an authenticated complete GitHub
code census, GitLab and package registries, live operational service schemas)
found **no downstream consumer of the erroneous scalar**:

- No paper or report cites the published minimum as GOES-19 detection
  sensitivity. Every published GOES sensitivity figure (~30 MW empirical,
  34.5 MW frequency peak, 75–100 MW simulated/requirements range) derives
  from pixel FRP distributions or algorithm thresholds. The guide's 75 MW
  figure is a requirements range, not a detection floor.
- No code, dataset, catalog, dashboard, or pipeline reads the scalar value
  operationally. The complete exact-name population is a dead constant in
  NCAR LROSE (its FDCC branch is unimplemented; realtime runs imagery
  channels only), a 2021 MATLAB reader that stores the value unused, and one
  demo virtual-Zarr catalog that copies it generically and never consumes it.
  Operational systems (NOAA HMS, NASA FIRMS, CAMS FRP-PIXEL, AWIPS, Satpy,
  Earth Engine) all work from per-pixel FRP.
- Two sibling-scalar readers exist (fetching mean/max power, counts, or
  minimum *temperature*) but skip minimum power entirely.

### Severity grading after that investigation

- Confidence in the inconsistency itself: **high** (proven within the stated
  model, replicated at 25,000+ scan scale in two independent windows).
- Operational impact: **negligible observed** — downgraded from an initially
  speculative low–moderate estimate.
- Scientific-literature impact: **low, latent only** — the misuse pathway
  (reading the always-zero scalar, or the catalogued "Min 0" band extent, as
  a sensitivity floor) is documented as plausible but was not found to have
  occurred.
- Archival integrity: **low–moderate** — the wrong value is permanently in
  the archive in a redundant, recomputable field; a future fix should be
  versioned so it does not masquerade as a geophysical discontinuity.

A follow-up impact investigation (December 2026) extended the downstream
census to FDCF minima, FDCC outlier counts, RRQPE `total_rain_volume`, and
GLM `event_time_offset` filtering: no demonstrated operational or scientific
consumer was found for any of them (diagnostic/demo readers only), so their
grades are latent-only — RRQPE volume moderate *conditional* on consumption
that was not found, GLM [0,20] a documentation trap (the range is documented
nowhere; the packing bound is [−5,20]) rather than data loss.

## Per-product contracts

Details, tolerances, audit frames, and limitations for each product live in
[FIRE_VERIFICATION.md](FIRE_VERIFICATION.md),
[LANDSAT_VERIFICATION.md](LANDSAT_VERIFICATION.md),
[VIIRS_VERIFICATION.md](VIIRS_VERIFICATION.md),
[IMERG_VERIFICATION.md](IMERG_VERIFICATION.md),
[GLM_VERIFICATION.md](GLM_VERIFICATION.md),
[SENTINEL2_VERIFICATION.md](SENTINEL2_VERIFICATION.md), and
[RRQPE_VERIFICATION.md](RRQPE_VERIFICATION.md), with the public study protocol
in [study.md](study.md) and the Lean recheck design in [lean.md](lean.md).
