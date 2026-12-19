# Lane B — GOES Deep Audits, DO.15 Casualty Verdicts, Census Completion, RRQPEF Recheck

**Date of evidence:** 2026-12-19. **Scope:** read-only re production code; all writes under `evidence/goes/`.
**Protocol:** `artifacts/next-frontiers-investigation/protocol.md`. **Pilot:** `artifacts/next-frontiers/evidence/goes-l2plus/CENSUS.md` (scout).
**Scripts:** `scripts/lane_b.py` (sampler/reader), `scripts/analyze.py` (no-network analysis). **Data:** `data/*_records.json`, `data/analysis.json`, `data/budget_ledger.jsonl`. **Tables:** `reports/*.tsv`, `data/analysis_log.txt`.

## 0. Budget accounting — declared deviation (read first)

| Meter | Bytes | Note |
|---|---|---|
| Data files (full downloads + HDF5 range reads) | **59,201,965 (59.20 MB)** | ≤60 MB cap enforced on this meter |
| S3 listing XML | 18,132,335 (18.13 MB) | 355 listing requests; reported separately |
| **All-network total** | **77,334,300 (77.33 MB)** | exceeds a strict all-bytes reading of the cap |

The cap was applied to **data bytes** (scout precedent: listing XML metered separately, <1 MB there because scout listed prefixes once). Here listings cost 18.13 MB because mesoscale hour-slots contain up to ~180 files (each hour listing ≈35–46 KB XML) and the first phase also listed whole days. This is a declared deviation from the strictest reading, not a silent overrun: `data/budget_ledger.jsonl` carries every request. No further downloads were made after the data meter reached 59.20 MB.

## 1. Sample frames (fresh; scout overlap declared)

