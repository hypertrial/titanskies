# Within-Product Depth — Unchecked Fields Ranked as Next Verification Targets

READ-ONLY investigation. No production code edited. All scripts/evidence in this
directory. Python via `scripts/run_python.sh`.

Samples used (all local, no downloads):
- FDCC: regression file `.cache/fire/may-2026/OR_ABI-L2-FDCC-M6_G19_s20261450936183_...nc`
  + 24 files `.cache/fire/may-2026/files/` (2026 doy145 00:00–01:56) + 4 empty-probe files
  (`artifacts/goes19-power-minimum-investigation/evidence/empty-probe/`) = **29 main files**;
  plus **5 pre-DO.15** files from `artifacts/goes19-power-minimum-investigation/evidence/external-sats/nc/`
  (G16 2019/2021/2025-01, G18 2025-01, G17 2021 — mostly empty/singleton at those slots).
  Script: `fdcc_spot.py` → `fdcc_spot.json`, `fdcc_spot_summary.txt`, `fdcc_preDO15_spot.json`.
- RRQPE: 16 stratified picks from `.cache/rrqpe-audit/files/` (672 files) for full-DN tests +
  scalar-only scan of all 672 for the volume fill pattern. Scripts: `rrqpe_spot.py` →
  `rrqpe_spot.json`, `rrqpe_spot_summary.txt`, `rrqpe_volume_scan.json`.
- GLM: 3 files from `.cache/glm-audit/files/` (22,564 groups, 818 flashes).
  Script: `glm_spot.py` → `glm_spot.json`, `glm_spot_summary.txt`.
- Raw variable/attribute dumps: `dump_vars.py`, `fdcc-regression-vars.txt`,
  `rrqpe-vars.txt`, `glm-vars.txt`.

## 1. Inventory — every stored scalar/field NOT verdict-bearing today

### GOES-19 FDCC (verdict today: per-quantity count/min/mean/max for Temp/Area/Power, `fire-interpretation-v2`)
Not read by the production decoder at all (`ingest/fire/decoder.py` reads only
Mask/DQF/Temp/Area/Power, the 3×{count,min,mean,max} summaries, and outlier counts):
- `standard_deviation_fire_temperature/area/radiative_power` (3 float32 scalars) — **unread**.
- `total_number_of_pixels_with_fires_detected` (int32) — **unread** (only per-quantity counts are read).
- `percent_*` attributes on `Mask` (6) and `DQF` (6) variables — **unread** (see §3b: fractions, not percents).
- `percent_uncorrectable_GRB_errors`, `percent_uncorrectable_L0_errors` — unread; input-loss telemetry, not recomputable from the file.
- `geospatial_lat_lon_extent` attrs, nominal subpoint attrs — unread (projection metadata).
Read and published but **never checked**:
- `fire_temperature_outlier_pixel_count`, `fire_area_outlier_pixel_count`,
  `fire_radiative_power_outlier_pixel_count` — extracted (`decoder.py:330-335`),
  published in scan JSON (`pipeline.py:126`), no rule/solver claim anywhere.
  Long name: "number of pixels … whose value is outside valid measurement range";
  `cell_methods` pin the same contract populations as min/mean/max per quantity.

### GOES-19 RRQPEF (verdict v2: successful count, rain count, maximum)
- `minimum_rainfall_rate`, `mean_rainfall_rate`, `standard_deviation_rainfall_rate` —
  diagnostic-only (computed in `checker.py`, never in verdict; era definition change at DO.15).
- `total_rain_volume` — reader carries `stored_volume`; checker **never compares it**.
  Long name: "sum of rainfall rate for good quality pixels where it is raining (>1 mm h⁻¹)", units mm h⁻¹.
- `rainfall_rate_outlier_pixel_count` — carried in result/evidence, never compared.
- `accounted_rainfall_rate` (=1.0) + `accounted_rainfall_rate_bounds` ([1,100]) and the
  zenith/latitude threshold scalars — policy constants, identical in every sampled file; no claim possible/needed.

### GOES-19 GLM LCFA (verdict today: hierarchy closure + scalar counts)
Reader (`ingest/glm/reader.py`) reads only IDs/parents/counts. Unread arrays:
- Energies: `event_energy`, `group_energy`, `flash_energy` (packed int16, different scales) — diagnostic-only per docs.
- Times: `event_time_offset`, `group_time_offset` (mean), `group_frame_time_offset`,
  `flash_time_offset_of_first/last_event`, `flash_frame_time_offset_of_first/last_event`.
