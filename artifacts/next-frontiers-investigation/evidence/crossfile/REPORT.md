# Lane D (Cross-File) — Full-Depth Investigation Report

Protocol: `artifacts/next-frontiers-investigation/protocol.md` (frozen 2026-12-19).
Pilot overlap declared: scout `artifacts/next-frontiers/evidence/cross-file/REPORT.md`
(listings/timestamps re-drawn fresh here where stated; local caches reused only as
ETag-verified probe bytes, declared per record). **Read-only re production** — all
writes under this directory. Lane B evidence dir `../goes/` was **empty at run
start**, so GOES diagnostics were run in-lane on TPW/DSI (LAP) + SST header-range
attempts (§1.4). Fresh downloads ≈25 MB total (pipeline 9.85 MB + ACM 0.90 MB +
GLM 0.26 MB + LAP 0.74 MB + SST range probes ≈13 MB), under the 60 MB cap;
`downloads/` holds 22 files / 11 MB (range probes not retained).

**Archive-claim honesty (applies everywhere below):** every archive-level statement
is a finite conjunction over the sampled per-file records listed in the JSON
evidence. There is **no archive-level Lean claim**; Lean/Z3 re-decides per file only.

## 1. Changepoint pipeline prototype (`changepoint_pipeline.py`)

Design implemented as specified: listing grid (S3 hourly prefixes, anonymous) →
stratification by listing features (mode × power-of-two size band; header
fingerprint fields on probes: `spatial_resolution`, version/dynamic-input
`algorithm_*_container` attr-key sets + input-presence sets, variable set/shapes,
summary `valid_range/_FillValue/cell_methods`) → systematic sample (every 48th
slot) → dual-semantics oracles copied/adapted bundle-side (FDCC: pixel-min vs
0-seeded min over DQF=0/mask-eligible present pixels, packed Temp/Area decoded,
stored stats screened by their own file `valid_range` exactly as production;
RRQPE: positive-only vs all-good moments over good DN<100 mm/h, tolerance
1 packing step + float32 ulp, copied from `ingest/rrqpe` logic) → bisection on
first flip (indeterminate slots skipped by outward scan) → two-signal rule
(semantics flip ∧ fingerprint flip in same bracket) → DO.15 CCR allowlist applied
**after** detection (labelling only) → SHA-pinned boundary pairs.

Two oracle defects found and fixed in-prototype (recorded for production register):
(a) summing per-pixel `Fraction`s over float32 values with tiny exponents blows up
denominator bit-length (process killed); mean is accumulated in float64, covered by
the production mean-tolerance term. (b) a ceil-division precedence bug produced a
2.1×10¹¹ DN threshold (caught by timing) — now production `_ceil_fraction` form.

### 1.1 Regression criterion — PASS on both products, unaided

Run: `changepoint_pipeline.py regression` → `changepoint_regression.json`
(24 probes: 12 fresh downloads, 12 local-cache bytes verified MD5==fresh-listing
ETag; fresh bytes 9,845,589).

| Product | Detected bracket (last pre → first post slot) | Known boundary | Match |
|---|---|---|---|
| FDCC G19 2025-05-21 | **17:26:17.3Z pixelmin → 17:56:17.3Z zero-seeded** (confirming 17:21 / 18:01) | 17:26 correct → 17:56 zero, 17:31–17:51 missing | exact |
| RRQPE G19 2025-05-21 | **17:30:20.5Z positive-only → 17:50:20.5Z all-good** (confirming 17:20 / 18:00) | 17:30 pos → 17:50 all (17:40 absent) | exact |

Both brackets are slot-adjacent in the listing universe (the missing slots are
absent from S3, §3). Two-signal: PASS both (FDCC: `spatial_resolution`
`2km→2.0km` + dynamic-input container key/input-set flip; RRQPE:
`spatial_resolution` flip). Both labelled `REGISTERED-DECLARED:DO.15.00.00`
post-detection. Boundary-pair SHA-256 pinned in JSON (FDCC pair fresh-downloaded;
RRQPE pair ETag-MD5-verified cache bytes, `etag_eq_md5=true`).

