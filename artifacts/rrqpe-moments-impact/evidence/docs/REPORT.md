# Adversarial test of the RRQPE moments definition-change claim

Claim under test (`docs/RRQPE_VERIFICATION.md:59-73,100-103` of titanskies):
GOES-19 RRQPEF stored mean/std/min silently changed definition mid-2025
(positive-rate pixels Jan–May 2025 → all good pixels after; Jun 2025 mixed;
no in-file discriminator).

Verdict in one line: **core adjudication (mean/std population switch) is
robust and cannot be refuted — but three details in the docs claim are wrong
or overbroad: (1) the switch is not "Jun 2025 mixed", it is razor-sharp at the
DO.15 deployment on 2025-05-21 (G19 17:31Z / G18 17:01Z); (2) "no in-file
discriminator" is literally false — `total_rain_volume` flips from numeric to
its -999 fill value at exactly the same file boundary in every sampled file;
(3) the minimum does not cleanly follow the mean/std switch.** "Silent" also
needs qualification: the DO.15 deployment was announced three times by OSPO,
but no announcement mentions RRQPE, rainfall statistics, or the volume change.

All artifacts named below are in this directory (`evidence/docs/`).
No production code was modified.

---

## 1. Documented definition — PUG Vol. 5 v2.5 and v3.0 (§5.17)

Sources: v3.0 local copy
`artifacts/goes19-power-minimum-investigation/evidence/external-docs/pug-vol5-v3.txt`
(Effective Date: September 11, 2025, 416-R-PUG-L2 Plus-0349 Vol 5, Version 3.0);
v2.5 downloaded from
https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v2.5.pdf
(June 20, 2024). Excerpts: `pug-vol5-v3-sec5.17-excerpt.txt`,
`pug-v2.5-sec5.17.1.txt`, `web/pug-vol5-v2.5.txt`.

### 1.1 The prose definition (identical in v2.5 and v3.0)

v3.0, §5.17.1 (txt lines 20924–20927; same words in v2.5):

> "Note that the total rain area (total_pixels_with_rain variable) and total
> rain volume (total_rain_volume) variables are based on good quality pixels
> and rain rate being greater than 1 mm/h; **the remaining rain statistics
> are based on good quality pixels and rain rate (RRQPE variable) being
> between 0 and 100 mm/h (exclusive).** These statistics are calculated using
> good quality pixels."

Adversarial reading: "between 0 and 100 mm/h (exclusive)" is genuinely
ambiguous. Read with "(exclusive)" applying to both endpoints it *is* the
positive-only population (0 < rate < 100) that the pre-May-2025 files
implement. Read with "(exclusive)" applying only to 100 it is the all-good
population the post-2025-05-21 files implement. **No PUG version documents
"positive-only" in so many words, but the "(exclusive)" wording is a textual
basis on which the old implementation could claim conformance.** The docs
claim ("stores mean/std over positive-rate pixels … while files from
mid-2025 onward store them over all good pixels") does not mention that the
 governing prose can be read either way.

### 1.2 The table definition contradicts both readings (both versions)

Table 5.17.6-2 (identical in v2.5 and v3.0), verbatim key rows:

- `accounted_rainfall_rate` — "threshold rainfall rate for including pixel
  in image statistics", **value = 1.0**; `accounted_rainfall_rate_bounds`
  **value = 1.0 100.0** — "rainfall rate range for including pixel in image
  statistics". This suggests the statistics population is rate ∈ [1, 100],
  which matches **neither** era's stored mean (see §3: rain>1 mean is off by
  0.53–0.86 mm/h, ~350–570× the check envelope).
- `minimum_rainfall_rate` / `maximum_rainfall_rate` / `mean_rainfall_rate`:
  long_name "minimum/maximum/mean rainfall rate", `_FillValue -999.0`,
  **`valid_range 1.0 100.0`**, units mm h-1.
- `standard_deviation_rainfall_rate`: "standard deviation of rainfall rate
  values", `_FillValue -999.0` (no valid_range row in the table).