- Centroids: `event_lat/lon`, `group_lat/lon` (energy-weighted mean), `flash_lat/lon`.
- Areas: `group_area`, `flash_area` ("pixels containing at least one constituent event only").
- `group_quality_flag`, `flash_quality_flag`; threshold scalars (`flash_time_threshold` etc.).

### VIIRS AF375 (verdict today: per-class 7/8/9 counts + internal FP_power sum equality)
- `FP_confidence` — pilot diagnostic only (`viirs.confidence` rule: count outside [0,100]); promoted reader does not read it.
- Duplicate (FP_line, FP_sample) record pairs — pilot diagnostic; docs: duplicates surface only via count/FRP equalities.
- Per-record FP_power min/max/mean — computed aggregates, no stored counterpart in granule (docs pin this).
- Non-fire mask class counts (computed in `counts`, only 7/8/9 claimed).
- Other per-record fields in real granules (background BTs, lat/lon, …) are not read by pilot or promoted reader;
  **no VIIRS granules exist locally** (`.cache` has none) so no spot-test was possible.

### IMERG V07 (verdict today: daily accumulation bound; monthly interval-only)
- Monthly claim is verdict-bearing but weak by design: feasibility for *some* ratio in [1/5, 3] — no tighter claim is decidable (calibration ratio is not in the files).
- Unavailable/negative cell counts — diagnostics.
- Non-precipitation granule fields (probability/random-error variables in real files) — reader reads only `precipitationCal`/`precipitation`.

### Landsat C2 L2 (verdict v2: QA_RADSAT reserved bits only)
- `CLOUD_COVER` gap — diagnostic (adjudicated quantity mismatch, 480-scene audit).
- `CLOUD_COVER_LAND` (MTL) — not read by any checker; same CFMask-vs-QA mismatch applies (see §4 rejects).
- QA_PIXEL bit counts (dilated-cloud, cloud, clear-bit mismatch count) — record fields, not verdicts.
- QA_RADSAT per-band saturation counts + terrain-occlusion count — record fields, not verdicts.
- Matched-L1 saturation claim (`check_saturation_against_l1`) — implemented, synthetic-tested, **not promoted** (no anonymous L1 mirror).

### Sentinel-2 L2A (verdict today: 10 SCL class percentages, classes 2–11)
- `CLOUDY_PIXEL_PERCENTAGE` — diagnostic only (Level-1C cloud mask field, not SCL).
- `SNOW_PIXEL_PERCENTAGE` — dropped by reader (also L1C).
- Classes 0/1 have no published percentages (they are the excluded denominator).

## 2. Spot-tests (top 3)

### (a) FDCC `standard_deviation_*` — population, not sample; area needs the clipping interval

Recomputed over the contract populations (Temp/Area: Mask 10/30, DQF 0, present;
Power: Mask 10/13/14/30/33/34, DQF 0, present), exact `Fraction` decoded values.
Main sample: 24 files with n>1 and a non-fill stored std per quantity.

| Quantity | stored vs **population** std (n>1, 24 files) | stored vs **sample** std |
|---|---|---|
| Temperature | median rel diff **+4.0e-6**, max abs **1.6e-4** | median **−5.7e-2** |
| Area | median **+6.2e-3**, max abs **8.5e-2** | median **−5.2e-2** |
| Power | median **+5.9e-9**, max abs **4.9e-7** | median **−3.0e-2** |

- **Population-vs-sample discriminator is decisive**: sample std is off by −3…−6% (exactly the
  √(n/(n−1)) factor at these n), population matches to float32/packing scale for Temp/Power.
  Prior corpus work (power, n=196) found median rel 2.1e-7 — reproduced here.
- **Area deviations are explained by packed-interval clipping, not a different population.**
  Worst file (`s20261450116183`, rel +5.9%): 5 of 12 contract area pixels sit at DN 0
  (decoded 4000.0 = add_offset; internal interval [0, 4030.5]). Substituting internal values
  nearer 0 for those five 4000s raises the std in the stored direction. The two largest
  deviations (+8.5%, −2.8%) are exactly the two files with one eligible-but-missing area pixel
  (the internal −9 sentinel population already known from the power-minimum investigation:
  stored area count = present+1 there).
- **Singleton/empty behaviour is era-unstable — a claim must go UNKNOWN at n≤1:**
  - Regression singleton (2026): Temp std = 7.63e-06 (≈0, =2⁻¹⁷), Area/Power std = −999 fill.
  - Pre-DO.15 singletons (G16 2019, G18 2025-01): all three stds = 0.0, no fill.
  - Empty files: std = −999 in 2025/early-2026 samples, **NaN** in 2026 doy-252 empty-probe files.