Indeterminate strata observed and excluded (not counted): FDCC Temp/Area stored
minima are range-screened to missing in both eras (0.0 outside summary
[600,1200]/[4000,4×10⁶]) so only Power adjudicates — same asymmetry as production;
RRQPE empty/zero-population cases would classify indeterminate by construction.
Stratification singleton declared: the truncated RRQPE 17:30 casualty file is the
sole member of size-band stratum `M6|17b` (142 in `M6|20b`) yet determinate.

**Production-population note (new, from oracle work):** in the post-DO.15
18:01 FDCC file the producer's stored power count is 37 vs 39 present eligible
pixels and the stored mean matches neither population's mean exactly while
min/max match — the producer's internal summary population excludes ~2 pixels
(outlier/internal-population effect; cf. parent FDCC report H3). The bundle
oracle therefore gates discrimination on min+max coherence, mean recorded-only.

### 1.2 New-product diagnostics (research-only, labelled) — Lane B dir empty

`generic_oracle` (summary-vs-pixel by `standard_name`, all-good vs positive-only,
pixel-min vs 0-seeded; **no verdict semantics claimed**), 3 files each:

- **TPW (ABI-L2-TPWM)** pre/post-DO.15 + current: all-good and positive-only
  populations coincide in every file (n_all=n_pos; all TPW values >0) ⇒ semantics
  **indeterminate** on these samples; fingerprint flips (`10km→10.0km at nadir`,
  hash changes, var-set/shapes stable). Two-signal rule: **no changepoint claim**
  (fingerprint-only flip, semantics signal absent).
- **DSI/LAP (ABI-L2-DSIM, LI/CAPE/TT/SI/KI summaries)**: all-good matches in all
  three eras for every index (positive-only falsified where discriminating, e.g.
  CAPE/LI/KI n_pos<n_all) ⇒ **no semantics flip at DO.15**; fingerprint flips
  (`10km→10.0km`). Registered as fingerprint-only era change.
- **SST (ABI-L2-SSTF)**: full files are 25.5 MB; range-GET prefix probes
  (1 MiB and 4 MiB) contain no `spatial_resolution` string in the 2025-05-21
  pre/post files (HDF5 global attrs live beyond the prefix / in scattered
  blocks — scout's goes-l2plus run recorded `2km→2.0km` using scattered range
  reads, declared overlap, not re-derived here); current-era prefix does contain
  `2.0km at nadir`. SST semantics diagnostics deferred (would cost 25 MB/file).

## 2. Metadata-vs-PUG conformance (header-only; `audits.py conformance`)

21 files: FDCC ×8 (2019-07-25 G16, 2019-07-29 G16, 2019-07-20 G17, 2021 G17 meso,
2025-05-21 pre/post G19, G18 2025, 2026 G19), RRQPE ×7 (2024 G16 ×2, 2025 G18/G19,
2026), ACM ×3 (fresh: 2025 pre/post DO.15, 2026), GLM ×3 (2026). PUG refs:
Vol.5 v3.0 text on disk (`pug-vol5-v3.txt`); FDCC Power v2.5 values from the
parent timeline log (v2.5 PDF not retained locally — printed ranges identical
in v2.5/v3.0 for the fields checked). Full headers + 30-row mismatch list:
`audits_results.json` (`conformance`). Grouped mismatches (field | era | file | PUG):