- `cell_methods` for min/max/mean/std (and for `total_rain_volume`,
  `rainfall_rate_outlier_pixel_count`):
  "accounted_rainfall_rate: sum latitude: sum quantitative_local_zenith_angle:
  sum solar_zenith_angle: sum t: sum area: **mean** (interval: 0.000056 rad
  comment: good quality pixels only) **where rain**" — the string ends at
  "where rain" in the PUG table and in the actual files (see §3.4); it is
  truncated/never completed, and does not state a rate threshold.
- `total_pixels_with_successful_retrieval`: cell_methods "… area: sum
  (interval: 0.000056 rad comment: good quality pixels only)".
- `total_pixels_with_rain`: long_name "number of good quality pixels where
  it is raining (i.e., where rainfall_rate is > 1 mm h-1)".
- `total_rain_volume`: long_name "sum of rainfall rate for good quality
  pixels where it is raining (i.e., where rainfall_rate is > 1 mm h-1)",
  `_FillValue -999.0`.
- `rainfall_rate_outlier_pixel_count`: long_name "number of rainfall rate
  pixels whose value is outside valid measurement range"; cell_methods
  "… comment: good quality pixels **whose values are outside valid
  measurement range only**) where rain".
- Primary variable `RRQPE`: valid_range 0 65530, scale_factor 0.00152602,
  add_offset 0, `_FillValue 65535`. Hence DN ≥ 65530 ⇔ rate ≥ 100 mm/h
  (65530 × 0.00152602 = 99.999…), and DN ≥ 656 ⇔ rate > 1 mm/h
  (656 × 0.00152602 = 1.0011; 655 × scale = 0.9995). These match the
  checker's `dn_rain_min=656`, `dn_outlier_min=65530`.
- DQF valid_range 0 127 (Table 5.17.6.1); DQF=0 is the good-quality value
  used throughout.

So the PUG is internally inconsistent in both versions: prose §5.17.1
(0–100 exclusive, ambiguous) vs. `accounted_rainfall_rate[_bounds]` = 1.0 /
[1.0, 100.0] and moments `valid_range` = [1.0, 100.0] (suggesting ≥1 mm/h)
vs. truncated cell_methods ending "where rain". **Neither the positive-only
nor the all-good population is uniquely documented; the ≥1 population that
the table metadata literally implies is implemented by neither era.**

Note also the post-transition files violate `valid_range 1.0 100.0` for
minimum and mean (stored min 0.0, mean ≈0.12 in July 2025 files) — the
metadata was not updated when the implementation changed. The same
`valid_range 1.0 100.0` was already violated pre-transition (stored min
≈0.00026, mean 8.44 is in range but min is not).

### 1.3 Revision history — was the change documented retrospectively?

PUG v3.0 Document Change Record (txt lines 146–155):

> "3.0 CCR-03895 09/11/2025 Numerous — Placed under GOES-R Program control.
> Updated many product data fields and descriptions for enterprise algorithm
> updates and changes made through PR.15.01.00. Broad changes to fix L2+
> inconsistencies between algorithm sections and appendix information.
> Deleted Section 5.31 Ice Motion. Deleted Section 4.3 Global
> Latitude/Longitude Grid. Updated Figure 3.0 Level 2+ Algorithm Precedence
> Network."

v2.5 entry (CCR-03856, 06/20/2024) mentions only new sections and "Various
updates throughout". A full-text search of PUG v3.0 for `PR.15` returns only
the change-record line above; there is **no RRQPE-specific revision entry,
and §5.17.1's statistics sentence is word-for-word identical in v2.5
(2024-06-20) and v3.0 (2025-09-11)**. So the May-2025 implementation change
was **not** documented retrospectively in PUG v3.0: v3.0 neither changed the
prose to match the new all-good behaviour unambiguously, nor acknowledged
the old behaviour. (The "(CCR-03893)" tags on some §5.17 rows in v3.0 — e.g.
candidate note, `percent_*_qf` variables, ATBD link — are formatting/
ownership edits, not statistics-definition edits; the moments rows carry no
CCR tag.)

### 1.4 ATBDs