- Std over the non-outlier (PUG-range) subset is falsified for Temp/Power
  (median rel +0.71 / −0.072 vs stored) — std is over the **full** contract population.

Decidability: **envelope-decidable**. For Temp/Power a tight envelope exists
(packing half-step propagated through std ≤ half-step, plus float32 ulps — the
Lipschitz bound |std(x+δ)−std(x)| ≤ max|δ|). For Area the envelope must use the
full pixel-interval box (DN-0 pixels: [0, decoded+half-step]; DN-65530: upper-clipped),
i.e. an achievable-variance interval over sum/sumsq ranges — wider, but still decidable
in exact DN-integer arithmetic (see sketch note in §4). n≤1 or count/population mismatch → UNKNOWN (mirrors the existing mean guard).

### (b) FDCC `total_number_of_pixels_with_fires_detected` and outlier counts

**Fires detected.** Stored value equals the Mask-histogram count of
{DQF=0 ∧ Mask ∈ 10–15,30–35} in **34/34** files (29 main + 5 pre-DO.15).
It equals the stored power count in only 2/29 main files (different population — power
excludes Mask 11/12/15/31/32/35 classes). Caveat: in all 34 files the DQF=0-fire count and
the any-DQF fire-class count are *identical* (fire-class pixels in these scenes are all DQF 0),
so the sample cannot discriminate "good quality only" (what `cell_methods` says) from
"any DQF". Effort-S exact claim, definition pinned by cell_methods text.

**Outlier counts vs candidate definitions** (contract population, present pixels):

| Quantity | Stored pattern | vs PUG ranges [T 600–1200 K, A 4000–4×10⁶ m², P 75–50000 MW] |
|---|---|---|
| Power | varies per file | **matches 25/25 main + 3/3 pre-DO.15 nonempty files, exact** |
| Temperature | **0 in 25/25 main** (and in the pre-DO.15 singleton) | falsified: 4–10 pixels/file below 600 K (minima 409–495 K; one file max 1628 K > 1200) yet stored 0 |
| Area | **== stored area count in 25/25 main + 2/2 pre** (incl. the present+1 sentinel files: 8 and 5) | falsified: 0 pixels/file outside [4000, 4×10⁶] (values 4000–463,240) yet stored = all of them |

- Power outlier = count outside **75–50000 MW** (the PUG/parm limits, *not* the file's
  widened summary valid_range [0, 200000]). Power is stored float32 unscaled, so the count is
  exact-integer decidable up to pixels within half an ulp of a boundary.
- Area "every pixel is an outlier" fits a **units mismatch**: parm limits plausibly stored as
  [0.004, 4] (km², the PUG requirements-table range) while pixel values are in m² (≥4000 > 4 ⇒ all out).
- Temperature "always 0" fits parm limits strictly wider than [600,1200] (sample spans
  [409, 1628] with zero outliers) or a dead counter; mechanism not identifiable from the file.
- Both patterns pre-date DO.15 (present in 2019/2025-01/2021 samples) — **not** DO.15 casualties.

Bonus discovery — **Mask/DQF `percent_*` attributes**: despite the name they store *fractions*
over **produced pixels** = count(Mask≠40) (= 3,702,838 in every sampled CONUS file), not over the
3,750,000-pixel grid. All 12 attributes reproduce as `#(class)/#(Mask≠40)` to ≤5e-8 relative
(float32 storage rounding) in 5/5 files tested in full. Exact-count decidable today.

### (c) RRQPE `total_rain_volume` — a rate sum over rain pixels; numeric only pre-DO.15

The long_name/units settle the form: *"sum of rainfall rate for good quality pixels where it is
raining (>1 mm h⁻¹)"*, units **mm h⁻¹** — it is **not** pixel-area-weighted (no area, no time
factor; a fixed-grid area model would be both unnecessary and wrong here).

Exact DN-histogram sums over candidate populations (16 picks; 6 numeric pre-DO.15 files):

| Candidate population | Result (6 pre-DO.15 files) |
|---|---|
| **good ∧ DN≥656 (rate>1), uncapped** | **rel diff −1.2e-5 … +3.1e-5; abs diff ≤ 0.42 × (n·scale/2 quantization bound)** — match |
| good ∧ 1<rate<100 | off by +0.17% … +25% — falsified (no 100 cap) |
| good ∧ rate>0 (all/positive variants) | off by ~1–3% — falsified |
| any-DQF rain | off by 9–31% — falsified |