| Field | Era (files) | File value | PUG v2.5/v3.0 | Verdict |
|---|---|---|---|---|
| FDCC pixel `Power` + min/max/mean FRP summaries `valid_range` | 2019-07-25 G16 | [75, 50000] | [75, 50000] | match |
| same | **2019-07-29 → all later samples** (2021, 2025 pre/post, 2026, G18) | [0, 200000] | [75, 50000] | **MISMATCH — widening bracketed 2019-07-25→29 (regression case reproduced header-only)** |
| FDCC pixel `Temp`/`Area` `valid_range` | 2019-07 samples (G16 ×2, G17 ×1) | [0, **−6**] int16 | [0, 65530] | **MISMATCH — int16 overflow artifact (65530−65536=−6)** |
| same | 2021 G17 meso → 2026 | [0, 65530] uint16 | [0, 65530] | match |
| FDCC Temp summaries `valid_range` | all samples | [600,1200] | [600,1200] | match |
| FDCC Area summaries `valid_range` | all samples | [4000,4×10⁶] | [4000,4×10⁶] | match |
| RRQPE summary `valid_range`/`_FillValue` | 2024→2026 both eras | [1,100] / −999 | [1,100] / −999 | **attribute match both eras** |
| RRQPE summary `cell_methods` population ("…good quality pixels only) **where rain**") | pre-DO.15 | positive-only moments — **conforms** | "where rain" | match |
| same | post-DO.15 | all-good moments incl. zero-rate pixels — **falsified** | "where rain" | **MISMATCH (semantics, not attribute)** — `[1,100]` bounds match neither era's population: post-DO.15 population includes rate-0 pixels the bounds exclude; pre-DO.15 min is smallest positive float, not DN-decidable |
| GLM `event/group_time_offset` `_Unsigned`/scale/offset | 2026 ×3 | true / 3.814756e-4 / −5.0 | TRUE / 3.814756E-4 / −5.0 | match (numeric) |
| ACM sampled attrs (BCM/ACM/DQF/percent_*/outlier fills) | 2025 pre/post, 2026 | identical field-for-field in sampled vars; `spatial_resolution` = `2.0km` in **all three incl. pre-DO.15** | ACM PUG table not extracted in this lane | no mismatch claimed; ACM fingerprint did **not** flip at DO.15 on sampled pair (contrast FDCC/RRQPE/TPW/DSI). Note: `Cloud_Probabilities` uint16 carries `valid_range [0,1]` — recorded verbatim, PUG check deferred |

## 3. Time / gap completeness (`audits.py timegap`)

**FDCC timestamps (8 files, 2019 G16/G17 → 2021 → 2025 pre/post → 2026):**
filename `_s/_e/_c` − `time_coverage_start/end`/`date_created` = **0.0 s on 8/8**
(tenths included). Sensing `t` ∈ [start,end] 8/8; offset from exact midpoint
**+0.009…+0.080 s** (all positive) ⇒ exact claim = interval membership; midpoint =
envelope ≈±0.1 s (scout-consistent). 2026 files again show raw minima 0.0 in-file
(screened per §1.1 for Temp/Area).

**GLM time fields (7 files: 6×2026 cache spread + 1 fresh 2025-05-21; pooled
154,692 events):** filename/coverage/creation diffs 0.0 s and
`product_time`−filename_s = 0.0 s on 7/7. `*_time_offset`/`event_lat/lon` are
`_Unsigned=true` int16 storage — signed decode is nonsense (scout control
reproduced); unsigned decode with file scale/offset gives:
`event_time_offset` per-file min ∈ [−2.249, −0.997] s, max ∈ [19.478, 19.801] s,
fraction <0 s = **2.7–7.6 %**, fraction >20 s = **0** (153k+ events, group offsets
same shape). Precise invariant: decoded ∈ [−5.0, 20.0] by packing construction
(raw uint16 0…65535 ×3.814756e-4 −5); observed support ⊂ [−2.25, 19.80];
**[0,20] ⊆-claim is FALSE**; no era dependence detected (2025-05-21 file:
min −1.455, max 19.478, frac<0 4.1%). The negative tail (~1 s before window start,
frame-boundary events) must come from a declared GLM frame-timing envelope —
fitting [−2.25,20] post-hoc to these files would be the Landsat-trap. **Production
implication (register D6):** `ingest/glm/reader.py` reads IDs only, via signed
int64 cast; any future GLM time/geo checker must take the uint16 view first.

**Gap inventories (listing oracle, minute-slot identity for FDCC — sensing-start
seconds jitter 0.1 s/day-phase so exact-300 s grids misalign):**

| Inventory | Result |
|---|---|
| FDCC G19 2025-05-21 | 283 objects, **missing exactly {17:31,17:36,17:41,17:46,17:51}** (5 slots) — matches expected 283/288 |
| FDCC G19 current week 2026 doy347–353 | 347–350,352: 288/288 complete; **351: 287/288, missing {07:31}**; 353: 241 objects complete-in-span to last listed slot 20:01Z (in-progress day at listing time) |
| GLM G19 2026 doy145 | 4320/4320 slots (20 s cadence), 0 missing in span |