The Baseline ATBD cited by the PUG (ATBD_GOES-R_Rainrate_v2.6_Oct2013.pdf,
downloaded to `web/`, text in `.txt`) and the Enterprise ATBD
(ATBD_Enterprise_Rainfall_Rate_v3_2020-07-10.pdf, `web/`) were searched for
"mean rainfall", "minimum", "outlier", "image statistics", "accounted".
Neither defines the image-statistics population; the only "standard
deviation" hits are regression predictor/target statistics in the algorithm
description. **The ATBDs are silent on mean/std/min populations** (negative
finding, reproducible from the saved `.txt` files).

### 1.5 GOES-19 Read-Mes

- Beta Read-Me, 2024-10-24 (`web/G19_RRQPE_Beta_ReadMe_2024-10-24.txt`):
  "The GOES-19 Advanced Baseline Imager (ABI) L2+ Rainfall Rate (RR) / QPE
  product was declared Beta Maturity on October 1, 2024. The Beta
  certification of the ABI L1b and Cloud and Moisture Imagery (CMI) flows
  down to the ABI L2+ products because **the same algorithm is running with
  GOES-16 and GOES-18**." No statistics-population definition; known issues
  list does not mention moments.
- Provisional Read-Me, 2025-02-13 (`web/G19_RRQPE_Provisional_ReadMe_2025-02-13.txt`):
  PS-PVR held 2025-02-05 declared Provisional maturity; product "assigns each
  earth-navigated pixel a rainfall rate ranging from 0 to 100 mm/h"; directs
  users to PUG Vol. 5 for format. Known issues (fixed coefficients / false
  rain over cold land, IR limits, no sub-cloud evaporation — "addressed in
  the Enterprise version … which will replace the current operational
  Baseline version in the coming months") contain **nothing about image
  statistics, moments, or total_rain_volume**.

---

## 2. Announcement hunt and deployment alignment

### 2.1 OSPO messages Apr–Aug 2025

OSPO message indexes are not listable as static HTML (directory requests
return the site shell); messages were located by web search and fetched
directly (`web/MSG_*.html`). Findings:

- **DO.15.00.00 was announced three times**: 2025-04-30 1315Z
  (`MSG_20250430_1315.html`), 2025-05-05 1849Z (`MSG_20250505_1849.html`),
  and implementation day 2025-05-21 1515Z (`MSG_20250521_1515.html`):
  "This software release will go live today at **1701 UTC for GOES-18 and at
  1731 UTC for GOES-19**." Products impacted: "GOES-18 & GOES-19 ABI L1b,
  ABI L2+, and SpWx L1b products". The complete ABI L2+ change list is:
  (1) new default global snow mask backup; (2) **"Implementation of
  creation, versioning, and distribution of algorithm packages (APs) and
  parameter packages (PPs)"**; (3) make permanent PR.14.01 changes (LSA &
  BRF updates and DQF definition changes, GOES-19 cloud-mask LUT, COMP DQFs,
  GOES-19 AOD coefficients/subpoint longitude, NCCF intermediate products).
  **RRQPE, Rainfall Rate, QPE, rain statistics, mean, and total_rain_volume
  are not mentioned anywhere in any of the three messages.**
- 2025-03-03 (`MSG_20250303_2131.html`, "Termination of Legacy GHE"):
  announces retirement of the legacy Global Hydroestimator PDA products in
  favour of the **Enterprise Rain Rate algorithm in NCCF** (running since
  2024-11-07), distributed as `RRQPEF_v1r1_(g16|g18)_…`. This is a *different
  distribution* (NCCF/PDA Enterprise product) from the baseline
  `ABI-L2-RRQPEF` (`OR_ABI-L2-RRQPEF-M6_…`) stream TitanSkies audits; it does
  not announce any change to the baseline product's statistics. (For
  precedence context: NESDIS's 2026 retirement notice for the baseline
  product states the Enterprise product "has been active at NESDIS since
  June 20, 2024" via PDA, while the baseline `ABI-L2-RRQPEF` remained the
  operational GS product — i.e. two coexisting RRQPE-named products.)
- June 2025 messages found (2025-06-01 0020Z delivery anomaly,
  `MSG_20250601_0020.html` per search result; 2025-06-17 solar calibration
  scan, `web/MSG_20250617_1624.html`) contain no RRQPE/deployment content.
  No DO.16 or other L2+ deployment announcement for Jun–Aug 2025 was found;
  DO.15 itself notes its MPS-Hi fix is "part 1 of a 2 part solution, the
  second part will be delivered in DO.16" (no date given).