So the volume *is* DN-decidable (envelope): each DN carries ±½ packing step (0.000763 mm/h),
worst-case aggregate ±n·step/2 (≈200–290 mm/h at n≈3×10⁵; observed diffs 6–120, i.e. ≤0.42×bound),
plus a float32 accumulation term that a production claim must model IMERG-style from the actual
partial sums. Observed relative diffs ≤3.2e-5.

**Era pattern (all 672 cached files, scalar scan):**
- **Numeric: 144 files**, 2025 doy015 → doy135 in the sample frame (last numeric
  `s20251351830211`, first fill `s20251610300211` — bracket consistent with the DO.15
  2025-05-21 ~17:50Z switch pinned densely in the moments-impact investigation).
- **−999 fill: 416 files**, from 2025 doy161 through 2026 doy166.
- **NaN: 112 files**, from 2026 doy191 through doy288 — a *second* sub-era (writer change
  between the doy166 and doy191 samples, Jun–Jul 2026) that the prior investigation did not isolate.
- `spatial_resolution` ("2km"→"2.0km at nadir") marks the DO.15 cut perfectly but not the −999→NaN sub-era.

**RRQPE outlier count**: no candidate fits. Stored counts exceed the DN≥65530 (rate≥100,
clipped-cap) count by factors 1.7×–36× (e.g. stored 1291 vs cap count 36), and no single rate
threshold fits across files (stored 3928 sits between >50:5970 and >70:2491 in one file, while
in another stored 1291 exceeds the >50 count of 599). The >100 population is destroyed by DN
clipping at 65530, and the stored count apparently includes pre-clipping internal values.
**Not decidable from stored DN/DQF.**

### GLM spot-checks (bonus, 3 files)

- **Energies**: `|stored group − Σ decoded events| ≤ n·(event step)/2 + (group step)/2`
  (offsets are identical 2.8515e-16 J at all three levels) passes **22,564/22,564 groups** and
  **818/818 flashes**; worst diff/bound = 0.99. Median rel diffs 0.21–0.85% (event→group).
  The envelope is tight — consistent with round-to-nearest packing of internal sums, falsifiable.
- **Flash first/last times**: exact-packed min/max matches 256/265 flashes in file 1; all 9
  misses are off by exactly **1 packed step** (0.38 ms) → ±1-step envelope-decidable.
  Group mean time: stored − mean(packed events) ∈ [−0.67, +0.67] steps → ±1-step envelope.
  (Unsigned int16 handling is essential; signed reading manufactures false misses.)
- **Group/flash area**: naive candidate `stored packed == #distinct (event_lat,event_lon) packed
  pairs` fails **0/22,564** — area is a physical-area sum over detector pixels, not a distinct-pair
  count on the fine lat/lon grid. Not decidable without a pixel-footprint geometry model.

## 3. Decidability summary for the top candidates

| # | Candidate | Class | Tolerance model |
|---|---|---|---|
| 1 | FDCC area outlier count | envelope-exact (integer) | stored ∈ [certain-out, certain-out + interval-straddlers] vs in-file valid_range [4000, 4×10⁶]; DN-0 interval [0,4030.5] straddles 4000 |
| 2 | FDCC temperature outlier count | envelope-exact (integer) | same construction vs [600,1200] K |
| 3 | FDCC std_deviation_* (×3) | envelope | population std; pixel-interval box for variance (Temp step 0.0549 K, Area 60.98 m², Power float32 ulp) + float32 ulp of stored; UNKNOWN at n≤1 |
| 4 | RRQPE total_rain_volume | envelope | ±n·scale/2 quantization + IMERG-style float32 accumulation bound over actual partials; fill/NaN → UNKNOWN (era defect reported separately) |
| 5 | FDCC Mask/DQF percent_* attrs (×12) | envelope-exact | exact integer counts / #(Mask≠40), ±½ float32 ulp of stored fraction |
| 6 | FDCC total_fires_detected | exact integer | = #{DQF0 ∧ Mask∈10–15,30–35} per cell_methods |
| 7 | FDCC power outlier count | exact integer* | outside [75,50000] MW; *±half-ulp boundary pixels ambiguous vs pre-storage floats |
| 8 | GLM group/flash energies | envelope | n·esc/2 + gsc/2 (resp. flash) triangle bound on internal sums |
| 9 | GLM flash first/last + group mean times | envelope | ±1 packed step (3.8e-4 s), unsigned-correct |
| 10 | VIIRS FP_confidence range / duplicate pairs | exact integer | range [0,100]; duplicates == 0 (semantics unconfirmed — needs granules) |

