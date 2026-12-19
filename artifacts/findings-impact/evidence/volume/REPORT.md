# Findings Impact #6 — RRQPE `total_rain_volume`: consumer census, misuse quantification, provenance

READ-ONLY re production code. All writes under this directory. Python via `scripts/run_python.sh`.
Protocol: `artifacts/findings-impact/protocol.md` (frozen 2026-12-19).
Premise (settled, not re-litigated): `total_rain_volume` numeric pre-DO.15 (uncapped sum over
DQF0 ∧ rate>1 mm/h pixels, ≤5e-5 rel; Lane A in
`artifacts/next-frontiers-investigation/evidence/within/REPORT.md` §4/D1–D2),
−999 fill 2025-05-21 → 2026-07-09, NaN after (flip 2026-07-09 14:40–17:00Z).
Open flag under resolution: “Check this one — moderate if consumed.”
Exact names: `total_rain_volume`, `accounted_rainfall_rate`, `accounted_rainfall_rate_bounds`.
Evidence: `volume_quant.py` / `volume_quant.json` (all numbers below), `raw/` (fetched surfaces).

## 1. Consumer census

Auth/scope limits declared up front: **GitHub code-search API returned 401 “Requires
authentication”** (`raw/gh_search.json`); **grep.app returned HTTP 429** (Vercel security
checkpoint HTML, `raw/grepapp.json`); **Sourcegraph streaming API completed with
`matchCount: 0` for both exact names but always with a “1 backend unavailable” warning**
(retry + `archived:yes fork:yes` variant identical; `raw/sourcegraph_total_rain_volume.txt`).
Absence claims below are therefore scoped to: exact-name web search, Sourcegraph global
(0 hits, backend-degraded), direct inspection of the named ecosystems, catalog APIs fetched
2026-12-19, and the literature found by exact-name + topic search. A private/internal
consumer cannot be excluded by this census.

