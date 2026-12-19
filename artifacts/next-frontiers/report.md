# Next Verification Frontiers — Where to Keep Digging

Synthesized from four parallel Ember lanes (evidence under `evidence/`):
within-product depth, GOES L2+ census, international/cross-satellite survey,
cross-file/archive-level claims. Ranking criterion: decidability strength
(exact > envelope) × proven/suspected yield × consumed-field impact ×
access/provenance × reuse of existing TitanSkies machinery
(exact-rational Z3 + scaled-int Lean + S3-ETag/GCS-MD5 supplier gate).

**Meta-lesson governing the ranking:** DO.15 (2025-05-21 1701Z G18 / 1731Z G19)
was a *writer-framework* deployment. Its fingerprints — `spatial_resolution`
"2km"→"2.0km at nadir", dynamic-input containers null→populated, version
strings unchanged — appear across **all** NSOF L2+ products, while scalar
casualties are so far confirmed only in FDC/RRQPE (`evidence/goes-l2plus/`).
Every frontier below is chosen to exploit that asymmetry: shared writer,
many products, cheap header-level fingerprints, exact per-file oracles.

## Tier 0 — Quick wins in products already carried (proven casualties)

### 0.1 Extend the fire checker to FDCF (P0)
Full-disk fire carries the identical scalar set and the **identical DO.15
casualty** — minima 400.76 K / 1356.1 m² / 14.22 MW pre-cut → 0.0/0.0/0.0
post-cut with 117 fire pixels (`evidence/goes-l2plus/CENSUS.md`). The FDCC
decoder/checker/Lean format ports directly (scene/timing only); expected
effort is the smallest of anything here. This also closes the last
unverified sibling of a promoted claim.

### 0.2 FDCC outlier-count claims (area + temperature falsified as documented)
Spot tests on 29+5 files (`evidence/within-product/REPORT.md`):

- **Area:** stored outlier count == stored area count in **27/27** nonempty
  files despite all values inside [4000, 4×10⁶] m² — the documented range is
  falsified; leading explanation is a km²-vs-m² parameter-units bug
  (internal limits [0.004, 4] compared against m² values). Pre-dates DO.15.
- **Temperature:** outlier ≡ 0 in 26/27 files despite 4–10 pixels/file
  below 600 K — [600, 1200] falsified in 25/27; mechanism unknown, so
  adjudication (candidate-definition search) must precede any claim.
- **Power:** outlier == count outside PUG 75–50,000 MW in **28/28** — exact,
  and proves the producer's internal limits are the PUG ones, not the
  file's widened [0, 200000].

Claim shape (per lane sketch): certain-out ≤ stored ≤ certain-out +
straddlers over production pixel intervals; count-population mismatch →
UNKNOWN (mirrors the −9 sentinel guard); Lean `FDCCOUT1` integer format
needs no scaling. Effort S. Impact class: dead-scalar archival (like the
minima) — certain yield, low consumption — but nearly free.

### 0.3 FDCC `standard_deviation_*` verdict
Population (not sample) std **confirmed** on 24 files (sample falsified at
exactly the √(n/(n−1)) factor); power matches to ~5e-9 median, temperature
~4e-6; area deviations (median +6.2e-3) explained by DN-0 clipping intervals
plus the internal −9 sentinel pixel. Claim needs an interval-box variance
formulation for area and era-aware singleton/empty handling
(−999 vs NaN vs ~0 fills are era-unstable → UNKNOWN). Effort M. Yield:
low for temp/power (passes), medium for area (interval claim), but it
completes the summary-stat block and would have caught a hypothetical
std-side DO.15 casualty.

### 0.4 RRQPE `total_rain_volume` era claim
Pre-DO.15 it is an uncapped sum over good pixels with rate >1 mm/h matching
to ≤3.2e-5 relative (the <100-capped variant is falsified by up to +25%);
post-cut it is −999 fill for 416 files (2025 doy161–2026 doy166), then NaN
for 112 (2026 doy191–288) — a second sub-era not previously isolated.
Formalize as: numeric-era volume claim (envelope n·step/2 + accumulation
bound) + fill/NaN era marker. Effort S–M. (RRQPE outlier count stays
rejected: no threshold fits, clipping destroys the >100 population —
undecidable.)

