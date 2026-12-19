# GOES-19 Fire Power-Minimum Contradictions — Root-Cause Investigation

**Question.** GOES-19 `ABI-L2-FDCC` files report a minimum fire radiative power of
0 MW in every usable scan — 1,947/1,947 in May 2026 and 23,370/23,370 in
Sep-Nov 2026 — while recalculation from the pixels in the same files never
produces 0, and temperature/area show no contradictions. What is the source
cause?

**Scope honored.** Root-cause report only. No production policy, contract,
dashboard, or documentation change was made, and no NOAA outreach was sent.
Protocol frozen before confirmatory analysis:
[`protocol.md`](protocol.md) in this directory.

## Executive conclusion

The contradiction is caused by the conjunction of three facts, no one of which
is sufficient alone:

1. **The bytes.** Every post-2025-05-21 FDCC/FDCF file writes raw summary
   minima of `0.0` for all three quantities (temperature, area, power)
   whenever the file has any fire pixels. Before that date the same fields
   contained correct, nonzero minima matching the pixels exactly.
2. **The mechanism.** The GOES-R Ground System build **DO.15.00.00**, installed
   **2025-05-21 at 1701 UTC for GOES-18 and 1731 UTC for GOES-19**, changed the
   ABI L2+ product-writing path (its documented ABI L2+ item is only
   "Implementation of creation, versioning, and distribution of algorithm
   packages (APs) and parameter packages (PPs)"). From the first post-DO.15
   slots, the summary minimum behaves exactly as a running minimum seeded at
   0 over the producer's internal pixel values — `min(0, internal values)` —
   which is 0.0 when all internal values are positive, leaks as 0.0 for
   empty files, and yields −9.0 for area when the internal population contains
   the −9 sentinel of a failed area retrieval. Mean, maximum, count, and
   standard deviation over the same internal population remain correct.
   The FHS algorithm/package version strings did not change (`v01r00` on both
   sides of the cut), which is consistent with a framework/writer change
   inside DO.15 rather than a documented FHS science change (none was
   announced).
3. **The exposure.** In July 2019 the in-file `valid_range` of the power
   pixel and summary variables was widened from 75–50,000 MW to
   0–200,000 MW (the PUG still prints 75–50,000). Temperature/area summary
   ranges never changed (600–1200 K; 4000–4,000,000 m²). TitanSkies'
   documented policy — the file's own CF ranges govern — therefore treats
   the stored power `0.0` as an in-range numerical claim, while the identical
   stored `0.0` temperature/area minima are discarded as out of range.
   Only power can surface as a contradiction, and it does so in 100% of
   nonempty post-DO.15 scans.

Everything downstream of the stored bytes in TitanSkies was verified correct:
three independent readers agree exactly on decoded minima/counts in 300+
files, synthetic true-zero controls pass as SAT, and removing the minimum
makes every sampled nonempty power check exactly SAT. The counting gate used
for the headline rates was proven inert by a verification-free recount on
fresh downloads of both windows.

## 1. Headline rates, independently reproduced on fresh downloads

Fresh acquisition (this investigation): the SHA-256-pinned regression file
(verified `63b8c63e…b01`), all 2,016 May 25–31, 2026 slots, and all Sep-Nov
2026 slots in 13 weekly chunks. Fresh Sep-Nov files are byte-identical to the
pre-existing local archive: 26,125/26,125 keys, 0 SHA-256 mismatches, 0
quantity/verification differences. Zero failed rows in either window; the 83
missing Sep-Nov slots re-confirmed (concentrated 2026-09-22: 49 slots and
2026-10-12: 15 slots, in morning and late-afternoon clusters;
`evidence/verifier/traceability.json`).

Verification-free recount (`nonempty_both` = recomputed and reported minima
both present, **no solver-verdict conditioning**; evidence
`evidence/recount-may-fresh.json`, `evidence/recount-sepnov-fresh.json`):

- **May 2026 (fresh).** 2,016/2,016 slots covered. Power: 1,947 nonempty,
  **1,947 reported-zero, 0 calculated-zero**; 69 empty, all reporting
  minimum 0. Published script output reproduced exactly
  (`evidence/count-power-minima-fresh-may.json`). Recomputed power minima
  range 12.78–134.75 MW (median 24.38). Temperature: 1,904 nonempty, raw
  reported minima all `0.0` (all excluded out-of-range); area: 1,904
  nonempty, raw minima `0.0` ×1,858 and `-9.0` ×46.
- **Sep-Nov 2026 (fresh).** 26,125/26,208 slots covered, 83 missing. Power:
  23,370 nonempty, **23,370 reported-zero, 0 calculated-zero**; 2,755 empty,
  all reported minimum 0 (raw `0.0`). Recomputed minima 12.02–1,304.57 MW
  (median 27.69); the smallest is 12.02 MW — no mass near the ±ULP tolerance
  of 0. M4 mode: 4/4 nonempty reported-zero; M6: 23,366/23,366 — not
  mode-specific. Temperature raw minima: `0.0` in 21,204/21,204 nonempty;
  area: `0.0` ×20,925 and `-9.0` ×269.
- **Gate inertness (H5 refuted).** The published denominator conditions on a
  conclusive solver verdict, which is partly caused by the minimum itself.
  Empirically the gate   excludes nothing for power in either window: there are
  zero UNKNOWN/TIMEOUT power rows, so `comparable ≡ nonempty_both`. Worst-case
  bounds treating all 83 missing Sep-Nov slots as counterexamples still give
  reported-zero ≥ 99.646% and calculated-zero ≤ 0.354%.
- Published window tables reproduced exactly by
  `scripts/audit_goes_window.py` on the fresh merged report
  (`evidence/audit-goes-window-fresh-sepnov.json`): temperature
  16,218 compatible / 0 contradictory / 4,986 inconclusive / 4,921 empty;
  area 20,113 / 0 / 1,081 / 4,931; power 0 / 23,370 / 0 / 2,755.

Chunk-overlap deviation: the 13 fresh weekly chunks each span 8 days
(end = start+7d), overlapping one day with the next chunk. Merging deduplicated
3,404 duplicate keys with identical SHA-256 (script
[`merge_reports.py`](merge_reports.py)); denominators above are post-dedup.
No duplicate slots and no key/scanStart mismatches remain.

## 2. The regression file and the full metadata picture

The pinned regression file (2026-05-25 09:36 UTC, one eligible pixel at row
1204, col 421, Mask 30, DQF 0, Power 65.222672 MW) was fetched fresh and
hash-verified (`evidence/regression-dump.json`,
`evidence/regression-sample.json`):

- All three raw minima are `0.0`; counts are 1/1/1; mean = max = the sole
  pixel for every quantity (temperature 649.32 K and area 7,628.96 m² as
  written by the producer; recomputed decoded 649.30 K / 7,658.8 m², within
  packing tolerance).
- Summary variables are float32 scalars, `_FillValue −999.0`, **no
  scale_factor/add_offset** — closing the caveat that production never
  scale-applies summary scalars. Pixel Power is float32 unscaled
  (`_FillValue −9`, valid_range [0, 200000]); Temp/Area are packed uint16.
- Verbatim `cell_methods` for `minimum_fire_radiative_power` define exactly
  the contract population (good/high/medium + temporally-filtered variants,
  "where adjacent region has sufficient non-fire, clear pixels only, where
  fire over land") — production never parses this string, but it matches
  `shared/fire-contract-v1.json`. (The `maximum_…` string contains a garbled
  token, "or fire temporally_filtered_medium_probability_fire_pixel"; no
  population effect was detected — reported maxima match the contract
  population throughout.)
- `standard_deviation_fire_temperature` = 7.6e-06 (≈0 for a singleton),
  while area/power std are −999.0 in this file (both singular pixels are
  flagged as outliers: power 65.22 MW is below the producer's internal
  75 MW outlier limit; the area outlier flag is unresolved against published
  ranges). In the Sep-Nov corpus, power std is never −999 when nonempty and
  matches recomputation to ~1e-6 relative (see §4) — the regression file's
  std fills are an outlier-population quirk of that file, not the general
  pattern.
- No other pixel on the 1500×2500 grid has a present Power value at all
  (whole-grid present count = 1, the fire pixel; zero-valued present count
  = 0). For this file, **no** alternative pixel population can produce
  min 0 together with mean = max = 65.222672 and count 1.

## 3. Pixel-population forensics (stratified + systematic samples)

Captures executed with [`forensics.py`](forensics.py) /
[`run_captures.py`](run_captures.py): 34 stratified files (singletons,
n=2–10, large-n, empty, smallest-minima, M4/M6; saturated-mask stratum S6
unfilled — see Deviations), the regression file, 6 fresh-May addendum files,
3 synthetic controls, and a systematic every-100th-file sample of 262 files
from 26,125. Sep-Nov captures ran on sibling-archive copies proven
byte-identical (SHA-256) to the fresh downloads for all 26,125 keys; May and
regression captures ran on fresh files directly. Evidence:
`evidence/sample-captures.jsonl`, `evidence/systematic-captures.jsonl`,
`evidence/addendum-may-captures.jsonl` (+ `*-summary.txt`).

Findings:

- **Three readers, zero disagreements.** Production decoder (netCDF4),
  independent h5py reader (`research/independent.py`), and the investigation
  h5py population implementation agree exactly (Fractions) on recomputed
  counts, minima, and reported counts in all 306 capture records (305 JSONL records plus the regression capture) — H4 (our
  decoder) refuted at reader level. `ncdump` is unavailable locally; recorded
  limitation.
- **Synthetic controls behave correctly.** A synthetic singleton with
  Power = 0 and a synthetic {0, 50} pair both recompute minimum 0 and judge
  SAT. A synthetic control with reported minimum forced to 0 over pixels
  {50, 80} reproduces the defect shape exactly (UNSAT with the minimum,
  exact SAT without it). Our pipeline does not fabricate 0, and does not
  flag genuine zeros.
- **No coherent alternative population explains the power minimum.**
  Per-file population tables P0 (contract), P1 (all fire masks, DQF0), P2
  (any DQF), P3 (+saturated), P6 (eligible masks, any DQF), P4 (whole-grid
  present), P5 (fill-as-zero): in the systematic sample's 229 nonempty power
  files, P0/P1/P2/P3/P6 minima are > 0 in 229/229; P4 is 0 in exactly 1
  (an M4-mode file, see below); only the deliberately incoherent P5 is
  always 0. Counts, means, maxima, and std all match P0 within tolerance in
  the same files — a population change that fixes the minimum breaks the
  other three statistics. H3 refuted for power.
- **M4 whole-grid encoding quirk.** In M4 files the stored Power variable
  contains literal `0.0` at hundreds of Mask-0 (unprocessed) pixels where M6
  stores the −9 fill (e.g. 470 such pixels in
`OR_ABI-L2-FDCC-M4_G19_s20262851040227_e20262851045028_c20262851045072.nc`). Whole-grid
  present-population minima are therefore 0 for M4, but reported
  count/mean/max/std still match the contract population P0, not P4.
- **Saturated pixels are absent from the sampled windows.** No Mask 11/31
  pixel occurs in any of the 262 systematic grids, the 37 stratified grids,
  or an 80-file screen of the largest Sep-Nov files. The saturated stratum
  could not be filled; P3 was still evaluated per file.
- **Area has a second, distinct internal-population effect (the −9 files).**
  In every captured area-raw-minimum `−9.0` file (2 Sep-Nov + 2 May), exactly
  one eligible-mask/DQF pixel has a missing/invalid stored Area while its
  Temperature/Power are present. The producer's area count includes that pixel
  (reported = present + 1, matching the published 46-case May pattern
  exactly: 46 raw-`−9.0` nonempty area files = the 46 UNKNOWN area cases with
  count excess), the reported area mean matches the internal 6-/31-pixel
  population including a −9 internal value far better than the stored-present
  population, and the reported area minimum is exactly `−9.0`. This is the
  signature of summaries computed over producer-internal values — where a
  failed area retrieval carries the −9 sentinel — rather than over the stored
  present pixels. It does not transfer to power: power counts agree with
  stored-present counts in 26,125/26,125 corpus rows (0 inconclusive) and
  306/306 capture records.

## 4. Corpus invariants: everything except the minimum is exactly consistent

- **Without the minimum, power is exactly SAT.** Systematic sample: 229/229
  nonempty files SAT under the exact witness-pairs reduction (not the
  aggregate relaxation) when checking only mean+maximum; stratified sample
  30/30 and May addendum 5/5 likewise. This closes the provenance gap in the
  published "all 1,947 became compatible when the minimum was omitted" claim:
  at corpus scale the mechanism is exact, while the full (with-minimum)
  UNSAT verdicts use the aggregate reduction label.
- **Counts.** Power and temperature reported counts equal recomputed present
  counts in all 306 capture records (37 stratified incl. synthetic + 262
  systematic + 6 May addendum + the regression capture). Area disagrees only
  in the −9/internal-sentinel files above: 5 of 306 records (2 stratified
  Sep-Nov + 1 systematic + 2 May addendum; 269 such nonempty files in the
  Sep-Nov corpus).
- **Standard deviation isolates the defect to the minimum accumulator.**
  For power (systematic, n=196 with recomputed std > 0): median relative
  error of reported vs P0-recomputed std = 2.1e-07, max 1.2e-06 — while the
  reported minimum from the same summary block is identically 0. Mean, max,
  count, and std are computed correctly over the contract population; only
  the minimum is wrong.
- **Singleton census (scalar pre-pass, 26,125 files).** Power count==1 in
  3,325 files: reported minimum 0.0 and mean == maximum in all 3,325 — a
  single reading cannot have two extrema. Temperature count==1 in 4,019
  files, all raw minima 0.0 (excluded as out-of-range by policy).

## 5. The defect is era-specific: onset at DO.15, 2025-05-21

Pre-2026 files have correct minima. Evidence (lanes in
`evidence/external-sats/`, `evidence/onset-*.jsonl`,
`evidence/onset-slots-may21.txt`,
`evidence/onset-pair-dump-171801.json`):

- **Source Cooperative GOES-18 FDCC series (Jan 2025, 3,996 scans):** every
  nonempty minimum is nonzero and internally coherent (power 3,264/3,264;
  temperature 2,604/2,604), cross-verified against the raw NOAA file.
- **Direct samples G16/G17/G18/G19 × FDCC/FDCF × 2019/2021/2025:** reported
  power minima equal the pixel minimum exactly in all pre-2026 samples
  (e.g. G16 2019: 41.16810989379883; G18 2025-01-07: 263.7395935058594).
  May-2026 samples (G18 and G19, FDCC and FDCF) all show the 0.0 placeholder.
  Empty-file encoding also changed with the era: pre-2026 empty ⇒ all
  summaries −999.0; 2026 empty ⇒ min/max 0.0, mean/std −999.0 (May 2026
  corpus) then NaN (Sep 2026 corpus; bracketed only to Jun–Sep 2026, §8).
- **Monthly hunt (G18, G19):** correct nonzero minima through the May 2025
  samples; 0.0 in every found monthly sample
  from Jun 2025 through Apr 2026 (G18 Jan 2026 unfound in tried slots).
  GOES-16 samples were found Jan-Apr 2025 (all correct) and no objects in
  tried slots May 2025-Apr 2026.
- **Daily + hourly + slot pinpoint, 2025-05-20/21:** both satellites correct
  on 2025-05-20 (20:01 slots). On 2025-05-21: GOES-18 last correct nonempty
  slot 16:56 (min 46.39), first zero slot **17:01**; GOES-19 correct through
  the 17:26 slot (min 12.18), slots 17:31–17:51 absent from S3, first zero
  slot **17:56**. The local research protocol's frozen cuts
  (`research/protocol.py`: G18 17:01Z, G19 17:31Z) match this independent
  bracket.
- **Deployment identification.** OSPO corrected notice MSG_20250521_1515
  (2025-05-21 1515Z): GOES-R Ground System build **DO.15.00.00** goes live
  "today at 1701 UTC for GOES-18 and at 1731 UTC for GOES-19"; the ABI L2+
  change list contains only AP/PP creation/versioning/distribution — no FHS
  item. GOES-19 delivery outage 17:30–17:53Z that day (MSG_20250521_1818)
  brackets the G19 switchover and explains the missing slots. Ruled out: the
  PDA network update (postponed to May 22) and the GOES-19 operational
  declaration (2025-04-07). Full quotes and negative searches:
  `evidence/external-deploy/findings.md`.
- **File-metadata fingerprint.** Across the cut, algorithm/parameter version
  strings are unchanged (`OR_ABI-L2-ALG-FHS_v01r00.zip`), but
  `algorithm_dynamic_input_data_container` flips from unresolved
  `{com.env_type…}` templates and `null` dynamic inputs to concrete
  `OR_…_c*.nc` patterns (new band-13 CMIPC and band-1 intermediate-reflectance
  inputs, `RadC` rename, time-of-last-fire input changing `null` → FDCC
  self-pattern) — a writer/framework change, with all three minima flipping
  to 0.0 simultaneously.

## 6. Why only power contradicts: the July 2019 valid_range widening

PUG Vol. 5 (v2.5 and v3.0, Table 5.20.6-2) still lists power summary
`valid_range` 75–50,000 MW. Direct file sampling dates the in-file widening
to **2019-07-25 → 2019-07-29**: G16 FDCF on 2019-07-25 still carries
75–50,000 for both pixel and summary power variables; on 2019-07-29 both are
0–200,000 (pixel summaries widened together; no sample separates them).
Temperature (600–1200 K) and area (4000–4,000,000 m²) summary ranges never
changed. Timeline and sources: `evidence/external-docs/`
(`timeline-valid-range-and-search-log.md`, `pug-fdcc-excerpt.txt`,
`atbd-excerpts.txt`).

Consequences:

- A raw `0.0` power minimum is **inside** the in-file range and survives
  CF-1.7 screening as a numerical claim under TitanSkies' file-governs
  policy; raw `0.0` temperature/area minima are outside their ranges and are
  treated as missing. This asymmetry — not any difference in how NOAA writes
  the three minima (all are 0.0 post-DO.15) — is why the published tables
  show contradictions only for power.
- Under the PUG's 75–50,000 MW range the power 0 would be excluded exactly
  like temperature/area, and every post-DO.15 power check would be SAT on
  mean/max/count. The choice between file metadata and PUG precedence is a
  policy decision, documented in `docs/FIRE_VERIFICATION.md`; this
  investigation takes no position on changing it (report-only scope).
- "No temperature/area contradictions" is weaker than it reads: their
  minima are never adjudicated (raw 0.0 / −9.0 always excluded), and
  temperature statistics genuinely below 600 K are likewise excluded
  (captured examples: singleton temperatures 467–594 K with all reported
  stats written correctly by the producer but treated unavailable;
  systematic temperature without-minimum UNKNOWN-none in 37/262 files).
  The tables adjudicate mean/maximum only for those quantities.

## 7. Hypothesis verdicts

- **H1 — producer minimum placeholder (revised, era-scoped): SUPPORTED.**
  Post-DO.15 minima behave as `running_min(seed=0, internal values)` for all
  three quantities: 0.0 whenever internal values are positive, 0.0 leaked
  for empty files, −9.0 for area when an internal sentinel is present.
  Pre-DO.15 files (2019–2025-05-21) contain correct nonzero minima, so the
  placeholder is a DO.15-era writer behavior, not an enterprise constant.
  Exact source-code form (which DO.15 component, whether the FHS AP payload
  changed under the unchanged v01r00 label) is not observable from files or
  public notices.
- **H2 — valid_range exposure: SUPPORTED (necessary, not sufficient).**
  The 2019 widening predates the defect by ~6 years; it explains why only
  power surfaces as a contradiction and why the defect was invisible to
  range-based screening for temperature/area throughout.
- **H3 — wrong pixel population: REFUTED for power; a distinct internal-
  population effect SUPPORTED for area.** No candidate population (P0–P6)
  coherently reproduces reported min+mean+max+count+std; P0 reproduces
  count/mean/max in 306/306 capture records and power std wherever std is
  written (the regression file std -999 fills excepted, §2); corpus-wide,
  power count agreement is implied by zero inconclusive rows under the
  count-mismatch->UNKNOWN gate.
  For area, summaries demonstrably include one internal-sentinel pixel absent
  from stored-present counts in −9 files (§3) — a producer internal-vs-stored
  population difference, quantity-specific.
- **H4 — our decoder defect: REFUTED.** Three independent readers agree
  exactly; synthetic true-zero controls pass; real summary scalars are
  unscaled float32; verbatim `cell_methods` matches the contract population.
  The adjacent-clear condition, if applied by NOAA, would narrow the true
  population and raise its minimum — it cannot manufacture a 0 (superset
  argument), so the unrecomputable assumption biases against the finding.
- **H5 — counting artifact: REFUTED.** Verification-free recounts on fresh
  downloads reproduce both headline rates exactly; the solver-verdict gate
  excludes zero power rows in either window; missing-slot worst-case bounds
  are immaterial (reported-zero ≥ 99.646%).
- **H6 — era/processor-specific bug: SUPPORTED (primary framing).** Onset is
  sharp at the DO.15 deployment minutes (G18 2025-05-21 17:01Z slot; G19
  17:31Z switchover bracketed by the 17:26 correct slot, missing
  17:31–17:51 slots, and 17:56 first-zero slot), identical across G18/G19,
  FDCC/FDCF, and M4/M6. Not GOES-19-specific and not mode-specific.
- **H7 — documented 0-as-sentinel semantics: REFUTED.** No NOAA document
  defines 0 as a summary sentinel (summary `_FillValue` is −999; pre-DO.15
  empty files used −999 throughout); PUG `cell_methods` define the minima
  over the same fire-pixel populations as mean/maximum.

## 8. Residual unknowns and deviations

- The DO.15 CCR list for FHS/the common L2+ writer, and whether the
  `ALG-FHS_v01r00` payload hash changed under an unchanged label, are not
  public. Whether the zero minima were a known DO.15 defect, and in which
  later build (if any) they were fixed, is unknown — Sep-Nov 2026 files
  (the latest corpus here) still exhibit them.
- Empty-file mean/std encoding changed a second time between Jun 2026
  (−999.0 in probed empty files) and Sep 2026 (NaN); July/August 2026 empty
  files were not found in the probed slots, so this secondary change is
  bracketed only to Jun–Sep 2026. Min/max 0.0 leaking is stable across it.
- The regression file's area outlier count (1 for a 7,658.8 m² singleton,
  inside every published area range) is unexplained by PUG/ATBD text; the
  power outlier count is consistent with internal 75–50,000 limits.
- Deviations from protocol: (a) fresh weekly chunks spanned 8 days and
  overlapped one day (deduplicated by key+SHA at merge; §1); (b) saturated-
  mask stratum S6 unfilled because no Mask 11/31 pixels occur in screened
  Sep-Nov grids; (c) Sep-Nov forensics ran on sibling copies proven
  byte-identical to fresh downloads, May/regression on fresh files;
  (d) `ncdump` unavailable locally — h5py + netCDF4 readers used instead;
  (e) systematic sample is deterministic every-100th-by-name, not random;
  (f) the local research study (`research/`, `docs/research/`) had already
  frozen cutoffs at the same instants — treated as corroboration only, with
  all confirmatory evidence above re-derived independently.

## 9. Questions for NOAA (not sent)

Condensed from `evidence/external-deploy/findings.md` §8: the DO.15.00.00
CCR list for FHS and the common L2+ writer; whether the FHS AP/PP payload
hashes changed on 2025-05-21 under the v01r00 label; which component owns
`minimum_fire_*` writing and whether the 0-seeded minimum is a known defect
with a fix build; whether the dynamic-input-container form change is the
direct AP/PP-implementation result and whether FHS input dependencies
changed; the cause of the 2025-05-21 17:30–17:53Z GOES-19 outage and the
fate of slots 17:31–17:51; which other L2+ products changed summary behavior
in DO.15; when the zero-minima behavior was first reported internally.

## 10. Recommendations (deferred to a separate decision)

Report-only scope: these are recorded for a follow-up decision, not
implemented here.

1. Attribute the published May/Sep-Nov 2026 power contradictions to the
   DO.15-era writer behavior (§5–§6) in `docs/FIRE_VERIFICATION.md`, noting
   the pre-2025-05-21 correctness and the exact onset slots.
2. Decide the policy question explicitly: file-declared range (current) vs
   PUG range precedence for in-range zero minima (would reclassify power
   minima as unavailable and clear every post-DO.15 contradiction). Either
   way, the stored-0 phenomenon itself is a producer defect worth reporting
   to NOAA with the regression SHA-256 and onset slots above.
3. Monitor post-DO.15 builds for a fix (first nonzero post-2025-05-21
   minimum would be the signal); the Jun–Sep 2026 empty-mean encoding change
   suggests writer changes are continuing.

## 11. Reproduction

```sh
# Fresh May week + published count (downloads ~1 GB, resumable)
scripts/run_python.sh scripts/fire.py backfill \
  --start 2026-05-25T00:00:00Z --end 2026-05-31T23:59:59Z \
  --cache-dir .cache/fire/may-2026 --out .cache/fire/may-2026/report.json
scripts/run_python.sh scripts/count_power_minima.py .cache/fire/may-2026/report.json

# Key evidence in this bundle (from repo root)
scripts/run_python.sh artifacts/goes19-power-minimum-investigation/recount.py \
  --start 2026-05-25T00:00:00Z --end 2026-05-31T23:59:59Z \
  --out /tmp/recount-may.json artifacts/goes19-power-minimum-investigation/evidence/fresh-may-merged-report.json
scripts/run_python.sh artifacts/goes19-power-minimum-investigation/forensics.py \
  dump .cache/fire/may-2026/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc
scripts/run_python.sh artifacts/goes19-power-minimum-investigation/forensics.py \
  sample artifacts/goes19-power-minimum-investigation/evidence/onset-hourly/G19/OR_ABI-L2-FDCC-M6_G19_s20251411801173_e20251411803546_c20251411804099.nc
cat artifacts/goes19-power-minimum-investigation/evidence/onset-slots-may21.txt
```

## 12. Evidence index

Bundle root: `artifacts/goes19-power-minimum-investigation/`
(scripts: `forensics.py`, `recount.py`, `merge_reports.py`,
`select_sample.py`, `run_captures.py`, `summarize_captures.py`,
`run_fresh_backfills.py`, `onset_hunt.py`, `onset_narrow.py`,
`onset_hourly.py`, `empty_probe.py`).

- Protocol: `protocol.md`
- Fresh reports: `evidence/fresh-may-merged-report.json`
  (count output `evidence/count-power-minima-fresh-may.json`),
  `evidence/fresh-week-01..13-report.json`,
  `evidence/fresh-sepnov-merged-report.json`
- Recounts: `evidence/recount-may-fresh.json`,
  `evidence/recount-sepnov-fresh.json`, `evidence/recount-sepnov-sibling.json`,
  `evidence/audit-goes-window-fresh-sepnov.json`
- Scalar pre-passes: `evidence/scalar-prepass-sepnov-sibling.jsonl` (26,125),
  `evidence/scalar-prepass-may-partial.jsonl`
- Regression: `evidence/regression-dump.json`, `evidence/regression-sample.json`
- Captures: `evidence/sample-manifest.json`, `evidence/sample-captures.jsonl`
  (+ summary txt), `evidence/addendum-may-captures.jsonl`,
  `evidence/systematic-manifest.json`, `evidence/systematic-captures.jsonl`
  (+ summary txt), synthetic controls under `evidence/synthetic/`
- Onset: `evidence/onset-samples.jsonl`, `evidence/onset-narrow.jsonl`,
  `evidence/onset-hourly.jsonl`, `evidence/onset-slots-may21.txt`,
  `evidence/onset-pair-dump-171801.json`, kept boundary files under
  `evidence/onset/`, `evidence/onset-narrow/`, `evidence/onset-hourly/`
- External: `evidence/external-docs/` (PUG/ATBD excerpts, valid_range
  timeline + search log, Read-Mes, timeline samples),
  `evidence/external-sats/` (17 sample files, per-file table, Source.coop
  summary), `evidence/external-deploy/` (DO.15 findings, OSPO notices)
- Empty-encoding probe: `evidence/empty-probe.json`
- Verifier traceability: `evidence/verifier/traceability.json` (sibling
  SHA equality, missing-slot inventory by date, singleton census, std
  relative errors, top-80 saturated screen, area-disagreement census),
  `evidence/verifier/merge-recheck.txt` (3,404 dedup count),
  `evidence/verifier/git-status.txt` (clean tree), 
  `evidence/verifier/verdict.md` (adversarial verification)

Consistency is not ground truth: every statement above concerns arithmetic
inside the files and producer behavior. Nothing here establishes whether any
real-world fire did or did not occur.