| # | Surface | What was inspected | Scalar use? | Classification |
|---|---|---|---|---|
| 1 | This repo (TitanSkies) | `ingest/rrqpe/reader.py:61,95` reads `total_rain_volume` raw; carried as `stored_volume`, diagnostic-only under contract v2 (`reader.py:9`, `checker.py:18`, `evidence.py:90`, `docs/RRQPE_VERIFICATION.md:33`); research code labels it `threshold_sum`/`sum` but no verdict or product depends on it | Read, never claims/verdicts; guarded diagnostic | **operational-code (guarded, no consequence)** — the one demonstrated reader found, and it already assumes possible NaN |
| 2 | Satpy ABI L2 reader | `satpy/etc/readers/abi_l2_nc.yaml` fetched raw (`raw/satpy_abi_l2_nc.yaml`): RRQPE section exposes exactly one dataset, `rainfall_rate` = file variable `RRQPE` (lines 331–335); file type `abi_l2_rrqpe`. No scalar dataset (`total_rain_volume`, moments, counts) is declared | No — pixel grid only | **pixel-only** |
| 3 | AWIPS goesr (Unidata/NOAA) | TOWR-S RRQPE page (`raw/towrs_rrqpe.html`): AWIPS location “Derived Products → RR/QPE”, colormap `GOES-R/GOESR-L2/RRQPE1`, **sampling inches/hour (per-pixel readout)**, product `OR_ABI-L2-RRQPEF`, plugin goes-r, EDEX purge 1 day. Unidata `pqact.goesr` routes the RRQPE file by WMO header IXTF99/89 KNES. AWIPS displays/sample values come from the gridded super-ob, not a file scalar | No | **pixel-only / operational-display** |
| 4 | goes2go (blaylockbk) | Full source tree fetched via GitHub API; all `.py` files grepped (`raw/goes2go_data.py`): generic product/downloader + RGB recipes; no `total_rain_volume`, no RRQPE-specific variable selection | No | **pixel-only (generic download)** |
| 5 | METplus / MET toolchain | METplus Verification Datasets guide lists GOES ABI L1b and Aerosol L2 datasets, no RRQPE L2 dataset; METplus/MET grids-stat style use operates on gridded `rainfall_rate` fields configured by `obs_var_name`, never on file scalars. `dtcenter/METplus` repo tree search: no RRQPE path (API tree call for `main` returned Not Found — branch-name limit declared). No exact-name hit | No | **pixel-only (by architecture); plausible-only for custom obs configs** |
| 6 | MRMS/QPE validation toolchains | Enterprise ATBD v3 §4 (local copy in prior lane): validation is pixel scatter/Density vs gauge-adjusted MRMS and DPR, “fuzzy” 10-km neighbourhood pixel matching. No scalar-series validation | No | **literature-use (pixel)** |
| 7 | Hydrology (NWS RFC / USGS / university) | Exact-name web search returns only PUG/ATBD/ReadMe/spec pages (see §1.1). RFC/USGS/university operational QPE chains consume gridded QPE (MRMS/Stage IV/Enterprise grids via AWIPS/PDA), not ABI file scalars; no code hit found in scoped search | No hit | **plausible-only** (private/agency-internal code not censusable) |
| 8 | Earth Engine | Catalog page fetched 2026-12-19: GOES collections are `GOES_{16,17,18,19}_{FDCC,FDCF,MCMIPC,MCMIPF,MCMIPM}` only. **No RRQPE collection exists** (re-verified) | n/a | **catalog-absent** |
| 9 | Planetary Computer | STAC collections API fetched: 144 collections; GOES entries are only `goes-cmi` (CMI assets C01–C16/MCMIP) and `goes-glm`. **No RRQPE collection** | n/a | **catalog-absent** |
| 10 | Source.coop / kerchunk mirrors | source.coop site/API probed: web UI is JS-only, guessed API routes 404 — **inconclusive surface declared**. Canonical mirrors are the NOAA AWS buckets (`noaa-goes16/17/18/19`, file-level copies); no scalar-level kerchunk virtual dataset for RRQPE found | File mirror only | **catalog-copy (files), scalar-inconclusive** |
| 11 | NCEI / CLASS / THREDDS | Distribution mirrors of the same NetCDF files (file-level; THREDDS/ncss would subset variables only if a user explicitly requests the scalar — no evidence of such a service profile found) | File mirror only | **catalog-copy** |
| 12 | Literature (validation papers) | Exact-name search: **no paper plots or tabulates a `total_rain_volume` time series**; hits are PUG v2.5/v3.0, ATBDs, ReadMes. Topic papers all use the pixel field: Sun et al. 2021 (Tang-group cross-validation, *Remote Sens.* 13, 4030) clipped GOES-16 QPE pixels to CONUS, aggregated 10-min pixels → hourly → daily/seasonal accumulations and compared PDF/accumulation totals vs GC-MRMS (full text: zero occurrences of `total_rain_volume`); Enterprise ATBD validation (§6 above); IMERG/MRMS comparison papers use their own gridded accumulations, not the ABI scalar | No | **literature-use (pixel), scalar absent** |

### 1.1 What the exact-name web surface actually contains
`"total_rain_volume" GOES RRQPE` web search returned 5 hits, all specification-side:
PUG Vol.5 v3.0, baseline ATBD, a California open-data copy of the PUG, the TOWR-S
training page, and the G16 Full-validation ReadMe. `"accounted_rainfall_rate" code`
returned the same PUGs plus unrelated radar-QPE code (Py-ART `retrieve.qpe`, cmac,
mtorwaradar) that never references the GOES variable. No GitHub repository, notebook,
dashboard, or paper consuming the scalar was found on any surface that responded.

**Census verdict:** the decisive question — *who consumes the scalar?* — has **no
demonstrated external consumer** in scope. Every inspected ecosystem that touches RRQPE
(Satpy, AWIPS, goes2go, METplus-style verification, MRMS validation, the validation
literature) consumes the **pixel grid `RRQPE`** (+ DQF). The only demonstrated scalar
reader is this repo's own guarded diagnostic path. The baseline product is additionally
being retired in favour of the Enterprise product (§3), shrinking the forward-looking
operational surface further.

## 2. Misuse quantification (`volume_quant.py` → `volume_quant.json`)

### 2a. The unit trap exists even in the numeric era (pre-DO.15)

The stored field (`units = mm h-1`, long_name “sum of rainfall rate…”) is an **unweighted
sum of rates over rain pixels**: `Σ rate_i` [mm/h × pixels]. It is **not** an
area-integrated volume flux `Σ rate_i·A_i` [mm·km²/h = 1000 m³/h per unit], and it is not
a depth. Three numeric-era files (first/middle/last of the 144) were integrated exactly:

| File (sensing) | Stored | n rain px | Mean rate | Rain-weighted pixel area | Area-integrated ÷ stored |
|---|---|---|---|---|---|
| 2025-01-15 00:00Z G19 | 2,561,486 | 267,333 | 9.58 mm/h | **7.47 km²** | **7.47×** |
| 2025-03-15 12:00Z G19 | 2,503,091 | 304,929 | 8.21 mm/h | **5.89 km²** | **5.89×** |
| 2025-05-15 18:30Z G18 | 2,754,578 | 416,078 | 6.62 mm/h | **5.35 km²** | **5.35×** |

Method: per-pixel areas from the fixed grid computed geometrically — spherical-earth ray
intersection for scan angles `x_image/y_image`, pixel area from corner finite differences
on the sphere (Re = 6378.137 km, H = 35786.023 km from file projection attrs; step
5.6e-5 rad). Validation against the files' own `geospatial_lat_lon_extent`: computed
north-edge-centre latitude 80.71° vs file 81.33°, equator-edge longitude within 0.6° —
spherical approximation good to <1° at the limb, far better at rain latitudes. Pixel-area
range over rain pixels: 4.02–14.2 km² (median 4.8–8.0 km²) — the nominal “2 km ⇒ 4 km²”
assumption itself understates rain-weighted area by a further 1.34–1.87×.

Consequences of each plausible misreading (using the ratios above):
- Read as area-integrated mm·km²/h → **understates true integrated flux by 5.3–7.5×**
  (81–87% low). With nominal 4 km² instead of true areas: still 5.3–7.5× low vs stored-as-integrated,
  and the nominal-4 estimate under-integrates by 34–87%.
- Read as m³/h → understates true volume flux by **~5,300–7,500×** (area factor × 1000 m³ per mm·km²).
- Read as a depth/mean rate (mm/h) → **overstates by n_rain_pixels ≈ 2.7–4.2×10⁵×**.
- Even dimensioned correctly as “sum of rates”, cross-satellite/cross-time comparisons are
  confounded by pixel-area weighting (G18 vs G19 rain-weighted areas differ by ~40% in this
  3-file sample) and by the DQF0∧>1 mm/h population definition, which a name-only consumer
  cannot recover from the variable alone.

### 2b. Era-series corruption in a naive concatenated record

Local cache rescan (672 files, re-derived here): numeric **144** (2025-01-15→2025-05-15),
−999 fill **416** (2025-06-10→2026-06-15), NaN **112** (2026-07-10→2026-10-15).
Duration-weighted at 10-min cadence over 2025-01-01→2026-10-15 (era boundaries per premise):
**numeric 21.6%, −999 fill 63.4%, NaN 15.1%** — i.e. **78.5% of a 2025–2026 concatenated
scalar record is non-numeric** for this variable. By cache count: 21.4% / 61.9% / 16.7%.

Naive statistics on the real 672-file cache series (`volume_quant.json: real_local_series`):
- Raw (mask off, −999 as a number), pandas: sum 413,199,490; **mean 737,856**; count 560.
- Numeric-only truth: sum 413,615,074; **mean 2,872,327**; count 144.
- → Raw mean is **−74.3% biased** (denominator inflated by 416 fills; each fill offsets a
  sum by only −999 against ~2.9×10⁶ values, i.e. −0.10% on the total sum — the *mean*
  dilution and the negative-spike series shape are the damage, not the sum offset).
- Calendar-2025 cache only (368 files: 144 numeric + 224 fill): raw pandas mean
  **1,123,346 vs numeric-only 2,872,327 (−60.9%)**.
- Xarray-masked (default, §2c): mean 2,872,327 over count 144 — arithmetically “correct”
  for the numeric era, but **78.6% of records silently vanish**; a full-period mean/sum
  computed this way is a numeric-era (Jan–May 2025) statistic masquerading as a
  2025–2026 statistic.

### 2c. Silent vs loud, per stack (synthetic demo + real-file check)

Synthetic 18-point series (6× ~2×10⁶ numeric, 6× −999, 6× NaN) in `volume_quant.json: synthetic_demo`:

| Reader behaviour | Sum | Mean | Failure mode |
|---|---|---|---|
| pandas, raw −999 as number (skipna) | 11,994,006 (−5,994 vs truth) | 999,500 (**−50%**) | −999 enters arithmetic; NaN era silently skipped |
| pandas, xarray-masked (−999→NaN) | 12,000,000 (numeric sum) | 2,000,000 (numeric-era mean) | **Silent dropout**: 12/18 points vanish, no error/warning |
| numpy `sum/mean`, raw | NaN | NaN | Loud (NaN propagation) once NaN era present |
| numpy `nansum/nanmean`, masked | 12,000,000 | 2,000,000 | Silent dropout (explicit skipna) |
| xarray sum/mean, raw (skipna default) | 11,994,006 | 999,500 | −999 treated as data |
| xarray, masked, `skipna=False` | NaN | NaN | Loud |

