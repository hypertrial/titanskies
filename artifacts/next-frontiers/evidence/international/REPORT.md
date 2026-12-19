# International / cross-satellite expansion — same-file formal verification candidates

Lane: CROSS-SATELLITE / INTERNATIONAL EXPANSION. Read-only re production code.
Evidence in this directory only. Samples total ≈0.3 MB (limit was 50 MB).

Empirical access probes were run 2026-12-19 (full log: `probe-log.md`).
Status words: **verified** = actually observed this session; **unverified** = needs a
pre-flight download before any claim is contracted. No authenticated download was attempted.

## TitanSkies claim shape assumed (from existing products)

Exact-rational recomputation from raw file values → integer counts (no tolerance) and/or
stored summary statistics inside a stated envelope (packing step, float32 ulp at magnitude,
printing rounding) → Z3 decides + exports SMT-LIB → Lean re-decides from scaled integers
(count lines, or percent interval multiplied through denominators) → a verified contradiction
(UNSAT) additionally requires a **supplier checksum** (e.g. S3 ETag/MD5, GCS MD5, CDSE
MD5/BLAKE3, CMR MD5), else the verdict is forced UNKNOWN. HDF4 (MODIS) would be a new
reader; NetCDF4/HDF5/coordinate-TIFF readers are reused patterns (GOES FDCC, VIIRS,
Sentinel-2 SCL, Landsat QA).

## Ranked table