**Announcement verdict:** the *deployment* (DO.15) was announced, including
the AP/PP implementation that is the plausible vehicle for the stats-code
change. The *RRQPE statistics/volume change itself* was announced nowhere
found — not in OSPO messages, not in the G19 Beta/Provisional Read-Mes, not
in PUG v2.5 or v3.0 revision history, not in either ATBD. "Silent" is
therefore correct about the change, incorrect if read as "undeployed/
unannounced build": it rode inside an announced build whose product-specific
change list omits RRQPE entirely.

### 2.2 Deployment alignment — pinpointed to DO.15 go-live, not June

TitanSkies' sampled frames (15th and 10th of each month) bracket the switch
too coarsely to date it. I classified one 03Z file per day from S3
(`noaa-goes19`, `ABI-L2-RRQPEF/2025/<DOY>/03/…`, ~1.4 MB each; results in
`transition-daily-scan.json`): POS every day DOY 136–141 (2025-05-16 …
2025-05-21 03Z), ALL every day DOY 142–160 (2025-05-22 … 2025-06-09). Then
every file on 2025-05-21 from 12Z to 23Z (`transition-may21-scan.json`):

- 12:00–17:20 scans: POS (DN-positive mean matches stored to ≤1.6e-04;
  all-good off by 5.7–6.2), `total_rain_volume` numeric (~1.9–2.1e6).
- **17:30 scan file** (`…s20251411730205_e20251411730205_c20251411745498.nc`,
  creation delayed to 17:45:49Z): still POS for mean (dpos=5.0e-05), but
  `total_rain_volume=7210.4` (near-empty) and `minimum_rainfall_rate=0.9156`
  — a straddle/deployment artifact file, DN-derived all-good mean off by
  1.72 (neither population fits well is false: POS fits; the odd scalars
  mark the switch in progress). The 17:40 file is absent from the bucket.
- 17:50 scan onward: ALL (dall ≤4e-06), volume = -999.0, through 23:50.

G19 DO.15 go-live was 1731Z. The first post-go-live complete files (17:50
scan) are ALL; the last pre-go-live files (17:20 scan) are POS. **The switch
is at DO.15 go-live to within one 10-minute scan.**

G18 behaves identically at its own go-live (1701Z): 2025-05-21 17:00 scan
POS, 17:10 scan onward ALL, volume flips to -999 at the same boundary
(classified from `noaa-goes18`; files listed in the session log, not saved).

**Alignment verdict: exact DO.15 alignment for both satellites. There is no
June deployment involved, and June is not "mixed" in any sampled sense:**
all 16 withheld-frame files on 2025-06-10 (DOY 161) and all 16 discovery
files on 2025-06-15 (DOY 166) are ALL for mean/std (`june-classification.json`;
also `summary.json`/`summary-withheld.json` in `.cache/rrqpe-audit/:`
2025-06 mean=SAT 16/16 in both frames). The docs sentence "the transition
month (2025-06) is mixed" appears to be an artifact of monthly sampling: the
transition fell on 2025-05-21, so calendar June is uniformly post-change and
calendar May is the mixed month (POS through 17:20Z on the 21st, ALL after).

---

## 3. Adversarial recompute — could the adjudication be an artifact?

Method: read DN/DQF unscaled and stored scalars exactly as
`ingest/rrqpe/reader.py` does (float32 `scale_factor`; here
scale=0.0015260200016200542, offset=0 in every tested file), compute float
moments (population std) over candidate populations in DN space, compare to
stored. Checker envelope (`ingest/rrqpe/checker.py`): one packing step
(0.00152602) + one float32 ulp of the stored value. Candidate DN thresholds:
rate>0 ⇔ DN≥1 (but *float*>0 also includes some DN=0 pixels, §3.2);
rate>1 ⇔ DN≥656; rate<100 ⇔ DN≤65529.

### 3.1 Candidate-population table (3 early-era files; full data `recompute-picks.json`)

Stored values and candidate means (mm/h). "d" = candidate − stored.