Verified on real files (`xarray_decode_check` in JSON): with `decode_cf=True` (the xarray
default) the −999 era reads as **NaN** (because `_FillValue = −999.0` is present in-file in
**all** eras — §3), and the NaN era reads as NaN; with `decode_cf=False`, −999 is exposed
as a number. Pipeline consequence:
- **Default xarray/pandas stacks fail silently** across both era flips: the series simply
  ends in 2025-05 while the pixel product continues to 2026-11 retirement. Any downstream
  “total rainfall volume trend 2025→2026” from masked scalars is an artefact of dropout.
- **Raw/netCDF4-unmasked stacks fail semi-loudly in the −999 era** (visible −999 spikes
  against ~10⁶ values; −74% mean bias on the real cache) and **loudly (NaN) in the NaN era**
  under numpy, but still silently under pandas/xarray skipna defaults.
- No stack behaviour recovers a correct full-period scalar series, because the information
  (the sum) genuinely stops being computed after 2025-05-21.

## 3. Provenance

### 3.1 PUG definition (verbatim, v2.5 and v3.0 identical for this variable)
Table 5.17.6-2, both versions (prior-lane excerpts `pug-v2.5-sec5.17.1.txt`,
`pug-vol5-v3-sec5.17-excerpt.txt` lines 21402–21413):

> `total_rain_volume` — float, n/a — long_name: “sum of rainfall rate for good quality
> pixels where it is raining (i.e., where rainfall_rate is > 1 mm h-1)” —
> `_FillValue −999.0` — units `mm h-1` — coordinates: accounted_rainfall_rate latitude
> quantitative_local_zenith_angle solar_zenith_angle t y_image x_image —
> cell_methods: “accounted_rainfall_rate: sum latitude: sum … t: sum area: sum
> (interval: 0.000056 rad comment: good quality pixels only) where rain”

Prose §5.17.1 (both versions): “the total rain area (total_pixels_with_rain) and total
rain volume (total_rain_volume) variables are based on good quality pixels and rain rate
being greater than 1 mm/h”. Companion rows: `accounted_rainfall_rate` value **1.0**,
`accounted_rainfall_rate_bounds` **[1.0, 100.0]** (note: bounds imply a ≤100 cap that the
numeric-era files do **not** implement — Lane A falsified the capped variant; the variable
is uncapped in practice while its bounds coordinate advertises 100).

Notable: unlike the moment scalars, `total_rain_volume` has **no `valid_range` row** in
either PUG version.

### 3.2 In-file attributes by era (extracted here, `volume_quant.json: attrs_by_era`)
Identical across numeric / −999 / NaN exemplar files: long_name as above,
`_FillValue = -999.0`, `units = mm h-1`, same coordinates/grid_mapping/cell_methods,
`accounted_rainfall_rate = 1.0`, bounds `[1.0, 100.0]`, same moment `valid_range [1,100]`.
Global `spatial_resolution` changes “2km at nadir” → “2.0km at nadir” at DO.15 (marks the
−999 era, **not** the 2026 −999→NaN sub-era).
**Verdict on documented fill:** −999 *is* the documented `_FillValue` in both PUG versions
and in-file in all eras — the 2025-05-21→2026-07-09 era is a writer emitting its declared
fill because the computation was dropped. The post-2026-07-09 **NaN is not documented
anywhere**: the stored value is NaN while `_FillValue` still declares −999. A reader that
trusts `_FillValue`/`valid_range` metadata (none exists for valid_range here) has no
in-file basis to expect NaN; conversely the −999 era is detectable only via the value
itself (or, incidentally, as `== _FillValue`).