Claim shape formalised: *complete(except enumerated gaps G) relative to listing
oracle L and cadence grid (minute slots for FDCC)* — exact per inventory, with the
cadence contract external.

## 4. Provenance / revision watch (`audits.py census`)

Listing census, 9 day-prefixes, 3 products (incl. DO.15 day): FDCC G19
2025-05-20 (288), 05-21 (283), 05-22 (287), 2026-05-25 (288), 2026-12-19 (241
partial); RRQPE G19 2025-05-21 (143 — 10-min cadence, missing 17:40 slot),
2026-05-25 (144); GLM 2026-05-25 (4320); FDCF G16 2019-07-29 (144, 10-min cadence).
**Duplicate sensing-starts with distinct creation keys: 0 in all 9 inventories**
(0 pairs to download/diff; scout's 3-day zero result extended). All listed ETags
32-hex single-part in every inventory.

**ETag longitudinal spot check (no drift):** fresh FDCC listings vs scout-recorded
ETags — 2026-145: 288/288 keys, **0 changed**; 2025-141: 283/283, **0 changed**;
goes-l2plus `sample_keys.tsv` overlap (2 RRQPE DO.15 boundary keys): ETag match
2/2. Same-key overwrite would have shown here; none seen on sampled keys.

## 5. MOD14→MOD14A1

Design-only deliverable: `mod14_design.md` (exact claim statement, required
MOD14/MOD14A1 fields from the C6 User's Guide/LAADS spec, decidability split —
MaxFRP exact given cell assignment, cell assignment envelope at float32
geolocation boundaries, FireMask precedence undecidable until the C6 water/cloud
rule is pinned — and the credential-gated reopening test linked to Lane C).

## 6. Claim register (entries added by Lane D)

| id | claim (short) | class | verdict |
|---|---|---|---|
| D1 | FDCC/RRQPE DO.15 changepoint brackets (sample-bounded conjunction) | exact per file | **supported** (regression §1.1) |
| D2 | FDCC Power valid_range widening [75,50000]→[0,200000], PUG mismatch | exact (attr equality) | **supported**, bracketed 2019-07-25→29 |
| D3 | FDCC 2019 Temp/Area pixel valid_range int16 [0,−6] overflow | exact | **supported** (2019 samples only) |
| D4 | RRQPE cell_methods "where rain" semantics | exact per file (oracle) | **falsified post-DO.15** (supported pre) |
| D5 | FDCC filename↔coverage↔creation equality (0.1 s); sensing ∈ [start,end] | exact / envelope(±0.1 s midpoint) | **supported** 8/8 |
| D6 | GLM `event_time_offset` decoded ⊆[0,20] (unsigned view mandatory) | exact subset | **falsified** (2.7–7.6% <0); packing bound [−5,20] exact by construction; production reader implication noted §3 |
| D7 | Listing completeness except enumerated gaps (FDCC DO.15 day, current week, GLM day) | exact rel. listing oracle | **supported** per inventory |
| D8 | No duplicate sensing-starts (distinct creation) in censused inventories; ETag stability on scout-overlap keys | exact (listing) | **supported** (9 inventories; 573 overlap keys, 0 changed) |
| D9 | TPW/DSI semantics stable across DO.15 (DSI all-good; TPW indeterminate) | diagnostic-only | supported as diagnostic; fingerprint-only flips registered |
| D10 | SST DO.15 fingerprint flip | diagnostic-only | **deferred** (range-prefix inconclusive; scout-recorded, declared overlap) |
| D11 | MOD14→MOD14A1 aggregation equation | exact-int (MaxFRP) / envelope (cells) / undecidable (precedence) | **deferred-credential** (design in `mod14_design.md`) |

## Evidence index

- `changepoint_pipeline.py`, `changepoint_regression.json` (picks, boundary pairs, SHA pins)
- `audits.py`, `audits_results.json` (conformance/timegap/census/diagnostics)
- `mod14_design.md`, `downloads/` (22 fresh probe files, 11 MB)
- Run: `PYTHONPATH=. scripts/run_python.sh artifacts/next-frontiers-investigation/evidence/crossfile/changepoint_pipeline.py regression` and `…/audits.py <mode>` from repo root.