| File (G19) | Stored mean / std | all-good <100 (dmean) | **DN>0 <100 (dmean)** | rain>1 <100 (dmean) | all-good all-rates | DN>0 all-rates |
|---|---|---|---|---|---|---|
| 2025-01-15 00Z | 8.444230 / 13.710144 | 0.123782 (**−8.320449**) | 8.444381 (**+0.000151**) | 9.306893 (+0.862663) | 0.127771 (−8.316459) | 8.693223 (+0.248992) |
| 2025-03-10 03Z (DOY69) | 6.687318 / 10.980048 | 0.108198 (**−6.579120**) | 6.687417 (**+0.000099**) | 7.462861 (+0.775543) | 0.109676 | 6.772671 (+0.085353) |
| 2025-05-10 03Z (DOY130) | 7.531541 / 11.750037 | 0.138589 (**−7.392952**) | 7.531548 (**+0.000007**) | 8.062534 (+0.530993) | 0.139860 | 7.595445 (+0.063903) |

Std (population) differences, same files: DN>0 <100: −0.000079 / +0.000206 /
+0.000099 (all ≪ envelope 0.0015). All-good <100: −11.76 / −9.35 / −9.86.
Rain>1 <100: +0.517 / +0.502 / +0.311. Sample-std variants differ negligibly
(n ≥ 266k) and change nothing. DQF≤1 and all-nonfill variants (computed in
`recompute-picks.json`) are likewise off by ~6–8 mm/h; in these files
DQF≤1 ∧ nonfill happens to equal the DQF=0 set, so no DQF-subset alternative
is even distinct. Post-transition control files (2025-06-10, 06-15, 07-10)
show the mirror image: all-good matches stored mean to ≤3e-06, DN>0 off by
6.3–8.0.

Robustness margins for the Jan file (envelope ≈0.00153): DN-positive fits at
0.10× envelope; the nearest rival (rain>1) misses by 566× envelope; all-good
misses by 5,450× envelope. **No candidate-population confusion can mimic the
era pattern: the adjudication is robust by 3–4 orders of magnitude.**
In particular the docs' example ("stored mean 8.444 vs all-good mean 0.124,
matching the positive-only mean 8.44438") reproduces exactly.

### 3.2 DN packing ambiguity (DN>0 vs float>0) — quantified

Stored early-era statistics are over *float*-positive pixels; DN>0 is the
DN-decidable proxy. DN=0 good pixels number 19,978,598 in the Jan-15 00Z file
(98.5% of good pixels), and DN=1,2,3 counts are only 4, 4, 4. If a
substantial number h of DN=0 pixels carried small positive floats
(<0.000763 mm/h under round-to-nearest packing), the float-positive mean
would be diluted by factor ≈N/(N+h) with N=297,212 DN-positive pixels.
Observed dilution: (8.444381−8.444230)/8.444381 = 1.8e-05, implying h ≈ 5
pixels (order 10¹ even allowing a generous ±2e-05 quantization-mean slack,
calibrated by post-transition all-good diffs of ≤3e-05). Conclusion:
**essentially all DN=0 pixels are exact-zero floats; DN>0 ≈ float>0 to
within a handful of pixels**, which is also why the DN-positive mean matches
stored to 1.5e-04 (0.1× envelope) rather than merely "within a step".
The docs statement that the minimum is "not DN-decidable (DN 0 mixes
exact-zero and small-positive floats)" is technically true but quantitatively
overstated for these files: the mixing population is ~10¹ pixels, not a
material fraction of DN=0. (Packing must be round-to-nearest, not truncation:
truncation would bias DN-reconstructed means ≈ −half-step ≈ −0.00076 below
float means; observed biases are ~0.)

### 3.3 The <100 mm/h ceiling in both eras (task 3b)