Rejected as **not decidable** from stored data: RRQPE outlier count (§2c); GLM areas
(geometry model needed, effort L); Landsat `CLOUD_COVER_LAND` (CFMask percentage over a land
denominator that no same-package quantity reproduces — the adjudicated CLOUD_COVER mismatch);
Sentinel-2 `CLOUDY/SNOW_PIXEL_PERCENTAGE` (Level-1C fields, absent from the SCL package);
IMERG monthly beyond [1/5,3] (calibration ratio hidden); FDCC `percent_uncorrectable_*`
(input loss not in file); RRQPE minimum (smallest positive *float*, DN 0 mixes zero/positive — already established).

## 4. Ranking (yield × decidability × effort × consumer impact)

Consumer-impact evidence follows `docs/FINDINGS.md`: FDCC/RRQPE summary scalars have **no known
downstream consumers** (dead/latent — impact is archival + latent-misuse, as with the power minimum),
whereas GLM energies/times and VIIRS confidence are primary data that operational/science users consume.

| Rank | Candidate | Yield (P(real contradiction in archive)) | Effort | Decidability | Consumer impact if broken |
|---|---|---|---|---|---|
| **1** | **FDCC area outlier count** vs [4000,4×10⁶] | **~certain** — falsified in 27/27 nonempty sampled files (stored = full count) | **S** (decoder already extracts it) | envelope-exact integer | Low observed / latent (dead scalar class, cf. power-min census); archival integrity high — likely units bug (km² limits vs m² values) |
| **2** | **FDCC temperature outlier count** vs [600,1200] | **~certain** — falsified 25/27 (stored ≡ 0) | **S** (same machinery as #1) | envelope-exact integer | Low observed / latent; mechanism unknown ⇒ adjudication risk ("parm limits wider than PUG") |
| 3 | FDCC `standard_deviation_*` ×3 | Temp/Power: low (≤1.6e-4 / ≤5e-7 rel in sample). **Area: medium** — naive decoded-pop claim falsified (≤8.5%); interval-box claim untested at scale, sentinel-missing files (2/24) would go UNKNOWN | M (variance interval arithmetic; DN-space sumsq) | envelope | Low (unread scalar; but TitanSkies would be first to check it) |
| 4 | RRQPE `total_rain_volume` (numeric files) | Numeric claim: low (passes 6/6, ≤3.2e-5 rel). **Era break: certain** — fill/NaN in 528/672 cached files post-DO.15 | S–M (DN histogram sums exist; add rain-pop sum + accumulation bound) | envelope | Low observed (moments-impact census: no scalar consumers); the fill pattern is a certain DO.15 casualty worth sealing |
| 5 | FDCC `percent_*` attrs ×12 | Low (12/12 attrs match ≤5e-8 in 5 files) | S–M (full-grid Mask/DQF histogram in existing chunk loop; attrs are variable attributes, not variables) | envelope-exact | Low–latent (generic catalogs copy attrs — the FINDINGS "Min 0 band extent" pathway) |
| 6 | FDCC `total_fires_detected` | Low (34/34) — but sample cannot discriminate DQF0 vs any-DQF; first DQF≠0 fire-class file decides | S | exact integer | Low–medium (headline count name; catalogs may copy it) |
| 7 | FDCC power outlier count [75,50000] | Very low (28/28 nonempty match) | **S** — third subclaim of #1/#2 machinery | exact integer (±½ulp boundary) | Low |
| 8 | GLM group/flash energies | Low (22,564/22,564 groups, 818/818 flashes within envelope; worst ratio 0.99) | M (reader extension; per-group sums; scaled-integer Lean line) | envelope | **Medium–high** — radiant energies are consumed science data, unlike the GOES scalars |
| 9 | GLM flash/group times (±1 step) | Low (envelope passes; exact-packed fails ~4% of flashes by 1 step) | S–M (unsigned care) | envelope | Medium (timing is primary GLM data) |
| 10 | VIIRS `FP_confidence` range + duplicates | Unknown — **no local granules to spot-test** | S after data pull (Earthdata token needed, cf. audit script) | exact integer | Medium (confidence filters FIRMS retrievals) |

### #1 implementation sketch — FDCC outlier counts (area + temperature, power as third subclaim)

**Claim statement** (per file, contract populations exactly as today's min/mean/max):
for quantity q with internal/outlier range R_q, let C_q = eligible pixels (contract masks,
DQF 0) with a present value, each carrying its production interval [lo,hi] (packed: decoded
±½step, with DN-0 lower-clipped interval [0, decoded+½step] and DN-65530 upper-clipped per
`decoder.py` classification; Power: float32 ±½ulp). Define
`certain_out = #{lo > R_hi or hi < R_lo}`, `straddle = #{interval meets R boundary}`.
Stored `*_outlier_pixel_count` is SAT-consistent iff
`certain_out ≤ stored ≤ certain_out + straddle`; stored > certain+straddle (or < certain) is UNSAT.
Ranges: **Area R = file's own summary `valid_range` for `minimum_fire_area` = [4000, 4×10⁶] m²**
(also the PUG requirements range); **Temperature R = [600, 1200] K** (same source);
**Power R = [75, 50000] MW** (PUG Vol.5 §5.20.5 parm limits — deliberately *not* the file's
widened [0, 200000], with the version bump documenting why, mirroring the existing
"file's ranges govern" discussion for the power minimum).
Empty C_q: stored must be 0 for SAT (observed 0/0/0 in empty probes), else UNSAT as a
numeric claim over an empty population (reported separately, per house style).

**Why this is the right #1**: in the spot sample the area subclaim is already falsified in
27/27 nonempty files (stored = |C| ≫ certain+straddle whenever any non-DN0 pixel exists) and
temperature in 25/27 — formalizing converts two certain provider defects (area: probable
km²-vs-m² units bug in parm/code; temperature: dead counter or wider parm limits) into sealed,
replayable evidence at S effort, reusing the decoder's existing `outlier_counts` extraction and
population machinery. Expected promotion outcome mirrors the power minimum: UNSAT verdicts with
the ranges stated as the versioned assumption, not a silent pass.

**Z3 encoding**: three Int variables (`certain_out`, `straddle`, `stored`) per quantity with the
two inequalities — same aggregate style as `ingest/glm/checker.py`. SMT-LIB exported on decided results.

**Lean feasibility**: trivial. One line per quantity:
`FDCCOUT1 <certain_out> <straddle> <stored>` → SAT iff `certain_out ≤ stored ≤ certain_out+straddle`,
UNKNOWN iff a `−1`/missing token is present, `error` on malformed input — decidable by integer
comparison in the existing `titanskies_*` executable pattern (cf. `GLM1`/`RADSAT1` lines).
No scaling needed: all counts are small integers computed exactly in Python `Fraction` arithmetic.

**Tolerance model**: none beyond the interval-straddle band — counts are integers, and the only
ambiguity is pixels whose packing interval crosses R (counted in `straddle`, widening the
acceptance interval). Float32-stored Power: interval = ±½ ulp at the pixel value.

**Guard rails** (house style): count/population mismatch (stored per-quantity count ≠ |C|,
e.g. the internal −9 sentinel files where stored count = present+1) makes the subclaim UNKNOWN,
not UNSAT — area verdicts in those files wait on the sentinel population question, exactly as
mean/max already behave. Provenance gate: FDCC has no supplier-checksum gate today (S3 ETag is
not currently recorded for fire); if one is added, reuse the Landsat key set.

**Effort**: S — decoder already returns `outlier_counts`; `_recompute` gains per-quantity
certain/straddle counts from `eligible_values` intervals; one contract v3 subclaim block,
one validation rule per quantity (or reuse FIRE-VAL-014 style), evidence kind unchanged,
Lean line + differential tests mirroring GLM's.

## 5. Evidence index (this directory)

- `fdcc_spot.py` / `fdcc_spot.json` / `fdcc_spot_summary.txt` — FDCC std/outlier/fires tests, 29 main files
- `fdcc_preDO15_spot.json` / `fdcc_preDO15_summary.txt` — same tests, 5 pre-DO.15 files (singleton/empty behaviour)
- `rrqpe_spot.py` / `rrqpe_spot.json` / `rrqpe_spot_summary.txt` — volume population tests (16 picks) + outlier candidates
- `rrqpe_volume_scan.json` — scalar-only volume/era scan of all 672 cached RRQPE files
- `glm_spot.py` / `glm_spot.json` / `glm_spot_summary.txt` — GLM energy/time/area spot-checks (3 files)
- `dump_vars.py`, `fdcc-regression-vars.txt`, `rrqpe-vars.txt`, `glm-vars.txt` — raw variable/attribute inventories
