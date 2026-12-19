# GOES ABI L2+ Expansion Census — DO.15.00.00 writer-fingerprint lane

**Date of evidence:** 2026-12-19 (current samples, GOES-19 slot `2026/353/18/`)
**DO.15 test window:** GOES-19, 2025-05-21 `2025/141/16/` (before) vs `2025/141/18/` (after the 1731Z G19 deployment; 16Z is <17:00Z)
**Buckets:** `noaa-goes19`, `noaa-goes18` (public S3, ListObjectsV2 via urllib + XML, `list_prefixes.py`)
**Method:** HTTP range reads (32–128 KiB blocks) of HDF5 object headers + scalar datasets only via `h5py` on a seekable range file-object (`census.py`, `phase2.py`); files ≤1 MB in phase 1 were downloaded in full for SHA-256. Pixel arrays were never knowingly downloaded except for whole small files ≤1 MB in phase 1.
**Download accounting:** phase 1 fetched 26,376,632 B; phase 2 + its listings brought the metered cumulative to 40,929,467 B; phases 3–4 fetched a further 3,067,893 B plus <~1 MB of unmetered listing XML. **Total ≈44 MB < 60 MB budget.** SHA-256 is recorded only where the whole file was downloaded; range-only samples carry `sha256=null` and their S3 ETag (from HEAD/listing) as provenance instead. All keys/ETags/sizes in `sample_keys.tsv` (89 rows); full headers/datasets/scalars in `current_probes.json`, `do15_probes.json`, `phase3_probes.json`, `phase4_probes.json`.

## 1. What exists on the public buckets

Root-prefix listings are saved as `list_noaa-goes19_root.json` / `list_noaa-goes18_root.json`.