Every tested file (both eras) has stored maximum in [99.46, 99.92] (< 100)
and DN-maximum <100 at DN=65529×scale=99.9986. The ceiling is proven to be
applied in the early era too: DN-positive *all-rates* mean differs from
stored by +0.249 (Jan), +0.085 (Mar), +0.064 (May) — 40–160× envelope — while
DN-positive *<100* matches to ≤1.5e-04. Including/excluding the ≥100 pixels
(258–810 good pixels/file) cannot mimic the era pattern (effect ≤0.25 mm/h
vs. the 6.5–8.3 mm/h population effect). Stored `rainfall_rate_outlier_pixel_count`
(3928 in the Jan file) matches **neither** good ≥100 count (810) nor
all-pixel ≥100 count (810) — consistent with the docs' "no candidate
definition matched" for the outlier count; that sub-claim was not further
pursued.

### 3.4 In-file metadata — the "no discriminator" claim fails literally

In every tested file (Jan 2025 … Jul 2025 picks, plus the daily/21-May scans
and the full 368-file 2025 cache scan, `volume-scan-2025.json`), the moments'
`cell_methods`, `valid_range [1.0 100.0]`, `accounted_rainfall_rate=1.0` and
`accounted_rainfall_rate_bounds=[1.0,100.0]` are **identical across the
transition** — those do not discriminate. But **`total_rain_volume` does,
perfectly**: numeric (≈1–7e6, and equal to the float sum over rain>1 pixels:
Jan file stored 2,561,486 vs DN rain>1-all sum 267,333×9.581687≈2.5615e6)
in every pre-transition file, and exactly its `_FillValue` −999.0 in every
post-transition file. In the 368 cached 2025 files the split is exact:
144/144 numeric before DOY 161 (2025-06-10, the first cached post-transition
day) and 224/224 fill from DOY 161 on (`volume-scan-2025.json`); in the
day-by-day S3 scan volume flips at the same 2025-05-21 17:30 file as the
mean population. In the discovery audit itself
(`.cache/rrqpe-audit/summary.json`), `diagnosticsNotClaimed.storedTotalRainVolume`
is numeric in all 80 mean-UNSAT files and −999.0 in all SAT files of 2025.

So "No in-file variable discriminates the eras" (`RRQPE_VERIFICATION.md:65`)
and "the archived files do not carry [a discriminator]" (:100–103) are
**refuted as stated**: `total_rain_volume == -999.0` is an in-file variable
that discriminates the sampled eras without exception. Qualification: it is
not a *semantic* discriminator — nothing in the file says "moments are
positive-only when volume is present"; it is a coincident casualty of the
same DO.15 build (the new AP code stopped computing volume, or computes it
into the fill default). Relying on it prospectively would be fragile, but as
an empirical era marker for the archived 2025 stream it is perfect in
368/368 cached files + 25/25 daily-scan files + 48/48 files on 2025-05-21.

### 3.5 The minimum — docs oversimplify; it does not follow the mean/std switch

Stored minimum behaviour (`volume-scan-2025.json`, all 368 cached 2025 files):

- Pre-transition (144 files, DOY 015–135): stored min is **never 0.0**
  (range ~7e-06 … 3.0e-03); 14/144 exceed one packing step (0.001526).
- Post-transition (224 files): stored min is exactly 0.0 in a majority of
  files on most days (e.g. DOY 196: 16/16 zero) but is a tiny positive in
  others, and **11 files have stored min > one step** (e.g. DOY 222 max
  0.003892, DOY 166 max 0.00279) — these are precisely the post-transition
  "minimum UNSAT" rows in both audits (discovery: 2025 DOY 166:2, 288:1,
  319:2; withheld: DOY 161:2, 222:2, 253:1, 283:1).

A post-transition file with stored min 0.002747 (2025-06-10 09:10Z) has
19,897,264 good DN=0 pixels and **zero** good DN=1 pixels (smallest positive
DN present is 2). If its minimum were over all-good floats, the minimum
could not exceed the largest DN=0 float (<0.000763). The stored value is
instead consistent with the smallest *positive* float (a DN=2 pixel).
Conversely, post-transition files with stored min exactly 0.0 cannot be
positive-only minima. **The stored minimum therefore does not have a single
population definition in either era that is decidable from DN** — it behaves
as min over positive floats in the files where it exceeds a step, and as
min over all-good floats (exact zeros present) in files where it is 0.0.
The docs sentence "The 19 minimum failures follow the same pattern: the
stored minimum is the smallest positive float rate" is thus only half the
story: minimum failures occur in **both** eras (5 of the 19 discovery
failures are Jun–Oct 2025, post-transition), and the pre-transition
minimum's near-always-positive-but-usually-sub-step values mean most
pre-transition minima actually *pass* the all-good DN comparison inside the
envelope (133/144 pass trivially because stored min < step ≈ DN-min 0).
The minimum is diagnostic-only under contract v2 either way, so this does
not affect any verdict — but "follow the same pattern" should be corrected.