### 0.5 Cheap FDCC metadata claims (bundle with 0.2/0.3)
`total_number_of_pixels_with_fires_detected` == #{DQF0 ∧ Mask∈10–15,30–35}
in 34/34 files (DQF0-vs-any-DQF ambiguity unresolved in sample — pin via
cell_methods "good quality only" + a discriminating file search);
Mask/DQF `percent_*` attributes reproduce to ≤5e-8 relative as fractions
over produced pixels (≠40) in 5/5 files. Exact/envelope, header+histogram
only, effort S. GLM energies also pass a tight quantization envelope
(22,564/22,564 groups) and flash times to ±1 packed step — decidable
envelope claims on *consumed* science data (medium impact), effort M;
note GLM packed fields need the unsigned view and `event_time_offset`
range [−0.997, 19.65] s falsifies an exact [0,20] subset claim
(`evidence/cross-file/REPORT.md`).

## Tier 1 — GOES ABI L2+ expansion (DO.15 fingerprint first)

Census (`evidence/goes-l2plus/CENSUS.md`, 89 samples): GOES-19 carries 81
`ABI-L2-*` prefixes / 35 families; **every** family carries scalar summaries
and/or `percent_*` DQF attributes — there is no scalar-free class, CMIP/
MCMIP/RadC included. DO.15 fingerprint (format flip) is confined to v01r00
NSOF products FDC/RRQPE/SST/LAP; v02 products never flipped format; the
CMIP writer was untouched. Priority order:

1. **ACM (cloud mask)** — exact pixel counts + `percent_*_pixels` vs
   histograms; feeds downstream cloud/NWP chains. P1.
2. **ACH family** (ACHA/2KM/ACHT/ACHP/CTP cloud height) — envelope stats +
   exact `cloud_pixels`; one reader serves five prefixes. P1.
3. **TPW/LAP** (DSI, LVMP, LVTP precipitable water) — strongest DO.15
   fingerprint after FDC/RRQPE; envelope + count/pct claims. P1.
4. **AOD, ADP, LST, DMW, FSC, ACTP** — envelope/exact-count claims, pct
   attributes (ADP smoke/dust 16 pct attrs). P2.
5. **COD/CPS, SST, LSA/BRF, SRB, AICE** — decidable but larger/niche
   (SST/SRB full-disk 25–36 MB). P3.
6. **CMIP/MCMIP/RadC** — richest scalars (MCMIP: 64 scalars, 80 pct attrs)
   but writer untouched by DO.15 and L1b-adjacent claim types differ
   (radiance envelopes). P4 for this program; header-only pct-attribute
   spot checks remain cheap.

Access is uniform: public S3 (ETag provenance), range-read headers keep
samples at KB scale; full files only where pixel recomputation is needed.

## Tier 1 — International / cross-satellite

Ranked in `evidence/international/REPORT.md`:

1. **Himawari-9/8 AHI Cloud Mask (NOAA Enterprise, AWS `noaa-himawari9`)** —
   only candidate with scalars *verified in a real header*:
   `TotalPixel`, `TotalCloudMaskPixel`, clear-% and test percents over the
   5500² `CloudMask` grid; anonymous listing + range-GET verified; ETag
   provenance fits the existing gate. Claim: exact counts + clear %
   envelope (denominators pinned pre-flight; test percents diagnostic-only
   per the RRQPE lesson). Cost driver: 350 MB objects → HDF5 chunk
   range-reads / sparse sampling. **Best new-product candidate.**
2. **MODIS MOD14/MYD14 fire (C6.1)** — `FIREPIXELS` exact int + 4 QA
   percents (CMR-verified); no stored FRP sum (counts only — do not claim
   one). Earthdata login (free) required; provenance via S3 ETag captured
   at signed fetch (CMR carries no checksum). FIRMS-adjacent consumption
   makes even count claims valuable.
3. **MOD35 cloud QA** — `ClearPct250m`/`CloudCoverPct250m`/
   `SuccessfulRetrievalPct` (MD5 verified in CMR); shares the MODIS
   HDF4 reader with #2.