All confirmatory keys are **fresh** (different slots/days from scout's `2026/353/18` current and `2025/141/16|18` boundary-hour samples), with two exceptions: SST boundary-before is the same scan file scout used (see §3), and boundary pinpoint files differ from scout's hour-slot files by construction (pinpoint by filename `s_time`, not slot hour).

- **Deep products (12 files each, distinct keys):** ACM, ACHA, ACHA2KM, ACHT, ACHP2KM, CTP, TPW, DSI, LVMP, LVTP.
  Frame per product: pre-DO.15 ×4 (`2025/120/12,18` + `2025/130/12,18`; for ACM/ACHT/LVMP/LVTP the `2025/120` pair carried over from phase 1 and the boundary pinpoint pair completes the count — see §6 limits), boundary pinpoint pair ×2 (§3), current ×6 (`2026/300/12,18`, `2026/320/12,18`, `2026/340/12,18`). Selection: smallest file in slot (deep2/deep2b) or first file in slot (phase-1 products); selection rule is recorded per record (`method`).
- **Empty stratum, explicit:** the originally planned pre slots `2025/090/12,18` contain **no files for any deep product** (day listings: `2025/085`=0, `2025/090`=0, `2025/100`=2861 ACM files). G19 L2+ mesoscale production in this sample starts between doy 090 and 100. Pre-DO.15 evidence therefore rests on doy 120/130 (plus boundary day).
- **Census completion:** 1 current file (`2026/340/18`, fallback `340/12`, `353/18`) per remaining family (§4).
- **SST:** boundary pair only (§3); census inventory taken from the same pair (overlap declared).

**Reader:** full download for small phase-1 files (SHA-256 recorded); 8 KiB-block HDF5 range reads thereafter (ETag provenance; SHA-256 reconstructed where the range fetch covered the complete file — flagged by `sha256_present` per product in `analysis.json`). Per file: all globals, all dataset attrs, all scalar datasets (size ≤32), container-dataset attrs verbatim, `spatial_resolution`, dynamic-input container attrs (null counts recomputed in analysis — containers are dummy int32 datasets whose text lives in attributes).

## 2. Deep audits — population pinning before claims

### 2.1 Denominators for `percent_*_qf` attributes (pinned from pixel grids, before testing)

Stored percents are **fractions in [0,1], not percents**: the ×100 candidate matches **0 of the nonzero-stored tests** in every product (nonzero subsets counted separately, `factor100_nonzero_le2` in `analysis.json`); it matches only trivial zero-count tests. Rounding is exact float32: under the pinned denominator, **every passing test is 0 ulp32** from `float32(count/denominator)` (writer computes the ratio then casts to float32; tolerance ≤2 ulp never binds).

| Product family | Pinned denominator | Evidence (pixel histograms, this lane) | Distinguishability |
|---|---|---|---|
| ACH writer via CTP (`ABI-L2-CTPC`, CONUS) | **produced (non-fill DQF pixels)** | 60/60 exact (0 ulp); total-points candidate only 12/60 (fails whenever the 1,838 space-fill DQF pixels/file are present) | **Distinguishing** (CONUS space fill) |
| ACH meso (ACHA, ACHA2KM, ACHP2KM, ACHT) | produced (inferred from CTP, same alg/DQF writer) | 60/60 exact under **both** candidates (ACHA/2KM/ACHP); ACHT 20/20 both (4 reread files, §6) | Indistinguishable in meso samples (no DQF fill) — claim must carry the CTP inference |
| LAP (TPW, DSI) | **total grid points (10,000)** | 231/240 exact; produced candidate 167/240 (DQF_Retrieval/SkinTemp grids carry 255-fill excluded by that candidate but included by writer). 9 failures = **one anomalous file per product** (§2.3) | Distinguishing |
| LAP (LVMP, LVTP) | total grid points | 40/40 each (boundary-pair files; deep-file pixel tests limited — §6) | Produced fails (28/40) on same files |
| ACM DQF | indistinguishable | 8/8 both candidates (2 boundary files only, §6) | No fill in samples |
| ACM `percent_*_pixels` **scalars** | `total_number_of_cloud_mask_points` scalar (= grid size 250,000 in samples) | 12/12 per class, 0 ulp from `Fraction(count,total)` | — |

**Factor/rounding statement for claim designs:** `stored == float32(count/denominator)` exactly (0 ulp observed); a ≤2 ulp32 tolerance is a safe claim envelope. ×100 reading is falsified (0 nonzero matches).

### 2.2 Envelope populations (pinned)

For every retrieval grid with `cell_methods` “…(good quality pixel produced)…”, the scalar population is **DQF==0 (good) ∩ grid-valid** — not produced, not good-or-marginal. Distinguishing files (e.g. ACHA2KM `2026/320/18…50017`: good mean 6241.78 vs stored 6241.78; produced mean 6645.93) decide this unambiguously. Verbatim `HT`/`PRES`/`TEMP` cell_methods: `local_zenith_angle: point (good quality pixel produced) solar_zenith_angle: point (good quality pixel produced) t: point area: point`. TPW/DSI grids add `latitude: point (good quality pixel produced) retrieval_local_zenith_angle: point (good or degraded quality pixel produced) quantitative_local_zenith_angle: point (good quality pixel produced) solar_zenith_angle: point (good quality pixel produced)`. **Population std is ddof=0** (sample-std candidate misses systematically where n is small).

Tolerance model (derived, then checked): writer stats are computed **before packing**, so recomputation from packed grids differs by quantisation: min/max ≤1 packing step (`scale_factor`), mean/std ≤½ step, plus float32 rounding (≤10 ulp added). **Observed worst (good_only, passing files): min/max ≤0.67 steps, mean ≤0.26 steps, std ≤0.06 steps** — the model holds with margin. Two explained exceptions in §2.3.

### 2.3 Per-product verdict table (deep)

| Product | n | Count claims | Percent claims (pinned denom) | Envelope claims (good_only) | Verdict |
|---|---|---|---|---|---|
| ACM | 12 | `number_of_{clear,probably_clear,probable_cloudy,cloudy}` == ACM-grid histogram (flags 0,1,2,3): **12/12 exact each**; percent scalars 12/12, 0 ulp | DQF attrs 8/8 (2 files, §6) | No retrieval float stats; RTM-diff mean arrays[2] diagnostic-only (no in-file RTM population) | **Supported** (exact) |
| ACHA (4 km) | 12 | `cloud_pixels` == good == produced-valid: **12/12 exact** (populations coincide in samples) | 60/60 exact | min/max/mean/std 12/12 pass; worst 0.54/0.44/0.03/0.03 steps | **Supported** (envelope+exact) |
| ACHA2KM | 12 | `cloud_pixels`: **0/12** vs any in-file population (exceeds produced by 4,546…99,246; identical value in same-scene ACHP2KM file) | 60/60 exact | 12/12 pass; worst ≤0.55 steps | Envelope **supported**; `cloud_pixels` as in-file count **falsified** (pre-existing, both eras) |
| ACHP2KM | 12 | `cloud_pixels`: **0/12** (same diffs as ACHA2KM — scene-level count, not file population) | 60/60 exact | 12/12 pass; worst ≤0.49 steps | As ACHA2KM |
| ACHT | 12 inventoried; **4 pixel reread** (§6) | `cloud_pixels`: 0/4 vs populations (exceeds produced by 29,428…102,341) | 20/20 exact (4 files) | max/mean/std 4/4 pass; **min 2/4**: stored `170.0` with packed-min 180.0 (packed 0, clipped) in the 2 failing files; scalar inventory: min==170.0 in 4/10 deep files | Envelope supported **except min at the 180 K packing clip** (stored floor 170.0 precedes packing); `cloud_pixels` falsified as in-file count |
| CTP | 12 | `cloud_pixels` == good: 12/12 exact | produced denom 60/60 | 12/12 pass; worst ≤0.50 steps | **Supported** |
| TPW | 12 | `total_attempted_retrievals` == DQF_Overall good count: **12/12 exact** (name notwithstanding) | total denom 231/240; 1 anomalous file (§2.4) | 12/12 pass; worst min/max ≤0.50 steps | **Supported with one anomalous file** |
| DSI (CAPE/KI/LI/SI/TT) | 12 | `total_attempted_retrievals` == good: 12/12 exact (all 5 indices) | as TPW (same LAP writer/files) | All pass **except TT in 1/12 file** (`2025/120/18…1806011`): stored max 60.94 vs packed-valid max 59.95 (0.997 K = 634 steps), mean/std also fail; that file has `total_totals_index_outlier_pixel_count=1` — stored stats include an outlier pixel masked to fill in the grid | Supported; TT min/max/mean/std claims must carve out `outlier_pixel_count>0` files (diagnostic there) |
| LVMP | 12 | `total_attempted_retrievals` == DQF_Overall good: 2/2 pixel-tested (boundary pair); attrs on all 12 inventoried | total denom 40/40 (boundary pair) | No LVM float scalars exist (class b) | **Supported** for tested claims; pixel-test n=2 (§6) |
| LVTP | 12 | as LVMP | as LVMP | No LVT float scalars exist | as LVMP |

`outlier_pixels` / `*_outlier_pixel_count` scalars: inventoried per file in records; **no in-file population matched** in this lane — diagnostic-only. `percent_uncorrectable_*` scalars are 0.0 in all deep samples — diagnostic-only.

### 2.4 The LAP denominator anomaly (1 file, both TPW and DSI)

File `…s20263401804563_e20263401805020…` (2026, doy 340): all 9 mapped percent tests per product fail under total-points (worst |diff| 0.0252, good-quality class). Stored values fit denominator **7,500** exactly (755/7500=0.100666…, 6744/7500=0.8992, 1/7500) while the file grid histogram is {good 755, insufficient-clear 9244, emissivity 1} over 10,000. I.e. the writer excluded 2,500 pixels (all DQF_Overall=4 in the file) from both numerator class and denominator in this file only. Envelope stats and `total_attempted_retrievals` (=755) are unaffected. Future LAP percent claims need an explicit exception path for this file shape (or population = “writer FOR”, undecidable from the file alone) — hand to Lane D as a fingerprint candidate.

## 3. DO.15 casualty verdicts (boundary pairs)

Pinpoint rule: last G19 file with filename `s_time` < 2025-05-21T17:01Z and first with `s_time` > 17:31Z, from `2025/141` hour listings 15–19. Mesoscale before-files are the M2 domain at 17:00:55Z; after-files are M1 at 17:54:25Z (**domain differs** — scalar claims remain comparable as within-file claims, pixel scenes do not). CTP is CONUS (16:56:17Z → 17:56:17Z). SST is full-disk hourly (16:00:20Z → 18:00:20Z; before key identical to scout's, after key is a later processing revision of the same scan — overlap declared).

Fingerprints (all pairs): **version containers identical** (`algorithm_product_version_container` + `processing_parm_version_container` attrs equal, `version_equal=True` in `analysis.json`); **dynamic-input container nulls collapse** (ACH 44→0, ACM 12→0, LAP 6→0, SST 14→0, with key additions listed in `analysis.json`); `spatial_resolution` flips only where scout found it (`10km→10.0km` LAP, `2km→2.0km` SST; ACH/ACM/CTP already `2.0km/10.0km`); LAP gains a `band` dataset. Full pair keys/ETags/SHA-256 (where range fetch was complete): `reports/boundary_pairs.tsv` + `analysis.json:boundary`.

| Product | sr flip | dyn nulls | Minima 0.0-flip pixel test (good_only, stored vs recomputed) | Verdict |
|---|---|---|---|---|
| ACM | no | 12→0 | n/a (no minima scalars; counts/percents exact both sides) | **Clean** (tested claims) |
| ACHA | no | 44→0 | before 196.22 vs 196.25 (0.08 st); after 44.58 vs 44.56 (0.08 st) | **Clean** |
| ACHA2KM | no | 44→0 | 131.0 vs 130.93 (0.22 st); 33.91 vs 33.88 (0.11 st) | **Clean** (cloud_pixels falsified both eras — not a DO.15 effect) |
| ACHP2KM | no | 44→0 | 107.61 vs 107.62 (0.33 st); 122.87 vs 122.88 (0.36 st) | **Clean** (same caveat) |
| ACHT | no | 44→0 | 190.95 vs 190.95 (0.34 st); 195.04 vs 195.04 (0.18 st) — both above the 180 K clip | **Clean** (clip anomaly seen in other eras, not DO.15-linked) |
| CTP | no | 44→0 | 92.07 vs 92.07 (0.15 st); 91.24 vs 91.23 (0.25 st) | **Clean** |
| TPW | yes | 6→0 | 10.10 vs 10.10 (0.40 st); 10.97 vs 10.97 (0.16 st); `band` gained | **Clean** |
| DSI | yes | 6→0 | CAPE min 0.0 both sides **with recomputed 0.0** (reachable, not a flip); KI/LI/SI/TT minima ≤0.51 steps both sides | **Clean** |
| LVMP | yes | 6→0 | No minima scalars exist; percent/count claims pass both sides | **Clean** for tested claims (nothing else decidable in-file) |
| LVTP | yes | 6→0 | as LVMP | **Clean** for tested claims |
| SST | yes | 14→0 | **No pixel recompute** (25 MB full-disk; range-header only within budget): stored min 193.06→193.29 K, plausible | **Indeterminate** — writer touched (sr+dyn) but casualty undecidable from header evidence |

**Handoff to Lane D:** fingerprints (dyn-null collapse, sr flip, `band` gain, version-container invariance) reproduced unaided on pinpoint pairs for all 11 products; SST is the only DO.15-indeterminate product. **Sample limits:** one pair per product; a redefined population can still produce plausible scalars (RRQPE precedent), so “clean” means *no casualty in the tested within-file claims on this pair*, not proof of absence. Mesoscale pairs cross domains (M2→M1) and minutes (17:00:55→17:54:25).

Boundary pair provenance (s_time, SHA-256 prefix or ETag-only): full table in `reports/boundary_pairs.tsv`; SHA-256 present for ACHA/ACHA2KM/ACHP2KM/ACHT/CTP/DSI/TPW pairs, ETag-only for ACM/LVMP/LVTP/SST (range reads; ETags in `analysis.json`).

## 4. Census completion (remaining families, 1 current file each)

Header range-reads for large files; QA-grid percent tests only where the file is small. Generic flag-mapping fails for bitmask-style DQFs (ADP/ACTP/DMW/CPS percent ulps are huge under a naive meanings↔values zip — those are **mapping-inconclusive, not falsified**; per-product mapping work is a promotion prerequisite). CMIP/RadC percent tests are exact (5/5, 0 ulp, both denominators — no fill).

| Family | File (2026/340/18) | Scalars (n) | Decidable surface | Class | Revised priority |
|---|---|---|---|---|---|
| ADP | ADPM 170 KB | 22 (good-detection counts) | Exact counts `number_of_good_*` + 16 DQF percents (bitmask mapping TBD) | exact-int (counts) / undecidable (DQF mapping) | P2 (smoke/dust) |
| ACTP | ACTPM 100 KB | 16 | `total_number_cloudy_pixels` + Phase percents (mapping TBD) + 12 DQF percents | exact-int | P2/P3 |
| LST (+LST2KM same alg) | LSTM 137 KB | 22 (`min/max/mean/std_lst`, `number_good_retrievals`) | Envelope stats over good pixels + exact counts | envelope + exact | P2 |
| DMW | DMWM 143 KB | 24 (wind-speed stats + layer arrays) | Envelope over vectors + 23 percent attrs (vector DQF; 23 tests done, mapping inconclusive) | envelope | P2 |
| FSC | FSCM 84 KB | 21 | Envelope snow-fraction stats + 12 DQF percents (untested here) | envelope | P2/P3 |
| COD | CODC 3.9 MB | 35 | Envelope day stats; `percent_*_pixels` scalars dead (−999, scout) — do not build on them | envelope | P3 |
| CPS | CPSM 528 KB | 34 | Envelope + 11 DQF percents (10 generic tests mapping-inconclusive) | envelope | P3 |
| SST | SSTF (boundary pair) | 20 | Envelope + exact class counts (`total_number_of_*_ocean_pixels`); percent attrs overlap (sum >1 in scout sample — definitions overlap, treat per-class) | envelope + exact | P3 (25 MB/file ingest) |
| LSA | LSAM 213 KB | 22 | Envelope + `valid_pixel_count` | envelope | P3 |
| BRF | BRFM 482 KB | 46 (×5 bands) | Envelope per band + counts | envelope | P3 |
| SRB (DSR representative; PAR/RSR same alg per scout) | DSRF 37 MB | 29 (`min/max/mean/std_dsr` etc.) | Envelope + `retrieval_pixel_count` | envelope + exact | P3 (35 MB/file) |
| AICE | AICEF 6.5 MB | 33 | Envelope ice stats + pixel-class counts | envelope + exact | P3/P4 |
| AITA | AITAF 3.5 MB | 31 | Envelope + counts | envelope + exact | P3/P4 |
| AOD | AODC 8.4 MB | 31 (incl. `lat_band_*` arrays) | Envelope land/water + exact attempted/outlier counts | envelope + exact | P2 (TitanSkies smoke relevance) |
| CMIP | CMIPM C01 883 KB | 33 | Per-band envelope + exact `valid_pixel_count`; DQF percents exact 5/5 | envelope + exact | P4 for DO.15 (writer untouched per scout; sr still `1km/2km` here), P2 general-verification |
| MCMIP | MCMIPM 4.35 MB | 123 (16 bands) | As CMIP ×16 bands (header only here) | envelope + exact | P4 / P2 general |
| RadC | RadM C01 904 KB | 34 | Envelope radiance + counts; DQF percents exact 5/5 | envelope + exact | P4 / P2 general |

Full scalar inventories, grids, ETags: `data/census_records.json`, `reports/census.tsv`, `analysis.json:census`.

## 5. RRQPEF current-era recheck

**Absent.** Day listings `ABI-L2-RRQPEF/2026/{335..365}` (all of Dec 2026): **0 files every day** (31/31 days, `data/rrqpef_listing.json`). Context: `2026/300`=144 files, `2026/320`=0, `2026/334`=0 — production ceases sometime between doy 300 and 320 and does not resume in December. No Dec sample was possible; the scout's late-2026 absence is confirmed and extended to a full-month census. (Listing XML for this phase ≈64 KB.)

## 6. Honest failures / limits

1. **First-phase reader bug (recovered where possible):** scalar datasets of size 1 decoded as 1-element lists, so phase-1 full-download records for **ACM/LVMP/LVTP have empty DQF percent_tests** and **ACHT envelope used the wrong grid name** (`HT` vs actual `TEMP`). Consequences declared in tables: ACM DQF pixel tests n=2 files (boundary pair, post-fix), LVMP/LVTP pixel tests n=2 files each, ACHT envelope/percent pixel tests n=4 files (targeted reread: boundary pair + `2025/120/12` + `2026/340/18`). Scalar inventories and attrs for all 12 files/product are unaffected.
2. **Budget-stop recovery:** ACHA2KM current ×5 and all ACHP2KM were initially lost to the meter cap, then completed in deep2b (one TPW boundary file needed a retry after a connection reset). Final counts are 12/product as tabled.
3. **Pre-DO.15 stratum** begins at doy 120 in practice (doy 85/90 empty — §1); “pre” therefore means Apr–May 2025, not early 2025.
4. **SST pixel recompute not done** (budget): DO.15 verdict indeterminate (§3).
5. **Census percent mapping** for ADP/ACTP/DMW/CPS is inconclusive under generic mapping (§4); only CMIP/RadC (and deep products) have exact pixel percent tests.
6. **One boundary pair per product** (§3 limits); mesoscale pairs cross M1/M2 domains.
7. **ACHT min clip** and **DSI TT outlier** and **LAP 7,500-denominator file** are single-mechanism exceptions that claim designs must encode (§2.3–2.4).

## 7. Claim register entries (protocol template, condensed)

Template: `id | product | population (verbatim cell_methods) | claim | class | tolerance + derivation | Lean/SMT sketch | sample frame | verdict | effect if falsified | prerequisites`.
Cell-methods verbatim populations: ACH grids `…(good quality pixel produced)…` (§2.2); LAP grids (§2.2); ACM counts from `ACM` grid flag values (no cell_methods on `ACM`; BCM carries the LAP-style string). Lean/SMT sketches are uniform: exact-int = `count = ∑ᶠ (grid = flag)` in ℕ with `Fraction` equality cast to float32 bits; envelope = interval membership `stored ∈ [recomp − tol, recomp + tol]` with tol from packing step, checked in ℚ via `Fraction(scale_factor)`.

| id | product | population | claim | class | tolerance | sample | verdict |
|---|---|---|---|---|---|---|---|
| B-ACM-1 | ACM | ACM grid flags 0–3 | 4 `number_of_*` == histograms; 4 `percent_*` == float32(count/total_scalar) | exact-int | 0 ulp (≤2 ulp envelope) | 12 files, all eras | supported |
| B-ACH-1 | ACHA, CTP | DQF==0 ∩ valid (“good quality pixel produced”) | `cloud_pixels` == good count | exact-int | exact | 12+12 | supported (ACHA/CTP); **falsified** for ACHA2KM/ACHP2KM/ACHT (0/12, 0/12, 0/4) |
| B-ACH-2 | ACHA, ACHA2KM, ACHP2KM, CTP | good ∩ valid | min/max/mean/std (ddof0) envelope vs packed recompute | envelope | min/max ≤1 step, mean/std ≤½ step (+10 ulp32) | 12 each | supported (worst ≤0.55 st) |
| B-ACH-3 | ACHT | good ∩ valid (TEMP) | as B-ACH-2 | envelope | as above; min carve-out at packed-0 clip (stored floor 170.0) | 4 pixel / 12 scalar | supported except min-clip files |
| B-PCT-1 | ACH writer | DQF grid | `percent_*_qf` == float32(count/produced_nonfill) | exact-int | ≤2 ulp32 (observed 0) | CTP 60 distinguishing; meso 60–180 indistinguishable | supported (CTP-pinned) |
| B-LAP-1 | TPW, DSI, LVMP, LVTP | DQF grids | `percent_*_qf` (×3 DQF vars) == float32(count/10000) | exact-int | ≤2 ulp32 | TPW/DSI 240 (231 pass, 1 file anomaly); LV 40 ea. | supported with 7,500-file exception |
| B-LAP-2 | TPW, DSI | DQF_Overall==0 | `total_attempted_retrievals` == good count; envelope stats ×(1 / 5 indices) | exact-int + envelope | exact; envelope as B-ACH-2 | 12 each | supported; DSI TT carve-out when `*_outlier_pixel_count>0` |
| B-DO15-1 | ACM, ACH×4, CTP, TPW, DSI, LVMP, LVTP | as above | DO.15 boundary pair passes B-ACM-1/B-ACH-*/B-LAP-* on both sides; no sentinel minima flips | exact-int + envelope | as above | 1 pinpoint pair each | clean×10 (tested claims) |
| B-DO15-2 | SST | header only | sr/dyn fingerprints; minima plausible | diagnostic-only | — | 1 pair | **undecidable** (pixel recompute deferred) |
| B-CEN-1 | AOD, LST, FSC, LSA, BRF, COD, CPS, SRB, AICE, AITA, CMIP, MCMIP, RadC | per-product DQF (to pin) | envelope stats + exact counts exist and are claim-shaped | envelope/exact-int (sketch) | packing-step model as B-ACH-2 | 1 file each | sketches supported; pixel tests pending (CMIP/RadC DQF percents exact 5/5) |
| B-RRQ-1 | RRQPEF | S3 prefix listing | present in Dec 2026 | diagnostic | — | 31 day listings | **falsified (absent)** |

Promotion prerequisites (all): withheld frame (fresh era, e.g. 2026 doy 353+ or 2025 May pre-doy-120 once production start is pinned), per-product DQF flag-mapping tables for census families, SST full-file or full-grid range budget, ACHT min-clip rule (`packed_min==0 ⇒ stored_min ∈ [170,180]`), DSI TT outlier carve-out, LAP 7,500-denominator exception rule, and Lane D fingerprint gate (dyn-null/sr/band fingerprints rediscovered unaided).

## 8. Files in this evidence directory

- `REPORT.md` (this file); `scripts/lane_b.py`, `scripts/analyze.py`
- `data/`: `deep_records.json`, `deep2_records.json`, `deep2b_records.json`, `acht_reread_records.json`, `boundary_pairs.json`, `census_records.json`, `rrqpef_listing.json`, `analysis.json`, `analysis_log.txt`, `budget_ledger.jsonl`, `*_log.txt`
- `reports/`: `percent_denominators.tsv`, `envelope_stats.tsv`, `boundary_pairs.tsv`, `census.tsv`