### 3.3 OSPO / ReadMe announcement hunt (re-verified here)
Prior-lane evidence (`artifacts/rrqpe-moments-impact/evidence/docs/`, re-grepped):
DO.15 announced 2025-04-30, 2025-05-05, 2025-05-21 — `total_rain_volume` occurrences:
**0 in all three**; RRQPE mentioned in none. G19 Beta (2024-10-24) and Provisional
(2025-02-13) ReadMes: no volume/statistic-change content. PUG v2.5→v3.0 (2025-09-11):
§5.17 volume row unchanged (above) — the v3.0 revision did **not** document the loss.
Later notices through 2026 (fetched here, `raw/ospo_retirement_20261030.html`):
the baseline-product retirement sequence (proposed 2026-09-01, final reminder
2026-10-30, effective **2026-11-02 1500Z**, replaced by Enterprise
`ABI-L2-FLDK-RRQPE-AWIPS` active via PDA since 2024-06-20) contains **zero occurrences of
“volume”** and announces no fill/deprecation change for the scalar. No OSPO message,
ReadMe, ATBD, or PUG revision through 2026 announcing the volume computation loss or the
−999→NaN writer change was found. (The July 2026 NaN flip has no candidate announcement;
it precedes the retirement notice by ~2 months and is not explained by it.)

**Provenance verdict:** documented definition and −999 fill, undocumented computation
loss (DO.15, silent), undocumented NaN writer change (2026-07-09), product retirement
announced without reference to the scalar (2026-11-02).

## 4. Grade — resolving “moderate if consumed”

The conditional is **not discharged as demonstrated harm, and not discharged as zero risk**.
Scoped census found no external consumer of the scalar; conditional harm if such a
consumer exists is quantified and real (unit trap 5–7× even in-era; 78.5% of a
2025–2026 record non-numeric; silent dropout under default stacks). Grades:

| Axis | Demonstrated (observed) | Latent (plausible, conditional on an undiscovered consumer) |
|---|---|---|
| Operational | **Negligible** — AWIPS/forecast/verification chains inspected are pixel-grid consumers; baseline retiring 2026-11-02 to Enterprise grids; only reader found (this repo) is guarded diagnostic-only | **Low** — a monitoring/dashboard scalar-grep would break silently (masked dropout) or with −74% mean bias (raw); no evidence one exists |
| Scientific-literature | **Negligible** — validation literature is pixel-based (ATBD, Sun et al. 2021); no `total_rain_volume` series in any paper found | **Low–moderate** — unpublished/reanalysis scripts concatenating scalars would inherit the 5–7× unit error + era dropout; evidence of such scripts: none found |
| Archival | **Low** — no catalog publishes the scalar (EE/PC absent; NCEI/CLASS/THREDDS are file mirrors); the files themselves remain correct for pixel use | **Moderate** — any archival scalar time-series built pre-retirement is 63% fill + 15% NaN by duration and mislabelled as volume; this is exactly the “moderate if consumed” branch, applicable to archives/reuse rather than operations |

**Resolution of the open flag:** downgrade from assumed-moderate to
**“moderate-if-consumed confirmed as a conditional; no consumer demonstrated in the
scoped census (2026-12-19, auth-limited code search declared in §1). Operational:
negligible demonstrated / low latent. Scientific: negligible demonstrated / low–moderate
latent. Archival: low demonstrated / moderate latent.”** The single most consequential
fact for any future consumer is not the fill flip but the pre-existing unit trap:
even a perfect numeric-era consumer of `total_rain_volume` was not holding an
area-integrated rain volume, in any era the variable existed.

## Evidence index (this directory)
- `volume_quant.py` — era rescan (672), attrs-by-era, area-integration (3 files), synthetic
  pandas/xarray/numpy demo, real-file xarray decode check. Run:
  `scripts/run_python.sh artifacts/findings-impact/evidence/volume/volume_quant.py`
- `volume_quant.json` — all numbers cited above
- `raw/satpy_abi_l2_nc.yaml` — Satpy RRQPE = pixel dataset only (lines 331–335)
- `raw/goes2go_data.py` — goes2go generic downloader, no scalar use
- `raw/towrs_rrqpe.html` — AWIPS RR/QPE pixel display, inches/hour sampling
- `raw/ospo_retirement_20261030.html` — 2026-11-02 baseline retirement, zero “volume” hits
- `raw/gh_search.json` (401), `raw/grepapp.json` (429), `raw/sourcegraph_total_rain_volume.txt`
  (matchCount 0, backend-missing warning) — census limit evidence
- Prior-lane provenance (not duplicated): `artifacts/rrqpe-moments-impact/evidence/docs/`
  (PUG v2.5/v3.0 §5.17 excerpts, DO.15 OSPO messages, G19 ReadMes, REPORT.md §§1–2);
  Lane A definition/eras: `artifacts/next-frontiers-investigation/evidence/within/REPORT.md` §4.