4. **Sentinel-3 SLSTR L2 FRP** — best provenance (CDSE MD5+BLAKE3) but
   summary-group existence inside `.SEN3` unverified; one free-token
   pre-flight decides contract vs closure-only.
5. **Landsat 9** — same promoted RADSAT claim as Landsat 8, verified
   anonymous MTL download; effort S, novelty low — port opportunistically.
6. Below cut until scalars verified under registration gates: MTG FCI CLD,
   GK2A AMI, FY-4 AGRI (effort H). Sentinel-5P/TEMPO: no stored scalars
   (geospatial-closure fallback only). ECOSTRESS: no CMR checksum.

## Tier 2 — New claim families (archive-level, cross-file)

From `evidence/cross-file/REPORT.md`, ranked:

1. **Processor-changepoint audits (highest meta-yield).** Pipeline:
   listing grid → fingerprint-stratified sample → existing per-file
   checkers run under *both* candidate semantics → slot bisection on
   flips → two-signal rule (semantics + metadata fingerprint) +
   indeterminate-stratum exclusion + declared-CCR allowlist + SHA-pinned
   boundary pairs. Proven yield: DO.15 (FDCC 100%, RRQPE ×55). Generalizes
   this investigation's manual method to every product/era; archive claim
   = sample-bounded conjunction of sealed per-file records (Lean adds
   nothing archive-level beyond per-file re-decide — honest scoping).
2. **Metadata-vs-PUG conformance (header-only, exact).** valid_range /
   _FillValue / cell_methods / flag tables vs era-pinned PUG per product.
   Proven instances: FDCC power widening 2019-07-25→29, RRQPE bounds
   [1,100] matching neither era. Cheapest claims in the portfolio
   (headers only, range-GETs).
3. **Time/gap completeness (exact vs listing oracle).** FDCC filename ↔
   coverage/created timestamps match at 0.0 s incl. tenths (4/4);
   sensing `t` is only interval-exact (+0.075 s) — claim must be
   interval-shaped. Archive completeness = enumerated-gap claims against
   S3 listings (283/288 slots on the DO.15 day, hour-17 gap localised).
4. **Longitudinal provenance.** All 859 sampled FDCC ETags single-part
   MD5-form, 3/3 local MD5 matches; same-key overwrite detection is
   listing-only. Cheap standing audit.
5. **MOD14→MOD14A1 aggregation** — the one true cross-file *equation*
   found internationally (exact MaxFRP per cell/day); medium effort,
   depends on MODIS access (#2 above).
6. Deprioritized: revision-consistency (0 duplicate slots in 1,159
   objects over 3 days — exact but zero observed yield; keep listing-level
   watch), mode-overlap pixel agreement (envelope/statistical only —
   diagnostic, never verdict).

## Explicitly rejected / not decidable

RRQPE outlier count (clipping destroys population); GLM pixel areas
(footprint geometry); Landsat `CLOUD_COVER_LAND`, Sentinel-2
`CLOUDY/SNOW_%` as exact claims (denominator semantics unresolved);
tighter IMERG monthly (interval-only stands); FDCC
`percent_uncorrectable_*`; exact mode-overlap equality.

## Suggested sequencing

1. **Sprint 1 (Tier 0):** FDCF port; FDCC outlier-count adjudication +
   claim; FDCC std claim; RRQPE volume era-claim. All reuse live
   machinery; three of four have proven or certain yield.
2. **Sprint 2 (Tier 1 GOES):** ACM + ACH-family + TPW/LAP checkers under
   one shared L2+ summary-reader; run changepoint pipeline (§Tier2.1)
   over their archives first as research diagnostics.
3. **Sprint 3 (Tier 1 intl):** Himawari CMSK header-range reader +
   counts/% contract; MODIS reader (MOD14+MOD35) after Earthdata access;
   SLSTR token pre-flight; Landsat 9 port when convenient.
4. **Standing:** metadata-vs-PUG header audits per product/era
   (Tier 2.2) and ETag longitudinal watch — cheap, continuous, and the
   earliest detector of the next DO.15-class event.

Consistency is not ground truth, as ever: every frontier above verifies
that a file's published statistics can agree with its own pixels — no more,
but (as DO.15benches) exactly where silent producer regressions hide.
