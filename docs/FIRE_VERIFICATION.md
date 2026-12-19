# Fire verification: guarantees, model, and limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions. It is the contract for interpreting every badge in the dashboard.

**The single question.** Can the statistics published in a satellite observation file mathematically agree with the measurements contained in that same file? This study is scoped to GOES-19 `ABI-L2-FDCC` files under the versioned `fire-interpretation-v2` policy in [`shared/fire-contract-v1.json`](../shared/fire-contract-v1.json). See [study.md](study.md) for the frozen protocol: confirmation is sealed evidence replay plus the SHA-256-pinned regression file, explicitly not a holdout cohort.

**Not an alert service.** TitanSkies is not an alert, forecasting, smoke or emergency service, and no result here should be read as one. A contradiction is an internal inconsistency in one file — not a cause, not a NOAA root-cause finding, and not evidence about any real-world fire; consistency likewise does not establish that a real-world fire occurred.

**Public/local boundary.** The public confirmation surface for this study is `ingest/fire/`, `scripts/fire.py`, `shared/fire-contract-v1.json` and `shared/fire-contract-v2.json`, `tests/python/fire/`, this document, [study.md](study.md), [lean.md](lean.md), and `public/demo/fire/`. Everything under `docs/research/` is local-only: research studies, caches and live evidence there are excluded from Git, are never imported as public confirmation, and no research data is committed.

**Contract content hash and Lean recheck.** Every evidence record (`validator.contractContentSha256`) carries a SHA-256 over the canonical sorted-key JSON of the contract content, computed in `load_contract` (`ingest/fire/policies.py`), alongside the contract/interpretation/rule versions, git revision and source SHA-256 — so a record pins the exact policy bytes it was produced under. The pinned Lean checker in [`lean/`](../lean/) independently re-decides the aggregate-relaxation feasibility claim for one quantity from a documented scaled-integer stdin format built by `ingest/fire/lean.py`; see [lean.md](lean.md) for what it decides and what it does not prove (aggregate `SAT` is not exact per-pixel feasibility, and there is no mechanised induction over unbounded sequences).

## The two layers are different kinds of claim

**Layer A — algorithm verification (proofs about our code).** The minimum reducer used to recompute statistics is specified as a pure state machine in `ingest/fire/reducer.py`. `scripts/fire.py prove` poses six obligations to Z3 as negated universally quantified lemmas (negation UNSAT = proved): (P1) empty input yields no measurement, (P2) rejected/absent inputs leave state unchanged, (P3) the first accepted measurement initializes the minimum, (P4) the minimum belongs to the accepted measurements, (P5) the minimum is ≤ every accepted measurement, (P6) all-positive accepted inputs imply a positive minimum. P4–P6 are encoded over bounded sequences (length ≤ 3, universally quantified) and complemented by exhaustive finite-domain checking in Python. The Z3 step encoding mirrors `reducer.py` and is equivalence-tested against the shipped `reduce_step` over an exhaustive finite domain; P1 uses `reducer.py`'s shared initial-state constants, so changing the reducer's initialization changes the proof obligation. The zero-initialized broken reducer is run through the same obligations as a negative control and must produce SAT counterexamples for P1/P4/P6. A proof here says something about *our reducer*, nothing about NOAA's software.

**Layer B — observation consistency (contradiction search in data).** For each actual file, decoded pixels become exact rational intervals and the reported statistics become claims about those intervals. Z3 decides satisfiability: SAT = compatible under the stated assumptions, UNSAT = contradictory under the stated assumptions. This layer never proves anything about NOAA's internal implementation or root cause, and consistency never establishes that a real-world fire occurred.

UNKNOWN, TIMEOUT, and solver ERROR are first-class outcomes, never coerced to SAT or UNSAT.

## Exact arithmetic and tolerance model (`fire-interpretation-v2`)

