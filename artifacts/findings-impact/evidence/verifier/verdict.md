# Adversarial Verifier Verdict — Findings Impact Bundle (#2, #3, #6, #8)

Repo: `/Volumes/Mac SSD/hypertrial/titanskies`. Bundle: `artifacts/findings-impact/`
(`report.md` synthesis + `evidence/{fdcf,outlier,volume,glm}/` + `protocol.md`).
Method: execution via `scripts/run_python.sh` (netCDF4, auto-mask/scale off where stated)
plus traceability reads of saved lane logs/raw files. No files edited except this verdict.
Date of checks: 2026-12-19.

## Overall: FAIL (minor — corrections required; no execution/recompute failures)

All spot recomputations (Item 1) pass exactly. Consumer classifications (Item 2), grades
(Item 4) and clean tree (Item 5) pass. Item 3 fails strictly: every core quantitative
number traces, but there are three minor synthesis defects — one denominator-ambiguous
percentage (78.6% juxtaposed after duration-weighted eras), one count untraced in-bundle
("five … corrections"), and one literally overbroad bottom-line sentence — plus two
minor omissions noted below. None changes any lane grade.

| Item | Verdict |
|---|---|
| 1. Spot recomputes by execution | **PASS** |
| 2. Consumer-table traceability | **PASS** |
| 3. Synthesis traceability | **FAIL (minor)** — core numbers all trace; 3 wording/trace defects listed |
| 4. Grades audit | **PASS** (with #3 aggregation derivation noted) |
| 5. Clean tree | **PASS** (pre- and post-verdict; see §5) |

---

## 1. Spot recomputes — PASS

### 1a. RRQPE `total_rain_volume` — PASS

Pre-DO.15 file executed (first `s2025015*` in `.cache/rrqpe-audit/files/`):
`.cache/rrqpe-audit/files/OR_ABI-L2-RRQPEF-M6_G19_s20250150000194_e20250150009502_c20250150009588.nc`

- `RRQPE` attrs read from file: `scale_factor=0.0015260200016200542` (float32),
  `add_offset=0.0`, `_FillValue=65535`; `1/scale = 655.299406`, so DN 655 decodes to
  0.999543101 mm/h and DN 656 to 1.001069121 mm/h — i.e. `DN>=656` ⟺ decoded `>1`,
  matching `accounted_rainfall_rate = 1.0` in-file.
- Mask `DQF==0 ∧ DN>=656`: **n = 267,333** pixels.
- Uncapped decoded sum (float64): **2,561,501.200288**.
- Stored `total_rain_volume`: **2,561,486.0**; `_FillValue = -999.0`.
- **Relative difference = (2561501.200288 − 2561486.0)/2561486.0 = +5.934e-06**
  (abs diff 15.200288) — well within ~1e-4 (and within the lane's ≤5e-5 premise).
  This matches `evidence/volume/volume_quant.json:unit_trap[0]` exactly
  (`recomputed 2561501.2002876224`, `rel_diff 5.9341325394236936e-06`, n=267333).
- Caveat (not a failure): on this single file the ≤100-capped variant gives
  2,561,501.126816 (rel diff 5.905e-06) — capped vs uncapped is indistinguishable
  here because almost no masked pixels exceed 100 mm/h. The uncapped identification
  rests on the lane's 3-file set / prior Lane A, not on this spot file alone.

Post-2026-07 file executed (no `s2026190*` file exists in cache — DOY geosnapshots are
191, 196, …; first `s2026191*` used, which satisfies "s2026190* or later" in date):
`.cache/rrqpe-audit/files/OR_ABI-L2-RRQPEF-M6_G19_s20261910300205_e20261910309516_c20261910309587.nc`

- Raw stored value: **NaN** (`np.float32(nan)`, `isnan=True`).
- `_FillValue` attr in same file: **-999.0** — NaN stored while fill declares −999. Confirmed.
- Second file (`s20261910310205…`): NaN / −999.0. Later file
  (`s20262880000204…`, DOY 288): NaN / −999.0 (persists). This is the same file the
  volume lane used in `xarray_decode_check.nan` (`decode_cf=False: null`).

### 1b. GLM `event_time_offset` unsigned decode — PASS

Per PUG packing in lane evidence (`evidence/glm/pug_glm_excerpt.txt:31-35`:
`_Unsigned TRUE`, `scale_factor 3.814756E-4`, `add_offset -5.0`), executed with
`set_auto_maskandscale(False)`, int16 raw viewed as uint16, per-file attrs
(scale 0.00038147560553625226, offset −5.0, `_Unsigned=true` in both files):

| File (`.cache/glm-audit/files/`) | n events | min (s) | max (s) | neg n | neg frac | >20 s |
|---|---|---|---|---|---|---|
| `OR_GLM-L2-LCFA_G19_s20260150000000_e20260150000200_c20260150000224.nc` | 19,041 | **−0.997176471** | **19.652861008** | 1,449 | **0.076099 (7.61%)** | 0 |
| `OR_GLM-L2-LCFA_G19_s20260150008200_e20260150008400_c20260150008421.nc` | 21,616 | **−0.804149815** | **19.774933202** | 997 | **0.046123 (4.61%)** | 0 |

Negatives exist in both; max ≤ 20 in both. Both rows match
`evidence/glm/glm_loss.json:per_file[0..1]` exactly (neg 1449/997, t_min/t_max identical).
Negative fractions here (4.6–7.6%) are single-file values, consistent with the lane's
pooled 3.57% and its declared per-file range 0.25%–10.59%.

### 1c. FDCC outlier on regression file — PASS

File present: `.cache/fire/may-2026/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc`

- `fire_area_outlier_pixel_count` = **1**; `total_number_of_pixels_with_fire_area` = **1** → **equal** ✓
- `fire_temperature_outlier_pixel_count` = **0** ✓
- (For context, also read: `fire_radiative_power_outlier_pixel_count`=1,
  `total_number_of_pixels_with_fires_detected`/`_with_fire_temperature`/`_with_fire_radiative_power` = 1/1/1,
  `minimum_*` = 0.0 — post-DO.15 zero-minima decoration, not part of this check.)

---

## 2. Consumer-table traceability — PASS

Three hits spot-checked per lane against saved raw files/logs. No "no consumer" claim
was contradicted by its saved log (auth limits are declared in-lane; see caveats).

### FDCF lane (`evidence/fdcf/REPORT.md` §Consumer census)

1. `isheetasnh/wildfire-detection` = dead-demo — **traced**: `raw_hits/isheetasnh__wildfire-detection__data-experiments__read_data.py:60`
   `print(f"Min Temp (from metadata):   {ds['minimum_fire_temperature'].values} K")` on an
   `OR_ABI-L2-FDCF-M6_G19_…` file (line 7); `…__stream_data.py:21`
   `min_fire_temp = ds['minimum_fire_temperature'].values`, `:27` `"min_temp_k": float(min_fire_temp)`.
   Reads temperature minimum only, consistent with dead-demo classification.
2. Satpy = pixel-only — **traced**: `satpy/abi_l2_nc.yaml:638-644` file type `abi_l2_fdc`
   pattern `…-L2-FDC{scene_abbr:s}-…`; datasets at lines 279–297 are only `Area`/`Temp`/`Power`/`Mask`;
   whole-file count of `minimum_fire` strings = **0**.
3. AWIPS = pixel-only despite FDCF match — **traced**: `awips_FDC.xml:51`
   `<match pattern="[OD][RT]_ABI-L2-FDC(C|F|M1|M2)-M\d_G\d\d_s\d{14}_e\d{14}_c\d{14}.nc">` (FDCF explicitly in pattern),
   but configured variables lines 59/75/87/99 are only `Area`, `Power`, `Temp`, `Mask`; no `minimum_fire*` anywhere.
   (Extra check: `ee_19_fdcf.jsonnet` bands at lines 82/89/96/175/180 = `Area`/`Temp`/`Mask`/`Power`/`DQF` — 5 pixel bands, as claimed.)

### Outlier lane (`evidence/outlier/REPORT.md` §5)

1. NCAR lrose = never-referenced constants — **traced**: `consumer_details.txt` gives occurrence
   count = 1 each for `FIRE_TEMPERATURE/AREA/RADIATIVE_POWER_OUTLIER` in `GoesRnetCDF2Mdv.cc`;
   raw file `evidence/fdcf/raw_hits/NCAR__lrose-core__…__GoesRnetCDF2Mdv.cc:3100-3105` shows the
   three definitions (continuation lines 3101/3103/3105 are the string literals), with no later use.
2. Forczyk MATLAB = storage only, zero comparisons — **traced**: `consumer_details.txt`
   `FireOutlier_comparisons=[]` for both files; raw `…ReadL2Fire.m:333-335`
   `strcmp(varname,'fire_*_outlier_pixel_count')` and struct assignment `FireOutlierPixelS.values1=…`
   (per `consumer_followups.json` gh results). No `>`/`<`/`==` on counters.
3. mmidzik = catalog-copy — **traced**: `raw_hits/mmidzik__goes-fdc-catalog__catalog__goes-18-fdcc__collection.json:14`
   "covers only the scans from 2025-01-07 to 2025-01-20", temporal extent lines 53–57, and outlier
   variables present only as schema entries (lines 154/162/170). No values/gate.
   Supporting the synthesis "no `outlier_count > 0` filter in census scope":
   `consumer_followups.json` key `gh_pat:fire_area_outlier_pixel_count>0` → `stdout=""` (empty).
   Caveat carried correctly by lane/synthesis: grep.app 429 and Sourcegraph inconclusive are logged
   (`consumer_census_remote.json`), so the claim is scoped to surfaces that responded.

### Volume lane (`evidence/volume/REPORT.md` §1)

1. Satpy = pixel-only — **traced**: `raw/satpy_abi_l2_nc.yaml:332-335`
   `rainfall_rate: name: RRQPE / file_type: abi_l2_rrqpe / file_key: RRQPE` (single dataset);
   `total_rain_volume` occurs 0 times in the saved file.
2. goes2go = generic, no scalar — **traced in saved file**: `raw/goes2go_data.py` contains
   0 occurrences of `total_rain_volume`/`accounted_rainfall_rate`. (Only `data.py` is saved;
   the lane's full-tree grep claim rests on its declared fetch, not a saved full-tree dump.)
3. Sourcegraph limit + TitanSkies sole reader — **traced**: `raw/sourcegraph_total_rain_volume.txt:17`
   `"matchCount":0 … "reason":"backend-missing","title":"1 backend unavailable"` (matches declared limit);
   production `ingest/rrqpe/reader.py:9-10` "carried as diagnostics only", `:61` requires
   `total_rain_volume`, `:95` `stored_volume=float(raw("total_rain_volume").reshape(-1)[0])`.
   Extra: `raw/towrs_rrqpe.html:5042` "Sampling: inches/hour" (per-pixel), 0 `total_rain_volume` hits.

### GLM lane (`evidence/glm/REPORT.md` §2)

1. Earth2Studio = no [0,20], guards leading edge — **traced**: `consumer_raw/earth2studio_goes_glm.py:88-91`
   "# Each LCFA file covers a ~20 s scan; widen the lower file-start bound by this much so detections
   at the leading edge of a tight tolerance window are not silently dropped." +
   `_GLM_FILE_DURATION = timedelta(seconds=20)`; `:105` `"time": "event_time_offset"`;
   `:496-499` same widening at file discovery. (Its event mask at :604-606 is an absolute-time
   tolerance window on reconstructed times, not a [0,20] offset cut.)
2. glmtools = no offset-range filter — **traced**: `consumer_raw/glmtools_glm.py` hits for
   `event_time_offset` are only the TOF-correction list (`:433 vars_to_correct = ['event_time_offset',…]`);
   the only "filter" hits concern flash x/y gridding (`:494-497`); `glmtools_convert_lcfa.py:43,50`
   merely carries `event_time_offset` into gridded output. No [0,20] anywhere.
3. Satpy GLM = gridded only — **traced**: `consumer_raw/satpy_glm_l2.yaml:7` "output from glmtools…",
   `:25` `# glm_l2_lcfa - add this with glmtools` (LCFA handler commented placeholder),
   reader `NCGriddedGLML2`; `event_time_offset` count 0. (Note: `satpy_glm_yaml.yaml` in the same
   directory is a saved 14-byte `404: Not Found` body — the lane's claim traces via
   `satpy_glm_l2.yaml`, not that file. No contradiction.)

---

## 3. Synthesis traceability (`artifacts/findings-impact/report.md`) — FAIL (minor)

Every core quantitative claim traces to a named lane artifact (table below). Failures are
three minor defects (M1–M3) plus two minor omissions (M4–M5). Exact corrections given; no fix applied.

### Traced claims (all verified against lane artifacts; several recomputed)

| Synthesis claim | Lane artifact | Verified value |
|---|---|---|
| FDCF exact-name files 10/13/7; 220-file `ABI-L2-FDCF` | `evidence/fdcf/SEARCH_LOG.md` (totals 10/13/7, `incomplete_results=false`; 220 retry) | exact |
| EE FDCF 5 pixel bands | `evidence/fdcf/ee_19_fdcf.jsonnet` lines 82/89/96/175/180 | `Area/Temp/Mask/Power/DQF` exact |
| #2 scout 16Z nonzero → 18Z zero, still zero Dec 2026 | `evidence/fdcf/REPORT.md` slot table (400.76 K/1356.1 m²/14.22 MW → 0.0/0.0/0.0; Dec-2026 check 0.0) | traced (scout evidence reused, declared in lane) |
| Temp outlier 0 in 3,303/3,303 local + 39/39 S3 | `evidence/outlier/local_scalar_min_scan_summary.txt` ("outlier!=0 in 0", n=3303); `s3_temp_hunt.json` rows | recomputed from S3 rows: 39/39 temp==0 |
| S3 scenes <600 K in all 39, >1200 K in 17, max 2528.6 K | `evidence/outlier/s3_temp_hunt.json:rows` | recomputed: below600>0 in 39/39; above1200>0 in 17/39; max=`2528.5762067884207` → 2528.6 ✓ |
| Area stored==count 3,303/3,303 + 39/39 | same summary ("area: outlier==count in 3303/3303"); S3 rows | recomputed S3: 39/39 area_outlier==area_count ✓ |
| Smallest proven internal area 227.48 m²; [0.004,4] discriminator | `evidence/outlier/local_scalar_min_scan.json` (`area_min=227.48043823242188`, count=outlier=166); `evidence/outlier/REPORT.md:143,160-170` | ✓ (707.77 m² scout-pair value also in lane/report+JSON: `area_min=707.770751953125`, count=outlier=78 — but **707 does not appear in synthesis**, see below) |
| Power [75,50000] 6/6 fresh G18 (175/175 prior) | `evidence/outlier/power_confirm.json` (6 entries, all `match_strict=true`, stored=pug: 0,4,2,1,1,2); 175/175 = prior Lane A frame cited in `evidence/outlier/REPORT.md` preamble/§4 | ✓ (175/175 is prior-frame, not re-derived in this bundle — labelled as such in synthesis) |
| Volume unit trap 5.3–7.5×; rain-weighted areas 5.35–7.47 km² | `evidence/volume/volume_quant.json:unit_trap` ratios 7.4710427558377 / 5.889017438538428 / 5.34763831148032; areas 7.471/5.889/5.348 km² | ✓ |
| Era series duration-weighted 21.6% / 63.4% / 15.1% | `evidence/volume/volume_quant.json:real_local_series.duration_weighted_pct…` = 21.551280415177812 / 63.38895269695423 / 15.05976688786796 | rounds to 21.6/63.4/15.1 ✓ (sum 100.1 after rounding — cosmetic) |
| 672-file cache; naive pandas mean biased −74.3% | `volume_quant.json:real_local_series` (n_total 672; raw mean 737856.2328125 vs numeric-only 2872326.9053819445) | recomputed bias = **−74.3116%** → −74.3% ✓ |
| `_FillValue` −999 in-file all eras; NaN-while-fill−999 post-2026-07-09 | `volume_quant.json:attrs_by_era` (numeric/fill/nan exemplars all −999.0) + §1a execution above | ✓ executed |
| GLM packing [−5, +20.0000034], scale 3.814756E-4 offset −5.0 | `evidence/glm/glm_loss.json:packing_bound=[-5.0, 20.000003445999997]`; `pug_glm_excerpt.txt:31-35` | ✓ |
| GLM loss frame 353 files, 5.67M events, range −2.858…+19.863 | `evidence/glm/glm_loss.json:pooled` (files 353, events 5671936, t_min −2.8580144749139436, t_max 19.86267259082524) | ✓ |
| 3.57% events / 3.59% groups / 2.20% flashes / 3.31% event-energy / 1.63% flash-energy | `glm_loss.json:pooled` = 3.572078387344286 / 3.5938532825460827 / 2.2011789160800537 / 3.308201075895251 / 1.6292497745852073 | ✓ all round as stated |
| 65% of negatives in [−0.5,0) | `glm_loss.json:neg_hist` (`[-0.5,0)`:131716; negatives total 204+10487+60199+131716=202606) | 131716/202606 = **65.01%** ✓ |
| Not monotone 353/353 files | `glm_loss.json:monotonicity={files:353, files_with_decrease:353, total_decreases:150405}` | ✓ |
| Production GLM reader ID-only/signed | `ingest/glm/reader.py:48-61` (`raw_int64(...).astype(np.int64)`, IDs only; 0 `event_time_offset` hits) | ✓ |

Prompt-listed numbers **absent from synthesis** (not errors): `185/185` and `3,300/3,300`
appear only in `protocol.md`/Lane-A premises — synthesis correctly supersedes them with its
lane's own 3,303-file scan; `707.77 m²` appears only in `evidence/outlier/REPORT.md:143`
(traced there to `local_scalar_min_scan.json`, count-consistent 78/78). No "707-style" number
in synthesis to audit.

### Mismatches / untraced (exact corrections)

- **M1 — 78.6% denominator ambiguity (minor numeric mismatch).** Synthesis (report.md:79-83):
  > "Era series (2025–2026, duration-weighted): 21.6% numeric / 63.4% −999 / 15.1% NaN. … so skipna stacks **silently drop 78.6% of records**"
  
  78.6% is the *cache-count* figure: (416+112)/672 = **78.571%** (`volume_quant.json:pct_by_cache_count`).
  Immediately after the duration-weighted eras, the corresponding duration-weighted non-numeric
  share is 63.388953+15.059767 = **78.449% → 78.4%** (or 100−21.551=78.449). The lane report itself
  uses both denominators in different paragraphs (duration "78.5%" at §2b — itself rounding
  78.449 up — and masked "78.6%" for cache records). **Correct synthesis wording:**
  "skipna stacks silently drop **78.6% of cache records (528/672; 78.4% duration-weighted)**".
- **M2 — Untraced count "five" (minor).** Synthesis (report.md:121-122):
  > "the five RRQPE/FINDINGS corrections from the prior investigation"
  
  No artifact in `artifacts/findings-impact/` enumerates five such corrections (searched bundle +
  lane reports; "five" occurs only here). It presumably refers to prior bundles/`docs/FINDINGS.md`
  outside this bundle. **Correction:** name the five items or cite the prior artifact, or drop the count.
- **M3 — Overbroad bottom line (minor wording).** Synthesis (report.md:12-13):
  > "**No demonstrated downstream consumer exists for any of the four fields.**"
  
  Literally false against the lane evidence the synthesis itself cites below: demonstrated
  *readers* exist — TitanSkies diagnostic (`ingest/rrqpe/reader.py:95`; `ingest/fire/decoder.py:330-354`
  emits outlier counts diagnostic-only), the FDCF dead-demo (`isheetasnh`, §2.1 above), and the
  MATLAB storage reader (Forczyk). What the lanes show is no demonstrated *consequential*
  consumer (nothing gates/verdicts/products on the values). **Correct wording:**
  "No demonstrated consequential downstream consumer exists for any of the four fields;
  demonstrated readers are diagnostic/demo/storage-only (see below)."
- **M4 — "~1000× more as m³/h" compression (cosmetic).** Synthesis (report.md:78): "~1000× more as m³/h"
  after "understates by 5.3–7.5×". Total vs true m³/h flux is **~5,300–7,500×** (lane §2a:
  area factor ×1000). The sentence is correct only read as an *additional* factor. **Correction:**
  "— ~5,300–7,500× as m³/h".
- **M5 — "stable 2025≈2026" without n=1 caveat (minor omission).** Synthesis (report.md:109-110)
  "stable 2025≈2026" rests, per `evidence/glm/REPORT.md:165-166`, on a **single** 2025-05-21 file
  (4.14% negative) vs the 2026 frame. Lane declares n=1; synthesis omits it. **Correction:** append "(2025: n=1 file)".

Partially external trace (not a failure): synthesis "DO.15/OSPO notices never mention volume
(re-grepped, 0 hits)" (report.md:85-86) — the retirement notice is saved in-bundle
(`evidence/volume/raw/ospo_retirement_20261030.html`, 0 "volume" — lane §3.3), but the three
DO.15 messages themselves live in the prior lane cited by the volume report
(`artifacts/rrqpe-moments-impact/evidence/docs/`), not in this bundle. Traceable by citation, not in-bundle.

---

## 4. Grades audit — PASS

Synthesis table (report.md:20-25) vs lane `REPORT.md` grade sections:

- **#2 FDCF — exact match.** Lane (`evidence/fdcf/REPORT.md` §Grade): Operational negligible observed;
  Scientific low, latent only; Archival low–moderate. Synthesis: "negligible observed | low latent |
  low–moderate". No strengthening/weakening. The two FDCF-only deltas (dead-demo temp reader,
  boundary-spanning virtual store) are correctly noted in synthesis as not moving the grade.
- **#3 FDCC outlier — aggregate derivation, no material strengthening/weakening.** Lane grades are
  per-quantity (`evidence/outlier/REPORT.md` §6 + verdict table): Temperature latent only
  (operational latent-negligible / scientific latent-low / archival latent-low); Area latent only
  (operational latent, conditional-total-if-gated but gated pattern not found / scientific latent-low /
  archival latent low–moderate); Power negligible all axes. Synthesis collapses to one row:
  "negligible demonstrated / low latent | low latent | low–moderate". This is the worst-quantity
  envelope (demonstrated = none everywhere, matching every lane line; latent levels = temperature/area
  levels, power's negligible absorbed). It is **not verbatim** in the lane — the lane never states a
  single aggregated grade — but it neither invents a demonstrated impact nor exceeds the lane's
  per-quantity latent levels. Flagged as a synthesis derivation; the "vs input estimate: downgraded:
  no consumer found" cell matches lane consumer verdicts (§5). PASS with this note.
- **#6 RRQPE volume — exact match.** Lane (`evidence/volume/REPORT.md` §4 table): Operational
  negligible-demonstrated / low-latent; Scientific negligible-demonstrated / low–moderate-latent;
  Archival low-demonstrated / moderate-latent. Synthesis table identical, including the archival
  low-demonstrated/moderate-latent split the verifier was asked to check. Flag resolution
  ("moderate only conditional on consumption") matches lane resolution verbatim in substance.
- **#8 GLM offset — exact match (one truncated qualifier).** Lane (`evidence/glm/REPORT.md` §5):
  Operational Low, latent-plausible; Scientific Low latent, demonstrated ≈ none; Archival Moderate latent.
  Synthesis: "low latent | low latent (demonstrated ≈ none) | moderate latent". Only difference:
  synthesis drops lane's "-plausible" on operational. No grade-level change. The low-latent
  operational / low-latent scientific / moderate-latent archival split is faithful.

No synthesis grade strengthens a lane grade to demonstrated, and only #3 involves aggregation
(envelope over quantities, undisclosed as such — worth one clause in synthesis, not a grade error).

---

## 5. Clean tree — PASS (at check time, before this verdict file was written)

Executed in repo root before writing this file:

- `git status --porcelain` → **empty output** (exit 0). Nothing staged, modified, or untracked.
- `git diff --stat` → **empty**. `git diff --stat HEAD` → **empty**.
- HEAD at check time: `ac9c6e1 Allow investigation bundles in public-release check`
  (prior: `e2fc300 Add DO.15 FDCC/RRQPE and next-frontiers investigation bundles` — i.e. the
  findings-impact bundle is already tracked/committed, consistent with empty status).

After this verdict was written, `git status --porcelain` was re-run and is still **empty**:
`artifacts/` is gitignored (`.gitignore:163`, confirmed via `git check-ignore -v`), so
`evidence/verifier/verdict.md` (this assignment's only write) does not appear in status;
`git status --porcelain --ignored=matching …/verifier/` shows only `!! artifacts/findings-impact/`.
No production code, lane evidence, or synthesis was edited by the verifier.

---

## Summary of required corrections (not applied — verifier does not fix)

1. report.md §#6: qualify 78.6% as cache-count; duration-weighted equivalent is 78.4%. (M1)
2. report.md closing: name/cite the "five" prior corrections or remove the count. (M2)
3. report.md Bottom line: "No demonstrated *consequential* downstream consumer…" (M3)
4. report.md §#6: "~1000× more as m³/h" → "~5,300–7,500× as m³/h". (M4, cosmetic)
5. report.md §#8: "stable 2025≈2026" → add "(2025: n=1 file)". (M5, minor)
6. Optionally state that #3's single-row grades are the per-quantity envelope. (§4 note)

**Overall verdict: FAIL (minor)** — Item 3 strict traceability only. Items 1, 2, 4, 5 PASS;
all executed recomputations reproduce lane numbers exactly.