| # | System / product | Decidable same-file claim (sketch) | Stored scalar verified? | Access (empirical) | Provenance mechanism | Yield / effort |
|---|---|---|---|---|---|---|
| 1 | **Himawari-9/8 AHI-CMSK** (NOAA Enterprise Cloud Mask on AWS `noaa-himawari9`, **not** JMA HSDC) | `TotalPixel == count(CloudMask != fill)`; `TotalCloudMaskPixel == count(valid CloudMask)`; `ClearProbClear == 100·(#{0,1})/denominator` in float32+printing envelope (denominator pinned pre-flight). Secondary: `CloudMaskBinary==1 ⟺ CloudMask∈{2,3}` per pixel. | **Yes** — variable names, shapes, flag meanings read from a real 262 kB header range (see below) | **Anonymous ✓** S3 list + range GET 206 on `noaa-himawari9` | S3 ETag (MD5), e.g. `b7a6c537…` (same gate form as GOES) | Yield M / Effort M–H (350 MB files; selective chunk range-reads needed) |
| 2 | **MODIS Terra/Aqua MOD14/MYD14 C6.1** fire | `FIREPIXELS == count(Fire_Mask ∈ fire classes)` (exact int); `QAPERCENT{GOOD,OTHER,NOTPRODUCEDCLOUD,NOTPRODUCEDOTHER} == 100·class-group counts/total` (±½ pp if integer-rounded, pinned pre-flight) | **Catalog-verified** (CMR AdditionalAttributes mirror file metadata; in-file field names to pin) | Free Earthdata login: HTTPS GET **401** verified; CMR metadata anonymous ✓; S3 direct anon 403 | LPCLOUD CMR carries **no** checksum (verified “Not provided”); S3 ETag after signed Earthdata download | Yield M–H (core fire lane) / Effort M (new HDF4 reader, shared with #3) |
| 3 | **MODIS MOD35_L2/MYD35_L2 C6.1** cloud mask | `ClearPct250m`, `CloudCoverPct250m`, `SuccessfulRetrievalPct == 100·(250 m pixel counts)/(stated population)` (±0.005 pp printing + float32 ulp) | **Catalog-verified** (partially: night granule values 0/0/100; daytime pin needed) | Free Earthdata login: GET **401** verified; CMR anonymous ✓ | CMR UMM **MD5 verified** (e.g. `41dfc165…` = S3 ETag) | Yield M / Effort M (same HDF4 reader as #2) |
| 4 | **Sentinel-3 SLSTR L2 FRP** (S3A/B, `SL_2_FRP___`) | *Conditional:* `n_fires == count(fire_mask=alarm)`; `stored FRP sum == Σ exact-rational float32 FRP over alarm pixels` (float32-accumulation envelope) — only if the PFS summary group exists as in the S3 L2 family; **pin on one token download** | **No** — internal summary unverified | Free CDSE account: OData/STAC metadata anonymous ✓; download GET **401 “Token not found”** verified | **Best available:** CDSE OData `MD5 + BLAKE3` per product (verified) | Yield M (FRP is operationally consumed) / Effort M–H (68 MB `.SEN3` zip of NetCDFs) |
| 5 | **Landsat 9 C2 L2** (same QA products as L8) | Identical to promoted Landsat claim: QA_RADSAT reserved-bit discipline; QA_PIXEL clear-bit counts exact | Yes (same § as L8; MTL sample saved) | **Anonymous ✓ via Planetary Computer** SAS-sign → MTL GET 200 (13,494 B saved); LandsatLook STAC anonymous ✓; USGS AWS S3 anon 403 (requester-pays) | LandsatLook STAC `file:checksum` per asset (verified for `qa_pixel`) | Yield L (expect SAT; continuity value #§Cross) / Effort **S** (reuse checker) |
| 6 | **MTG FCI L2 CLD** (and FRP product) | *Conditional:* stored cloud-fraction summary `== 100·count(cld cloudy)/count(valid)` if present in FCI L2 format; else fallback = flag-class/dimension/geospatial closure only | **No** | Free EUMETSAT registration (Data Centre OAuth). Portal SPA 200 verified; guessed API path 404 — catalogue path **not pinned** | Unknown (unpinned — gate risk) | Yield ? / Effort H (new format+geometry, huge cadence files, auth) |
| 7 | **GK2A AMI L2** cloud/fire (KMA NMSC) | *Conditional:* any stored pixel-count/percent QA attribute vs mask counts — **pin in pre-flight**; fallback = dimension/geospatial closure | **No** | Free NMSC registration (Korean site); site 200 verified, data-search page errors without session | Unknown (unpinned — gate risk) | Yield ? / Effort H (docs/language, auth, reader) |
| 8 | **FY-4A/B AGRI L2** cloud/fire (CMA NSMC) | *Conditional:* as GK2A — stored count/percent or geospatial closure; **pin in pre-flight** | **No** | Free NSMC registration (login window present in portal HTML, verified) | Unknown (unpinned — gate risk) | Yield ? / Effort H |

Surveyed below the top-8 cut (no stored scalar found; fallback claims only): Sentinel-5P
TROPOMI, TEMPO, ECOSTRESS, GEDI. JMA HSDC official Himawari L2 (fire/cloud in HSD format)
is **not** the AWS product in row 1 and remains registration-gated via JMA — see notes.

## Claim sketches (TitanSkies style)

Common Lean note: count claims → integer line (`GLM1`-style). Percent claims →
`|100·count·scale − stored·scale·total| ≤ eps·scale·total` in integers (`SCL1`-style;
Sentinel-2 precedent, 2 float32 ulps at 100). FRP float32 sums → exact `Fraction` sum,
scaled-integer Lean form as in the VIIRS checker (supplied-sum precedent).

### 1. Himawari-9 AHI-CMSK — VERIFIED structure

Real header (first 262,144 B of the 350,598,080 B object
`AHI-L2-FLDK-Clouds/2025/12/19/0000/AHI-CMSK_v1r1_h09_…nc`, ETag `b7a6c537ca87d103…`;
inventory in `CMSK_h09_header_inventory.txt`):

- `CloudMask` int8 (5500×5500), `_FillValue=-128`, `valid_range=[0,3]`,
  `flag_meanings="clear probably_clear probably_cloudy cloudy"` (0/1/2/3).
- Summary datasets present by name with long_names read in-header:
  `ClearProbClear` (“Percent of Clear and Probably Clear”), `Cloudy`, `ProbCloudy`,
  `ProbClear`, `Clear` (four test-outcome percents: passed/failed cloud test, cloud-edge
  test, spatial-heterogeneity tests), `TotalPixel` (“Total Number of Pixels”),
  `TerminatorPixPercent`, `TotalCloudMaskPixel` (“Total Number of Cloud Mask Pixels”).
  Also `Min/Max/Mean/StdDev{Clr,All}SkyOBS_RTM` per IR channel (diagnostic-only candidates).
- Root: `satellite_name=Himawari-9`, `instrument_name=AHI`, ECM LUT + MODIS-prior names,
  `history="Enterprise Cloud Mask Algorithm"`.

Contract candidate (`himawari-cmsk-v1`, to pin denominators on 2–3 full files):

1. `TotalPixel == #{p : CloudMask[p] != -128}` — exact. (Alternative population
   5500·5500 if fill is counted; pre-flight decides by value.)
2. `TotalCloudMaskPixel == #{p : CloudMask[p] ∈ {0,1,2,3}}` — exact (may coincide with 1;
   if the two stored values ever differ, their difference must equal a stated class count).
3. `ClearProbClear ≈ 100·#{CloudMask∈{0,1}} / TotalPixel` — envelope: provider percent is a
   float32 division of exact integer counts (counts themselves are exact in the writer);
   allow 2 float32 ulps at 100 (≈1.5e-5 pp) + half the last printed/stored decimal once the
   stored dtype/rounding is pinned (Sentinel-2 two-ulp precedent).
4. The four test percents and `TerminatorPixPercent`: **diagnostic only** until the PUG
   maps them to `CloudMaskQualFlag` (0–6) populations — they are algorithm-internal test
   outcomes, not functions of `CloudMask` alone, so claiming them from the mask would invent
   a population (the RRQPE v1 rescoping lesson).
5. Secondary exact pixel claim: `CloudMaskBinary[p]=1 ⟺ CloudMask[p]∈{2,3}` for all valid p.

Access/cost honesty: objects are 85 MB (CPHS) / 350 MB (CMSK) / 810 MB (CHGT) per 10 min.
A whole-file ingest per scan is ~20× a GOES FDCC file. The feasible design is sparse
sampling (e.g. 1–4 files/day, as in other pilots) and/or an HDF5 chunk range-read driver over
S3 (fetch only `CloudMask` chunks + scalar datasets; chunk layout to confirm on a full file —
scalar OHDRs sit beyond the first 256 kB, so range reads must address later offsets).
Provenance is the clean part: anonymous S3 ETag MD5 feeds the existing supplier gate.

Yield: the Enterprise algorithm is mature, but the percent population (fill? terminator?
space?) is exactly the ambiguity class that produced GOES FDCC/RRQPE writer casualties.
Consumers mostly read pixels, not these scalars — impact M. JMA's own HSDC AHI L2 cloud/fire
products (HSD segment format, JMA registration/FTP) are a **different** product family; do not
conflate. `noaa-himawari8` bucket exists too (2019–2022 + 2025) for H-8 continuity (§Cross).

### 2. MOD14 / MYD14 C6.1 (Terra/Aqua fire)

CMR (LPCLOUD) granule `AdditionalAttributes` — populated from the file's QA metadata —
verified for a sample granule: `FIREPIXELS=8` (MYD14 2002-07-04 granule),
`QAPERCENTGOODQUALITY / OTHERQUALITY / NOTPRODUCEDCLOUD / NOTPRODUCEDOTHER`
(integers, sum 100). In-file field names/populations to pin on first Earthdata download
(MOD14 User Guide PUG defines the Fire_Mask classes and QA groupings).

Contract candidate (`mod14-qa-v1`):

1. `FIREPIXELS == #{Fire_Mask ∈ fire classes}` — exact int, zero tolerance. The fire-class
   set (confidence classes and the saturated/cloud-covered classes) is the pre-flight pin;
   the plausible writer casualties are precisely class-set and bow-tie-trim population bugs.
2. Each QA percent `== 100·(group count)/total` within ±½ pp (integer printing, if rounded;
   truncation would be a stated asymmetric envelope — pin from the gap distribution).
3. `Fire_Radiative_Power` per-pixel float32 has **no stored sum in this file** — do not claim
   one. (Daily `MOD14A1` MaxFRP aggregation is a cross-file claim, §Cross.)

Access: `https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/MOD14.061/…` GET →
401 (free Earthdata Login, verified); `s3://lp-prod-protected/…` anon → 403 (verified).
Files are small (≈0.3–2 MB). Provenance: LPCLOUD CMR gives no checksum (verified), so the
gate must use the S3 ETag returned on the signed Earthdata-Cloud download — workable, but
must be wired into ingest (record ETag at fetch time).

Yield: MODIS fire is the most operationally consumed fire product in this survey (FIRMS).
Honest caveat: FIRMS consumes pixels/FRP, not the metadata `FIREPIXELS`/QA scalars, so a
contradiction indicts the writer's bookkeeping, not the FIRMS feed directly. Known MODIS
fire issues in the literature (saturation, omission on peatland, sun-glint) are
algorithm-vs-ground, **not** same-file — don't oversell them as expected yield here.

### 3. MOD35_L2 / MYD35_L2 C6.1 (cloud mask QA fractions)

CMR (LAADS) verified: `ClearPct250m`, `CloudCoverPct250m`, `SuccessfulRetrievalPct`
(2-dp strings, e.g. `96.57`), UMM `DataGranule` MD5 checksum (verified
`41dfc165c637a4404c4a535701989bc0` for `MOD35_L2.A2000055.0000.061.…hdf`, 1,496,737 B —
the same MD5 appears as the S3 ETag). MOD04_L2 likewise carries
`SuccessfulRetrievalPct_Land/Ocean` + MD5 (0.39 MB sample granule) — a possible
diagnostic sibling, but land/ocean populations need the L2 surface flag; keep MOD35 first.

Contract candidate (`mod35-qa250-v1`): over the 250 m `Cloud_Mask` population (definition
pinned pre-flight: non-fill? QA-successful pixels? day/night swath geometry differs),

- `ClearPct250m == 100·#clear250/usable250`, `CloudCoverPct250m == 100·#cloud250/usable250`,
  each ±0.005 pp (2-dp printing) + 1 float32 ulp at 100;
- `SuccessfulRetrievalPct == 100·#QA-good/total` (int/or 2-dp as stored).

Percentages at three resolutions (250 m/500 m/1 km arrays in one file) are the classic
wrong-array/wrong-population casualty — probability of at least a spec-definition finding
(RRQPE-style) is decent. HDF4 reader is the shared cost with MOD14; granules are 1.5–15 MB.

### 4. Sentinel-3 SLSTR L2 FRP

Verified: CDSE OData search `contains(Name,'SL_2_FRP')` anonymous 200; sample
`S3A_SL_2_FRP____20201117T154352_…065_139_5400_LN2_O_NT_004.SEN3`, 68,757,484 B,
`/eodata/Sentinel-3/SLSTR/SL_2_FRP___/2020/11/17/…`; download GET → 401
`{"code":"DAT-ZIP-604","message":"Token not found"}` (free CDSE account, OIDC).
OData product records carry `Checksum: MD5 + BLAKE3` (verified on S5P records; same
catalogue service) — the strongest provenance in this survey.
**Unverified:** whether the `.SEN3` NetCDF carries a summary count/FRP-sum (S3 L2 family
format specs list per-strip/fire variables; a summary group must be pinned on one
token download). If present, claim = exact count + exact-rational float32 FRP sum inside a
provider-accumulation envelope (½ ulp at stored magnitude, VIIRS supplied-sum precedent);
if absent, SLSTR drops to per-pixel `fire_mask` closure (FRP finite ⟺ alarm) — still
decidable, lower yield. Conditional rank 4 for that reason.

### 5. Landsat 9 (continuity, not novelty)

Same promoted claim as Landsat 8 (`landsat-qa-v2` RADSAT reserved bits; COVER diagnostic).
Verified this session: Planetary Computer STAC anonymous; SAS-sign endpoint anonymous →
signed MTL download 200 (13,494 B, saved in `samples/…_MTL.txt`,
`CLOUD_COVER = 0.04`, `SENSOR_ID = "OLI_TIRS"`); LandsatLook STAC anonymous with
per-asset `file:checksum` (64-hex, verified on a `LANDSAT_9` item's `qa_pixel` asset);
direct `https://landsatlook.usgs.gov/data/…_QA_PIXEL.TIF` HEAD returned HTML (not a direct
file — use PC SAS or the USGS signed API). `usgs-landsat` S3 anon → 403 (requester-pays).
Effort S (reuse checker + PC/LandsatLook fetcher); expected yield low (same processor family
as L8, which passed its gate) — its value is the cross-platform family below.

### 6–8. MTG FCI / GK2A AMI / FY-4 AGRI — conditional, pre-flight-gated

- **MTG FCI L2 CLD/FRP (EUMETSAT):** NetCDF4, new geometry. A stored cloud-fraction summary
  in the CLD file (MSG CLA heritage) would give the §1-style percent claim; presence is
  **unverified**. Access needs a free EUMETSAT Data Centre account (OAuth2 client);
  `user.eumetsat.int` SPA 200 verified, catalogue API path not pinned (guessed
  `api.eumetsat.int/datahub/collections` → 404). MTG FCI cadence/resolution makes files
  large; effort H. Also note MTG-I1 is newly operational — archive depth is short, which
  cuts both ways (writer casualties likelier early, changepoint audits shorter).
- **GK2A AMI L2 (KMA NMSC):** NetCDF L2 cloud (and fire-detection research/operational
  products exist in the AMI programme). `nmsc.kma.go.kr` 200 verified (Korean),
  `…/gk2a/dataSearch/totalDataList.do` returns an error page without a session (verified).
  Stored QA scalars **unverified**; AMI L2 guide global attributes must be pinned from a
  registered download / product guide PDF. Effort H (auth, docs in Korean/English mix).
- **FY-4A/B AGRI L2 (CMA NSMC):** portal `satellite.nsmc.org.cn/DataPortal/en/…` 200
  verified with login window; registration required. AGRI L2 fire/cloud NetCDFs exist in
  the CMA programme; stored summaries **unverified**. Effort H.

For 6–8 the honest TitanSkies-shaped fallback if no stored scalar exists is closure:
mask values ⊆ declared `valid_range`/`flag_values`, dimension lengths vs coordinate arrays,
`geospatial_*_min/max` attributes == array min/max (float-exact for integer lat/lon grids,
ulp envelope for float grids). That is decidable but low-yield (GLM-closure class) and
should not be sold as a QA-statistics product.

### Surveyed, below the cut

- **Sentinel-5P TROPOMI L2 NO2:** CDSE STAC collection `sentinel-5p-l2-no2` anonymous ✓;
  OData sample 618 MB with MD5+BLAKE3 ✓, but **no stored summary statistic** — per-pixel
  `qa_value` only. Fallback closure (`geospatial_lat_min/max` vs `latitude/longitude`
  arrays) is exact but low-impact; files are huge. Not ranked.
- **TEMPO NO2 L2:** Earthdata (LARC_CLOUD), CMR MD5 verified, ≈90 MB granules, no stored
  summary attributes in CMR. Same geospatial-closure fallback as S5P. Not ranked.
- **ECOSTRESS L2 LSTE:** LPCLOUD, ≈153 MB, CMR carries **no checksum** and no QA-summary
  attributes (verified). QA-count scalar unverified inside the HDF5. Not ranked.
- **GEDI02_B:** the one pleasant surprise — CMR carries **SHA-512** per granule (verified),
  and a GLM-style closure claim exists (`number_of_shots`/metadata vs per-beam geolocation
  array lengths, exact ints). Earthdata-auth, HDF5-large; closure-only yield. Appendix
  candidate if a closure-family product is wanted; not top-8.

## Cross-platform continuity — separate claim family

Formalizable pieces, in descending strength:

1. **Cross-file exact equations (strongest, new).** MOD14/MYD14 swath granules →
   MOD14A1/MYD14A1 daily tiles: per 0.25° cell, `MaxFRP == max` over that day's fire-pixel
   FRPs mapping to the cell, and tile QA percents == group counts over the tile's daily
   composites. Exact-rational (float32 FRP stored verbatim). This is a genuine two-file
   decidable claim with direct consumer impact (MOD14A1 feeds emissions/CMG products).
   Cost: sinusoidal pixel→tile mapping, 8-day vs daily compositing rules, bow-tie/day-boundary
   populations — effort H, but it is the only true cross-file *equation* found in this lane.
   (MOD14A1 CMR verified: `QAPERCENTGOODQUALITY=56` etc., 0.24 MB files.)
2. **Same-claim portability (semantics invariance).** “Same algorithm version ⇒ identical
   stats semantics” is formalized by *reusing one contract* across platforms and comparing
   verdict/residual series: VIIRS SNPP/N20/N21 (`VNP14IMG/VJ114IMG/VJ214IMG`, already one
   checker — extend series, don't re-derive), Landsat 8/9 (one `landsat-qa-v2`), GOES-16/18/19
   FDCC (one `fire-interpretation-v2`; buckets `noaa-goes16/18/19` public — verified listable;
   note GOES-16 FDCC prefix for 2026-12-19 returned 0 keys, operational status to confirm),
   Himawari-8/9 CMSK (one ECM contract; H-8 AWS archive ends 2025, H-9 current).
   Platform must be part of the claim scope: identical *semantics*, not identical values
   (different sensors/times ⇒ different counts; overlap pairs are diagnostics, not equations).
3. **Processor-version changepoint audits (diagnostic layer over exact residuals).**
   Per-file exact residuals (stored − recomputed) archived with the file's own
   `PROCESSVERSION/PGEVersion` (MODIS), processing baseline (Sentinel-2 precedent),
   `history_package` (CMSK: `v1r1`). A step in the residual series aligned with a version
   string on one platform but not its sibling is the DO.15/RRQPE pattern (RRQPE mean/std
   population changed mid-2025; detected exactly this way). The changepoint *detection* is
   statistical, not SAT/UNSAT — keep it as a diagnostic over formally-decided residuals,
   never as a verdict. This is cheap once (1)/(2) exist and is where cross-platform
   comparisons genuinely bite (e.g. LAADS- vs LPCLOUD-packaged VIIRS, Terra vs Aqua PGE
   6.1.1 vs 6.2.3 splits visible in CMR this session).

Not formalizable as equations: same-fire observations from two platforms (resolution/view
differ — pairing diagnostics only, cf. existing overlap pilot), Landsat 8/9 same-scene QA
counts (different acquisition times).

## Recommended order of work

1. **Himawari-9 CMSK pilot** — only candidate with (a) in-file verified scalars, (b) anonymous
   bulk access, (c) gate-ready ETag provenance, (d) NetCDF4 reuse. First task: pin
   denominators + scalar dtypes on 2–3 full files; decide whole-file vs chunk range-read.
2. **MOD14/MYD14 + MOD35/MYD35 (one HDF4 reader, two contracts)** — counts/percentage QA vs
   mask; wire S3-ETag-at-fetch provenance for LPCLOUD; CMR-MD5 for LAADS products.
3. **SLSTR FRP pre-flight** — one CDSE-token download to confirm/refute the summary group;
   kill or contract accordingly (provenance already ideal).
4. **Landsat 9** — near-free continuity port (PC SAS fetcher); fold into the changepoint
   series rather than a standalone launch.
5. MOD14→MOD14A1 cross-file aggregation — only after (2)'s reader exists; largest consumer
   impact, largest effort.
6. MTG/GK2A/FY-4 — pre-flight documentation downloads only; do not commit until a stored
   scalar and a checksum mechanism are both verified (otherwise verdicts are gate-blocked).

## Evidence index (this directory)

- `REPORT.md` — this file. `probe-log.md` — transcribed empirical probes (URL, status, key fields).
- `CMSK_h09_header_inventory.txt` — parsed real Himawari-9 CMSK header (variables/attrs; methods note).
- `CMSK_h09_header_strings.txt` — raw ASCII strings with offsets from the 262 kB header sample.
- `samples/CMSK_h09_20251219_0000_header262k.bin` — bytes 0–262143 of the named S3 object
  (256 kB; sha256 `33febbc16680850dc60391080aa89bb322ef11d401640e0951e06660df6510bc`).
- `samples/LC09_L2SR_059122_20261217_20261218_02_T2_MTL.txt` — Landsat-9 MTL via anonymous
  Planetary Computer SAS sign (13,494 B; sha256 `40e6f8acd23c49c20c06350fed7b365a1ba05988c81959530bab454df9c4ccc1`).
- `samples/noaa-himawari8_README.txt` — AWS `noaa-himawari8` README (product list/prefixes, 6,194 B).

Total ≈0.31 MB. No production files modified; no authenticated or bulk downloads made.