---

## 4. G18/G16 precedence — positive-only was never G19-specific

- G19 RRQPE reached Beta 2024-10-01 and Provisional 2025-02-05, explicitly
  because "the same algorithm is running with GOES-16 and GOES-18"
  (Beta Read-Me, §1.5). G18 and G16 have run the baseline RRQPE operationally
  since the GOES-R series L2+ era (G16 on orbit from 2017).
- Direct classification of archive samples (S3, 03Z file each):
  G16 2023-07-01 (DOY182): POS (dpos=1.3e-04, dall=7.95), volume numeric;
  G16 2024-06-30 (DOY182): POS (dpos=1.9e-04, dall=7.84), volume numeric;
  G18 2024-06-30: POS (dpos=2e-05, dall=6.15), volume numeric.
  **Positive-only moments are the long-standing baseline behaviour on
  G16/G18 years before GOES-19 existed; early-2025 G19 is a carryover of the
  same code, not a G19 anomaly.** (No G16 RRQPEF files were found in the
  public `noaa-goes16` bucket for 2025; G16's public stream appears to end
  in 2024 — not investigated further, immaterial here.)
- Both G18 and G19 switched POS→ALL at their respective DO.15 go-live times
  on 2025-05-21 (G18 1701Z: 17:00 POS → 17:10 ALL; G19 1731Z: 17:20 POS →
  17:50 ALL), with `total_rain_volume` flipping to −999 at the same scans.