- **GOES-19:** 81 `ABI-L2-*` prefixes + `ABI-L1b-RadC/F/M` + `GLM-L2-LCFA`. Grouped by stripping the mode letter (C/F/M) these are **35 families**.
- **GOES-18:** 84 `ABI-L2-*` prefixes. Differences from G19: G18 additionally has `ABI-L2-DSRC/DSRF/DSRM` and `ABI-L2-RSRC/RSRF/RSRM` (G19 has only `DSRF`/`RSRF`). No G18 file samples were taken in this lane (DO.15 G19 window used; G18's deployment was 1701Z, 30 min earlier).
- **Requested names with no prefix on either bucket** (listing-proven absence): `CLC*`, `CLD*` (nearest: `CCL*` Cloud Layer + `ACH*/ACTP/CTP`), `AOT*` (the product is `AOD*`), `DSF*` (nearest: `DSI*`, and G18-only `DSR*`), `LVST*`/`LSF*` (nearest: `LST*` / `LSA*`), `NDVI*`/`EVAI*`/`VEF*` (no operational vegetation-index ABI product on the public buckets), `SCE*` (nearest/successor: `FSC*` Snow Cover), `GHE*` (not an ABI product), `RRQPEC` (only `RRQPEF` exists), `AICEF`/`AITAF` exist only as full-disk.

35-family list (G19 modes): ACHA, ACHA2KM, ACHP2KM, ACHT, ACM, ACTP, ADP, AICE, AITA, AOD, BRF, CCL, CMIP, COD, COD2KM, CPS, CTP, DMW, DMWV, DSI, DSR, FDC, FSC, LSA, LST, LST2KM, LVMP, LVTP, MCMIP, PAR, RRQPE, RSR, Rad (L1b), SST, TPW. Plus GLM-L2-LCFA (separate instrument, already covered by TitanSkies).

## 2. Headline result — almost everything carries summary scalars

**There is no class-(c) product in the sample.** Every one of the 35 families (+ RadC, + GLM) carries file-level scalar summary statistics and/or `percent_*` attributes on its QA variable. This includes CMIP/MCMIP/Rad, which the lane brief expected to be scalar-free: single-band CMIP files carry `min/max/mean/std_dev_brightness_temperature` (or `*_reflectance_factor`), `valid_pixel_count`, `total_number_of_points`, `outlier_pixel_count` and 5 DQF `percent_*_qf` attributes; MCMIP carries the same per band for all 16 bands (64 scalars) plus 80 DQF percent attributes; Rad carries `min/max/mean/std_dev_radiance_value_of_valid_pixels`, pixel counts, Planck/focal-plane calibration scalars and DQF percents.

Classification (a = float/count summary scalars, decidable same-file; b = pixel QA with `percent_*` attrs mainly; c = none):

- **(a) float min/max/mean/std + counts:** ACHA, ACHA2KM, ACHP2KM, ACHT, CTP (all alg `ACH`), AICE, AITA, AOD (incl. `lat_band_*`[18] arrays), BRF, CMIP, MCMIP, Rad, COD, COD2KM, CPS, DMW, DMWV (over wind vectors), DSI, DSR, PAR, RSR, FDC, FSC, LSA, LST, LST2KM, SST, TPW, RRQPE, ACM (RTM-diff arrays[2] + exact pixel counts/percents).
- **(b) counts/`percent_*` attributes, no retrieval-variable float stats:** ACTP (`total_number_cloudy_pixels` + 6 `Phase.percent_*` + 12 DQF percents), ADP (6 `number_of_good_*` counts + 16 DQF percents), CCL (only `outlier_pixels` scalar + 3 DQF percents — weakest), LVMP, LVTP (RTM-diff arrays[7] + `total_attempted_retrievals` + 20 LAP percent attrs; **no min/max/mean of LVM/LVT themselves**).
- **(c) no scalars:** none found.

Two standing anomalies worth noting regardless of DO.15: COD/CPS `percent_daytime_pixels`/`percent_nighttime_pixels`/`percent_terminator_pixels` scalars and `daytime_cloud_pixels`/`nighttime_cloud_pixels` are `-999`/`-1` in every sample (before, after, current) — dead fields predating DO.15; DMW empty scenes use `minimum_wind_speed=1e9`, `maximum=-999`, `mean=NaN` sentinels in all eras.

## 3. DO.15 casualty test (G19, 2025-05-21 16Z vs 18Z)

`product_version`/`algorithm_version` containers were **identical before and after in every pair** (v01r00 for FDC/RRQPE/LAP/CMIP/Rad/SST; v02r00–v02r03 elsewhere) — the version strings really did not move. Dataset-name lists were identical except LAP products, which **gained a `band` dataset** after. Two writer fingerprints separate cleanly:

**Fingerprint 1 — `spatial_resolution` string flip `'2km at nadir' → '2.0km at nadir'` (resp. `'10km…' → '10.0km…'`) at DO.15**, in exactly the v01r00 NSOF products: **FDC (FDCM and FDCF), RRQPE, SST, DSI, TPW** (LAP). All v02r00+ products (ACH, ACM, ACTP, ADP, AOD, LSA/BRF, CCL, COMP, DMW, FSC, LST, SRB) already read `2.0km` **before** DO.15. CMIP/MCMIP/Rad read `2km` before, after, and in Dec-2026 current samples — never flipped.

**Fingerprint 2 — dynamic-input container:** for every NSOF L2 product tested, `algorithm_dynamic_input_data_container` went from many `'null'` values before (ACH 44→0, ACTP 28→0, COD 27→0, LSA 23→1, ACM 12→0, AOD 11→0, SST 14→0, LAP 6→0, FDC 3→0, SRB 4→0…) to fully populated pattern names after, with several keys renamed — under unchanged containers' version strings. CMIP/MCMIP/Rad dyn containers are trivial (0–2 keys, 0 nulls both sides) and unchanged; their `production_site` alone changed WCDAS→RBU. RRQPE dyn container (6 keys, 0 nulls) also unchanged. I.e. the DO.15 writer deployment touched the NSOF L2 writer used by (almost) everything except the CMIP/Rad path and, for this one container, RRQPE.

**Scalar casualties detected (same-file impossible/implausible values, not just change):**

- **FDCF — CONFIRMED, same as FDCC.** Before (16Z full disk): `minimum_fire_temperature=400.76`, `minimum_fire_area=1356.1`, `minimum_fire_radiative_power=14.22` with 101/101/120 contributing pixels. After (18Z): all three minima `0.0` with 117/117/136 pixels and 221 fires detected. The current Dec-2026 FDCF and FDCM samples also show all-zero minima. FDCM's DO.15 pair happened to be fire-free scenes (0 pixels both sides) where minima flipped `-999.0 → 0.0` — the empty-scene sentinel regime change consistent with the same 0-seeded running min.
- **RRQPEF — CONFIRMED (known lane).** `total_rain_volume: 1919241.75 → -999.0`; `minimum_rainfall_rate: 0.00305 → 7.9e-05`.
- **Everything else tested: minima remained plausible.** ACH 201.2→211.5 m; ACM RTM-diff minima ≈ −92…−17 → −89…−24 (arrays); AOD `min_aod550_land` ≈ −0.05 (its valid-range floor) both sides; LSA 0.0064→0.0079; CMIP `min_brightness_temperature` 201.8→200.8 K; COD minima 0.0 both sides (physically reachable, not evidence); LST 258.0→250.1 K; MCMIP per-band minima plausible both sides (reflectance minima 0.0 both sides, reachable at night); **RadC: an apparent sentinel flip (Planck/focal scalars → −999) dissolved under same-band control** — the first pair accidentally compared C08-before vs C04-after; the controlled C08/C08 pair (`phase3_probes.json`) shows identical Planck coefficients and plausible radiance stats both sides. SST 193.1→196.6 K. DSI/TPW minima plausible (CAPE minimum 0.0 both sides, reachable). FSC: CONUS pair plausible (1.0→1.0, max 100→90); the mesoscale pairs were all-`-999` no-retrieval scenes in both eras (inconclusive, not a casualty). AICE: no 16Z file exists; 15Z-before minimum 11.84 vs 18Z-after 11.17 (%), max 100 both — plausible.

So the writer demonstrably changed at DO.15 for the whole NSOF L2 family (Fingerprint 2), but the only *scalar* casualties found in this census are the two already-known products (FDC incl. its untested full-disk sibling FDCF, and RRQPEF). Absence of a detected casualty in one before/after pair is weak evidence per product (different scenes; a redefined population can still produce plausible-looking numbers, as RRQPE's moments did) — which is precisely why same-file checkers, not before/after eyeballing, are the product.

## 4. Ranked expansion candidates

Priority = decidability × writer-touch evidence × consumer impact ÷ effort. "Exact" = integer counts or percent-of-count equalities checkable exactly from pixels; "envelope" = float32 min/max/mean/std checkable only as intervals (TitanSkies fire/rrqpe Fraction-interval machinery applies).

| # | Product (TitanSkies name) | Scalars / decidable claims | Access (G19) | DO.15 flip evidence | Priority |
|---|---|---|---|---|---|
| 1 | **FDCF** (full-disk FDC) | Same scalars as FDCC: min/max/mean/std ×3 quantities + fire-pixel counts + 12 pct attrs. Envelope + exact counts | Public; ~1.9 MB/file, hourly FD | **Casualty confirmed**: minima →0.0 with 117+ fire pixels; sr flipped | **P0** — extend existing fire contract/decoder to FDCF mode; trivial effort, proven yield |
| 2 | **ACM** cloud mask | Exact: `number_of_{clear,cloudy,probably_*}` + `percent_*_pixels` vs ACM/BCM histograms, `total_number_of_cloud_mask_points`; envelope RTM-diff arrays[2]; DQF pct attrs | Public; M 0.30 MB, C/F larger; frequent cadence all modes | Writer touched (dyn nulls 12→0, key rename); sr already 2.0km; no scalar casualty in pair | **P1** — highest downstream leverage (feeds ACH/ACT/CCL/ADP and NWP/aviation cloud analyses); rrqpe-style reader |
| 3 | **ACH family** ACHA/ACHA2KM/ACHT/ACHP2KM/CTP | Envelope min/max/mean/std per quantity + exact `cloud_pixels`; 5 DQF pct attrs. One reader serves all 5 prefixes (identical alg container `ACH_v02r00`, dyn container) | Public; M 0.13–0.27 MB | Writer touched hard (dyn 44→0 + renames); minima plausible in pair | **P1** — 5 products per reader; cloud top is aviation/NWP-critical |
| 4 | **TPW (+LAP siblings DSI, LVMP, LVTP)** | TPW/DSI: envelope stats ×5 indices + exact `total_attempted_retrievals`; 20 pct attrs. LVMP/LVTP: pct-only (class b) | Public; M 0.08–0.18 MB | **Strongest fingerprint**: sr 10km→10.0km, gained `band` dataset, dyn 6→0; minima plausible | **P1** — TPW is core NWP moisture; LAP reader shared ×4 products |
| 5 | **AOD** (AODF/C) | Envelope `min/max/mean/std_aod550_{land,water}` + `lat_band_*`[18] stats + exact `aod550_retrievals_attempted_*`, outlier count | Public; C 3.4–6.8 MB | Writer touched (dyn 11→0); minima at −0.05 floor both sides | **P2** — direct TitanSkies smoke/air-quality relevance |
| 6 | **ADP** aerosol detection | Exact counts (`number_of_good_{dust,smoke}_retrievals`, detected counts) + 16 DQF pct attrs (ash/smoke/dust/nuc); no float scalars (class b) | Public; M 0.15 MB | Writer touched (dyn 7→0, aux keys dropped) | **P2** — smoke/dust mission-relevant; DQF is a 0–255 bitmask so pct-attr denominators need care |
| 7 | **LST / LST2KM** | Envelope min/max/mean/std + exact `total_pixels_where_lst_is_retrieved`, `number_good_retrievals`; 3 pct attrs | Public; M 0.18 MB | Writer touched (dyn 7→0); minima plausible | **P2** |
| 8 | **DMW / DMWV** | Envelope wind-speed stats + per-layer pressure arrays[3]; 23 pct attrs over vectors; exact `number_of_wind_vectors_in_atmospheric_layer` | Public; M 0.07–0.13 MB files (vectors, not grids) | Writer touched (dyn 8→0); empty-scene sentinels both eras | **P2** — AMVs are major NWP DA input; vector reader effort higher (repo already has wind-audit research readers) |
| 9 | **FSC** (SCE successor) | Envelope snow-fraction stats + 12 DQF pct attrs | Public; M 0.09 MB, C 0.33 MB | Writer touched (dyn 4→0); CONUS pair clean, M pairs empty-scene inconclusive | **P2** |
| 10 | **ACTP** cloud phase | Class b: exact `total_number_cloudy_pixels` + 6 `Phase.percent_*` (sum-checkable) + 12 DQF pct | Public; M 0.08–0.09 MB | Writer touched (dyn 28→0) | **P2/P3** — cheap; Phase histogram exact |
| 11 | **COD/CPS/COD2KM** (COMP) | Envelope day/night stats (night often −999 legitimately) + 11 DQF pct attrs; `percent_*_pixels` scalars are dead (−999 all eras — do not build claims on them) | Public; C 3.4 MB, F 25.8 MB | Writer touched (dyn 27→0) | **P3** |
| 12 | **SST** | Envelope stats + exact per-class ocean pixel counts + 4 pct attrs | Public but **F-only, 25 MB/file hourly** — ingest cost dominates | sr flipped 2km→2.0km (writer touched); minima plausible | **P3** — decidable but expensive per file |
| 13 | **LSA / BRF** | Envelope LSA stats / BRF×5 bands + exact `valid_pixel_count` | Public; M 0.15–0.39 MB | Writer touched (dyn 23→0/1); minima plausible | **P3** |
| 14 | **SRB: DSR/PAR/RSR** | Envelope stats ×2 vars + exact retrieval-pixel counts; 2 pct attrs | Public but **F-only, 35 MB/file** | Writer touched (dyn 4→0); already 2.0km | **P3** |
| 15 | **AICE / AITA** | Envelope ice-retrieval stats + many exact pixel-class counts | Public; F-only 3.5–6.7 MB hourly | Already 2.0km at 15Z-before; no 16Z file existed (cadence gap) | **P3/P4** — niche consumers |
| 16 | **CCL** | Class b-weak: 3 DQF pct attrs + `outlier_pixels` only; CF1–5/TCF/CL have no pct attrs or stats | Public; M 0.17 MB | Writer touched (dyn 12→0) | **P4** — thin decidable surface |
| 17 | **CMIP / MCMIP / RadC** | Surprisingly rich: per-band envelope stats + exact valid/total counts + DQF pct attrs (MCMIP: 64 scalars, 80 pct attrs) | Public; MCMIPM 4.3 MB, CMIPF 14.6 MB, RadC 2.6 MB | **Writer NOT touched**: sr stays `2km`, dyn trivial/unchanged, site WCDAS→RBU only; same-band Rad pair clean | **P4 for this lane** (near-zero DO.15-casualty probability) — but note for a general-verification lane: most-consumed products on Earth, envelope claims decidable; BT/radiance packing differs per band/day-night |
| — | GLM-L2-LCFA | Already covered (counts `event/group/flash_count` + pct attrs sampled: `flash_count=257` etc.) | Public, ~0.23 MB/20 s | Separate instrument/writer; not tested (out of ABI scope) | Covered |

Already covered / not candidates: FDCC (TitanSkies fire), RRQPEF (TitanSkies rrqpe), GLM (TitanSkies glm).

## 5. Supplier provenance

All products are on public S3 (`noaa-goes18`/`noaa-goes19`): anonymous listing + HEAD/GET work, and every sampled object carries an **ETag** (recorded per sample in `sample_keys.tsv`; for these single-part NetCDF objects the ETag is an MD5-formatted hex string, but treat it as opaque provenance, not a verified MD5, unless recomputed — full downloads ≤1 MB in phase 1 have SHA-256 instead). TitanSkies' existing S3-source pattern (SHA-256-pinned evidence) transfers directly; for >1 MB products (SST, SRB, AICE) a checker ingest must budget full-file downloads (25–36 MB/file) or adopt range-read verification, which this census shows is feasible for header+scalar claims but not for pixel-histogram claims.

## 6. Honest failures / limits

- **RRQPEF current sample failed**: no files in `2026/353/{16,17,18,19}`, `2026/352/18`, `2026/350/12` (the prefix exists and had files at `2026/050`, `2026/100`, `2026/160`, `2025/353` per listing). Production appears intermittent or relocated in late 2026; before/after DO.15 samples succeeded and the product is already covered.
- **AICE before-file absent at 16Z** (also 13Z/14Z/17Z/19Z on 2025-05-21; present 15Z and 18Z) — used 15Z as "before".
- **FSC mesoscale pairs inconclusive**: all-−999 no-retrieval scenes at 15Z/16Z/17Z/18Z on 2025-05-21; CONUS pair substituted and was clean.
- **ACM/DMW/AOD-lat-band array scalars** ([2]/[3]/[18]) were read only in phase 2 (size≤20), not phase 1 — values are in `do15_probes.json`, absent/`notread` in `current_probes.json` for a few arrays. No claim in §4 depends on the missing ones.
- **One pair per product**: a single before/after pair cannot prove a product casualty-free (RRQPE's redefined moments looked plausible). §3's "plausible" means plausible in that pair only.
- **G18 not sampled**: listing census only. G18's extra DSR/RSR C/M modes share the SRB alg container by naming; untested.
- **2KM-variant prefixes** (ACHA2KM, ACHP2KM, COD2KM, LST2KM) share alg containers with their base products in current samples (ACH/COMP/LST zips identical) and were not given separate DO.15 pairs.
- Range-read caveat: `bytes_fetched` for range samples counts 32–128 KiB blocks touched by HDF5 metadata traversal, not whole files; SHA-256 unavailable for those (ETag recorded).

## 7. Files in this evidence directory

- `CENSUS.md` (this file), `summary_current.tsv`, `do15_compact.txt`, `do15_diff.txt` (verbose), `sample_keys.tsv` (89 samples: key/size/ETag/SHA-256/method/bytes)
- `current_probes.json`, `do15_probes.json`, `phase3_probes.json`, `phase4_probes.json` — full globals/datasets/attrs/scalars per sample
- `list_noaa-goes19_root.json`, `list_noaa-goes18_root.json` — S3 root-prefix listings
- Scripts: `list_prefixes.py`, `census.py` (phase 1), `phase2.py` (DO.15 pairs), `phase3.py`/`phase4.py` (confound controls), `analyze_current.py`, `summarize.py`, `diff_compact.py`, `diff_do15.py`, `check_confound.py`, `analyze_rad.py`, `extract_bits.py`, `make_keys.py`, `range_probe.py`, `probe_dates.py` (all read-only re production code; nothing outside this directory was written except two listing JSONs briefly created in repo root and immediately moved here)