- Raw packed values are read before scaling (`set_auto_maskandscale(False)`); `scale_factor`/`add_offset` are applied as exact `Fraction`s from the file's float32 attributes.
- A packed pixel normally spans half a packing step on either side of its decoded value. A float32 pixel spans half a unit in the last place on either side.
- The [GOES-R Product Definition and User’s Guide, vol. 5, §§4.7 and 5.20.5](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf#page=481) documents clipping at the encoding limits. A pixel at the lower limit can represent an original value down to zero. A pixel at the upper limit can represent a larger value up to the largest finite float32. The displayed recomputation uses stored pixels. Validation and the solver allow for possible clipping in the original measurements.
- The rounding allowance adds half a float32 unit in the last place for each of the reported and recomputed statistics. Means also allow half a unit at the scale of the sum. The pixel interval already includes packing uncertainty.
- Under [CF-1.7 §2.5.1](https://cfconventions.org/Data/cf-conventions/cf-conventions-1.7/cf-conventions.pdf#page=17), scalar statistics outside their own declared ranges are missing. TitanSkies preserves raw values and reasons in `excludedStatistics` and checks only available statistics. The file's attributes govern the audit. For example, the [guide's power minimum table](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf#page=494) lists 75–50,000 MW, while the audited files specify 0–200,000 MW. A zero power minimum therefore remains a numerical claim under this policy.
- Eligibility (confirmed against the files' own `cell_methods` metadata and NOAA ABI documentation): fire classes are Mask 10–15 and 30–35. Temperature/Area statistics use DQF 0 with Mask 10/30. Power uses DQF 0 with Mask 10, 13, 14, 30, 33, 34. The Power population additionally carries NOAA's "adjacent region has sufficient non-fire clear pixels" condition in its metadata, which TitanSkies cannot recompute from this file alone; it is recorded as an assumption, not verified.
- Missing (`_FillValue`), invalid (outside declared `valid_range`), valid packed zero, clipped (at `valid_range` bound), saturated-mask, and qualified values are distinguished throughout. Only present values enter recomputation.
- If a variable declares only `valid_min` or `valid_max`, only that limit applies. An excluded statistic records the undeclared end of `validRange` as JSON `null`.

## Layer B reduction (why we never encode millions of pixels)

For a quantity with pixel intervals and claimed statistics, TitanSkies:

1. Clips every pixel interval to the claimed [minimum, maximum] bands — an empty clip is UNSAT.
2. Requires a witness pixel attaining the claimed minimum band and one attaining the maximum band.
3. Computes the exact achievable-sum set as the union, over witness pairs, of per-pair achievable sum intervals (each pair fixes its two witnesses into their bands and leaves the rest free in their clipped intervals). The claimed mean is consistent iff its band intersects this union.

For a fixed witness pair, all achievable sums form one interval. Every solution has a witness for each claimed extremum, so the union over pairs covers exactly the achievable sums. Statistics that are unavailable impose no constraints. The exported SMT-LIB uses aggregate variables (`true_minimum`, `true_maximum`, `true_sum`), bands and a disjunction over sums.

If the number of witness pairs exceeds the cap, TitanSkies uses a less restrictive aggregate check (`reduction: "aggregate"`). Every solution of the exact problem satisfies the relaxed constraints. If the relaxed check is UNSAT, the exact problem is also UNSAT. A relaxed SAT result establishes compatibility only under the relaxation. [Property tests](../tests/python/fire/test_verification.py) compare the exact reduction with an explicit per-pixel Z3 encoding on randomized small cases.

If the reported count disagrees with the usable population, the count failure stands and the arithmetic check returns UNKNOWN. The same guard applies when the count is missing and an eligible pixel is unavailable. A nonempty population with no usable summary statistics is also UNKNOWN. SAT applies only to the statistics in `checkedStats`.

An empty population with no numerical claims is vacuously SAT. Numerical extrema over an empty population yield UNSAT under the mathematical definition of minimum and maximum. Report these separately from disagreements with positive observations because an undocumented empty-set convention could explain them.

## Mandatory regression (derived, never hard-coded)

The regression file `OR_ABI-L2-FDCC-M6_G19_s20261450936183_...nc` (SHA-256 `63b8c63e…b01`) contains one eligible pixel at row 1204, column 421, with Mask 30 and DQF 0. The temperature and area minima are out of range. Their available means and maxima are compatible with 649.302607 K and 7,658.8 m² after rounding. For power, the pixel, mean and maximum all agree at 65.222672 MW. Adding the reported 0 MW minimum makes that quantity alone UNSAT.

Run these commands to reproduce and replay the findings.

```sh
scripts/run_python.sh scripts/fire.py fetch --regression
out=$(mktemp -d)
scripts/run_python.sh scripts/fire.py audit .cache/fire/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc --out "$out"
for record in "$out"/evidence/evidence-*.json; do
  scripts/run_python.sh scripts/fire.py replay "$record"
done
```

## Evidence records and replay

Each validation failure and each non-SAT verification result has a [sealed JSON record](../ingest/fire/evidence.py) with the source and its SHA-256, scan times, rule and policy versions, validator revision, relevant measurements, exclusions, assumptions and explanation. The record's digest covers canonical JSON without the digest field. It detects changes but cannot authenticate the source. To reproduce a finding, verify the source file's SHA-256 and audit the same bytes under the recorded policy.

Replay always checks the digest first. For a solver query it also runs the recorded SMT-LIB. SAT and UNSAT must reproduce exactly. A timeout, solver error or solver UNKNOWN makes no mathematical claim, so replay can return a different solver result. Validation rules and checks skipped for incomplete populations or unavailable statistics have no formula to solve. Their replay returns `replayedStatus: null`. For these records `matches: true` confirms the digest only. Replay also ignores empty queries written by older versions for skipped checks.

Use a fresh output directory per audit. The CLI leaves earlier exports in place when given an existing directory.

## Reading the dashboard

The featured result uses the newest 576 five-minute UTC slots, including the slot containing the latest observation. Coverage counts occupied slots. For each of the nine quantity and statistic pairs, a scan is comparable if it has eligible readings, two numeric values, a conclusive quantity result and an individual pass or confirmed failure. A failure counts only when the individual validation fails **and** the quantity result is UNSAT. A passed statistic can coexist with a contradiction elsewhere in the same scan. The largest failure count leads. Ties use power, temperature, area, then minimum, mean, maximum within each quantity.

The opening comparison shows the most recent confirmed example of the leading discrepancy. **Check the Evidence** opens the calculation and usable readings for that example. The 48-hour counts and example stay fixed when browsing other scans in the same publication.

Under **Explore Scans**, the paired plot shows that leading statistic for a two-hour window. A line joins two values from the same observation. The stored pixel calculation can differ from a compatible reported value because the check allows for precision and clipping. The plot leaves gaps for unavailable or inconclusive comparisons. Rounded chart values never determine a verdict.

The history shows the result of the entire quantity check for each scan. A statistic reported without eligible readings has a separate pattern from a contradiction with eligible readings. A mixed hour shows its outcomes in proportion to their counts. Open it for five-minute results. Empty populations with numeric claims and joint contradictions without a specific failed statistic cannot supply a numerical discrepancy for the headline. A count mismatch can leave the arithmetic inconclusive. An unavailable statistic is omitted from its own comparison, and other statistics can still be checked.

## Historical benchmark

`scripts/fire.py backfill --start … --end … [--max-scans N]` audits a bounded range without publishing it. Resume rows and worker checkpoints are specific to the interpretation version. A policy change recomputes previous decisions. The historical reference records raw v1 counts for comparison only. The v2 report separates unavailable minima from in-range zeros among scans with positive decoded minima.

The v2 rerun covered all 2,016 original GOES-19 CONUS scans from May 25–31, 2026 UTC. Source SHA-256 hashes matched the earlier backfill. The table separates scans with no usable measurements from checks of available values.

| Quantity | Compatible with at least one checked statistic | Contradictory with eligible readings | Inconclusive with eligible readings | No eligible readings |
| --- | ---: | ---: | ---: | ---: |
| Temperature | 1,472 | 0 | 432 | 112 |
| Area | 1,803 | 0 | 101 | 112 |
| Power | 0 | 1,947 | 0 | 69 |

All 1,947 nonempty power checks became compatible when the minimum was omitted. All 69 empty power populations reported zero for both extrema. In 46 of the 101 inconclusive area cases, the reported count included one or two more pixels than had usable area values. The other 55 lacked usable summary statistics. Temperature and area minima were unavailable throughout the week.

**Onset and unchecked summary fields.** Slot-level sampling (2025-05-20/21,
GOES-18 and GOES-19) pinpoints the zero-minimum behavior to the GOES-R
Ground System DO.15.00.00 go-live (GOES-18 1701Z; GOES-19 between the
17:26 correct slot and the 17:56 first-zero slot, with 17:31–17:51 slots
absent during the switchover outage): minima for FDCC and FDCF alike
behave as a running minimum seeded at 0 over producer-internal values.
Pre-DO.15 files carry correct nonzero minima. Standard deviations are
population statistics over the contract populations (an interval-box
formulation is required for area DN-0 clipping) and are not
verdict-bearing. Outlier pixel counts are diagnostic-only: the power
count matches the PUG [75,50000] MW limits in sampled files, but the
area count (equal to the stored area count in sampled files) and
temperature count (zero despite sub-600 K pixels) are falsified against
their documented ranges ([4000, 4×10⁶] m² and [600,1200] K) and remain
diagnostic pending producer-definition adjudication. None of these
fields enters a verdict.

### Counting Zero Power Minima

Among the same 1,947 scans with eligible power readings, 1,947 files reported a minimum of zero. Recalculating the minimum from eligible pixels gave zero in **0 of 1,947** scans. The 69 empty scans are excluded on both sides. A zero in a file's summary alone cannot tell an analyst whether any eligible pixel measured zero.

The historical page bundles the counting script from the website build. To reproduce the result with its linked source revision, save that download as `scripts/count_power_minima.py`. A checkout that already includes the script needs no download.

From the repository root with Python 3.12 and uv, run the full seven-day audit. The first run downloads roughly 1 GB of public NOAA files. Reusing the cache resumes the same run.

```sh
uv sync --frozen
scripts/run_python.sh scripts/fire.py backfill \
  --start 2026-05-25T00:00:00Z --end 2026-05-31T23:59:59Z \
  --cache-dir .cache/fire/may-2026 --out .cache/fire/may-2026/report.json
scripts/run_python.sh scripts/count_power_minima.py .cache/fire/may-2026/report.json
```

The [counting script](../scripts/count_power_minima.py) checks for one GOES-19 CONUS scan per five-minute UTC slot, checks the time against its filename, and rejects incomplete or failed runs. It reads both minimum fields in each row independently, including any calculated zeros. The backfill's historical reference and positive-minimum subtotal are unsuitable as denominators. Missing reported minima and inconclusive checks are listed separately. The original run had none.

### Ninety-Day Confirmation (September–November 2026)

As a confirmation independent of the May discovery week, the full window 2026-09-01 to 2026-11-30 UTC was backfilled in thirteen weekly chunks and merged with [`scripts/audit_goes_window.py`](../scripts/audit_goes_window.py), which applies the same table definitions. Of 26,208 expected five-minute slots, 26,125 scans were covered and none failed to process; the 83 missing slots concentrate in two short archive gaps (the mornings of September 22 and October 12, 2026 UTC) plus single scattered slots.

| Quantity | Compatible with at least one checked statistic | Contradictory with eligible readings | Inconclusive with eligible readings | No eligible readings |
| --- | ---: | ---: | ---: | ---: |
| Temperature | 16,218 | 0 | 4,986 | 4,921 |
| Area | 20,113 | 0 | 1,081 | 4,931 |
| Power | 0 | 23,370 | 0 | 2,755 |

The power-minimum pattern replicates at roughly twelve times the discovery-week scale: among the 23,370 comparable scans, 23,370 files reported a minimum of zero MW and recalculation from eligible pixels gave zero in **0** of them. Temperature and area minima again had no comparable scans (reported minima unavailable throughout). The raw archive for this window is about 13 GB of public NOAA files and is not redistributed by this repository; reproduce with thirteen weekly `backfill` runs (each `--cache-dir` separate, `--out` per week) followed by:

```sh
scripts/run_python.sh scripts/audit_goes_window.py \
  --start 2026-09-01T00:00:00Z --end 2026-11-30T23:59:59Z \
  week-*/report.json
```

## Limitations

- TitanSkies is not an alert or emergency service. Consistency does not establish that a real-world fire occurred, and a contradiction does not establish that one did not; neither is a cause or a NOAA root-cause finding.
- Interpretation policy v2 is an explicit, versioned assumption set. If NOAA documentation or file metadata changes the eligible populations, bump the policy version; old evidence remains interpretable under its recorded version.
- Intervals and tolerances account for packing, clipping and float32 rounding and summation. They do not model NOAA's internal geolocation, background estimation, or adjacent-region test (see Power caveat above).
- Layer A bounded-sequence proofs cover sequences up to the stated length universally; the inductive one-step lemmas cover the step properties for arbitrary states. Together with exhaustive finite-domain checks they are strong evidence, but they are not a mechanized induction over unbounded sequences in a proof assistant.
- S3 listings are eventually consistent; late/revised objects are handled by creation-time ordering and re-audit on new keys, but a scan may briefly appear unavailable before its object lands.
- Solver timeouts (default 30 s/quantity from the contract) surface as TIMEOUT, never as a verdict.

## Hosted publication

The [paged format](../shared/fire-contract-v2.json) changes delivery only. Both formats use the [same quantity policies and validation rules](../shared/fire-contract-v1.json). Hosted scans reference immutable summary, point and evidence files by relative path. The overview derives display values from audited summaries. Older publications without this overview show the coverage of the loaded observations. **Methodology and Evidence** requests verification evidence for the selected quantity. Validation records are available separately. Use the record's source digest and revision for independent replay.