Was positive-only ever the *documented* G16-era definition? PUG §5.17.1's
"between 0 and 100 mm/h (exclusive)" sentence is present in v2.5/v3.0; the
G16-era PUGs (v1.x–v2.4) were not re-downloaded for this test, so a
verbatim G16-era (2017–2019) quote is not claimed here. What can be said:
in both current PUG versions the prose is compatible with the positive-only
reading, while the table metadata (`accounted_rainfall_rate`=1.0, bounds
[1,100], moments valid_range [1,100]) points at a third population (≥1 mm/h)
that was never implemented in any sampled file from 2023–2026. The legacy
behaviour is best characterised as a long-lived implementation of the
ambiguous prose, corrected (silently, inside DO.15's AP/PP repackaging) to
the all-good reading on 2025-05-21.

---

## 5. Corrected characterization (replacement for the docs claim)

> Stored mean/std in the baseline `ABI-L2-RRQPEF` stream were computed over
> good-quality pixels with **0 < rate < 100 mm/h** in every sampled file from
> 2023 (G16) through 2025-05-21 17:20Z (G19) / 17:00Z (G18), and over **all
> good-quality pixels with rate < 100 mm/h** from the next complete scans
> after the DO.15.00.00 go-live on 2025-05-21 (G19 1731Z, G18 1701Z) onward.
> The change is coincident with DO.15's announced AP/PP implementation, but
> no OSPO message, Read-Me, ATBD, or PUG revision (v2.5→v3.0, through
> PR.15.01.00) announces or documents the RRQPE statistics change or the
> simultaneous loss of `total_rain_volume` (numeric → −999 fill at the same
> boundary, in every sampled file). The governing PUG prose ("between 0 and
> 100 mm/h (exclusive)") is ambiguous between the two implementations, and
> the PUG table metadata (`accounted_rainfall_rate` = 1.0, bounds [1,100],
> moments valid_range [1,100], truncated cell_methods ending "where rain")
> matches neither. The stored minimum does not cleanly follow the mean/std
> switch: it is the smallest positive float in the >1-step cases in both
> eras and 0.0 in many post-transition files. June 2025 is not mixed; May
> 2025 is the transition month, and within it the switch is sharp to one
> 10-minute scan.

Details in `docs/RRQPE_VERIFICATION.md:59-73,100-103` needing correction:
(1) "transition month (2025-06) is mixed" → transition is 2025-05-21 at
DO.15 go-live; sampled June files are uniformly all-good.
(2) "No in-file variable discriminates the eras" / "files do not carry [a
discriminator]" → `total_rain_volume` fill status discriminates perfectly
in all sampled files (state it as a coincident empirical marker, not a
semantic definition flag).
(3) "files from mid-2025 onward" → from 2025-05-21 17:50Z scan (G19).
(4) Minimum "follow[s] the same pattern" → minimum failures occur in both
eras and the minimum's population is not DN-decidable in either; the
DN>0/dall margins for mean/std are unaffected.
(5) "spec-definition change" → the *documented* definition never changed
(PUG prose identical v2.5/v3.0); what changed is the implementation, from
one reading of ambiguous prose to the other, inside an announced deployment
whose change list omits RRQPE.

The core v2 rescoping decision (moments diagnostic-only) is unaffected:
mean/std remain non-decidable under a single frozen definition across the
archive, and the recompute margins (§3.1) show the era adjudication itself
is not an artifact of packing, DQF choice, population confusion with
rain>1, or the <100 ceiling.

---

## 6. Evidence index (this directory)

- `REPORT.md` — this report.
- `pug-vol5-v3-sec5.17-excerpt.txt` — PUG v3.0 §5.17 (lines 20880–21699 of the local txt) + change-record lines quoted in §1.3 are in that file's source (txt lines 146–155).
- `pug-v2.5-sec5.17.1.txt`, `web/pug-vol5-v2.5.txt` — PUG v2.5 §5.17.
- `web/MSG_20250430_1315.html`, `web/MSG_20250505_1849.html`, `web/MSG_20250521_1515.html` — DO.15 announcements.
- `web/MSG_20250303_2131.html` — Legacy GHE termination / Enterprise NCCF.
- `web/MSG_20250617_1624.html` — June 2025 OSPO message with no RRQPE content (negative sample).
- `web/G19_RRQPE_Beta_ReadMe_2024-10-24.txt`, `web/G19_RRQPE_Provisional_ReadMe_2025-02-13.txt` — G19 Read-Mes.
- `web/ATBD_GOES-R_Rainrate_v2.6_Oct2013.txt`, `web/ATBD_Enterprise_Rainfall_Rate_v3_2020-07-10.txt` — ATBD full texts (PDFs not retained; URLs in §1.4).
- `recompute-picks.json` — candidate-population recompute for the §3.1 picks (incl. in-file cell_methods/valid_range/accounted metadata per file).
- `june-classification.json` — 80 late-May/June/July local files classified POS/ALL with volume/min.
- `volume-scan-2025.json` — scalar scan of all 368 cached 2025 files (volume fill, stored min) by day.
- `transition-daily-scan.json` — one 03Z G19 file/day, DOY 136–160 2025 (POS→ALL at DOY 142).
- `transition-may21-scan.json` — every G19 file 2025-05-21 12Z–23Z sampled (POS→ALL between 17:20 and 17:50 scans; 17:30 straddle file).
- Downloaded .nc files used for §2.2/§4 (S3 `noaa-goes19/18/16` public buckets) were deleted after classification to keep the artifact light; every filename/key is recorded in the JSONs above and is re-downloadable from the same public buckets.

Search log: OSPO messages located via web search
("OSPO GOES-19 ABI L2+ deployment DO.15 May 2025 RRQPE rainfall";
"site:ospo.noaa.gov/data/messages/2025 GOES-19 ABI L2+ DO.16 …";
"\"RRQPE\" OR \"Rainfall Rate\" GOES-19 operational deployment 2025
Enterprise algorithm PR.15";
"\"PUG\" \"Vol 5\" \"2.5\" … accounted_rainfall_rate") and fetched directly;
OSPO directory indexes (`/data/messages/2025/0X/`) return the site shell
(no listing), so Jun–Aug completeness rests on search + targeted fetches,
not an exhaustive index crawl. PUG v2.5/v3.0, both ATBDs, and both G19
Read-Mes were downloaded and full-text searched as described in §1.
