# MODIS MOD14/MYD14 + MOD35_L2/MYD35_L2 — metadata-only verification + claim designs (Lane C task 2)

Credential gate (fresh check this lane): `EARTHDATA_TOKEN` ABSENT, `CDSE_TOKEN` ABSENT.
No authenticated download attempted. One fresh anonymous probe per archive (below).
All granule-level numbers here are **CMR metadata**, not file contents.
Raw records: `cmr_probes.json` (collections + era granule samples + probes),
`qa_sums.json` (25-granule samples per short_name), `MOD14_c6_filespec.txt` (38,434 B, LAADS C6 file spec).

## Fresh CMR queries (all anonymous, HTTP 200)

Collections (`collections.umm_json?short_name=X&provider=Y&page_size=2`):
MOD14/LPCLOUD C2271754179-LPCLOUD (hits 1), MYD14/LPCLOUD C2278858993-LPCLOUD,
MOD35_L2/LAADS C1443561895-LAADS, MYD35_L2/LAADS C1443715587-LAADS, MOD14A1/LPCLOUD C2565791013-LPCLOUD.
Collection UMM AdditionalAttributes definitions (fresh):
- MOD14/MYD14 (INT): `FIREPIXELS` "The number of pixels identified as fire within the granule";
  `QAPERCENTGOODQUALITY`, `QAPERCENTOTHERQUALITY`, `QAPERCENTNOTPRODUCEDCLOUD`,
  `QAPERCENTNOTPRODUCEDOTHER` (INT, descriptions in cmr_probes.json). Plus GRANULENUMBER, PROCESSVERSION.
- MOD35_L2/MYD35_L2 (FLOAT): `ClearPct250m`, `CloudCoverPct250m`, `SuccessfulRetrievalPct` (no descriptions).

Granules (`granules.umm_json`, page_size 3, temporal windows; full URLs in cmr_probes.json):
2026-01-01/02 (MOD14 hits 260, MYD14 290, MOD35_L2 260, MYD35_L2 290),
2002-07-04/05 (MOD14 290, MYD14 289; scout-overlap era, fresh query),
2000-03-01/02 MOD35_L2 (hits 246). Sample attributes/checksums in cmr_probes.json.

Checksum presence (fresh, decisive for provenance design):
- LPCLOUD (MOD14/MYD14): `ArchiveAndDistributionInformation=[{Name:"Not provided", Size...}]` — **no checksum in CMR** (all sampled).
- LAADS (MOD35_L2/MYD35_L2): CMR MD5 per granule, e.g. MOD35_L2.A2025365.2355 `d5cbd0ca80657aac7d1f6fdce8b86111` (13,996,577 B),
  MOD35_L2.A2000060 `57a5e4cb59d05522f95933b8a13b2853` (matches scout sample MD5 family).
  Note: scout found this MD5 == S3 ETag form for LAADS products.

Anonymous file-access probes (fresh, GET, no credentials sent):
- `https://data.laadsdaac.earthdatacloud.nasa.gov/prod-lads/MOD35_L2/MOD35_L2.A2000055.0000.061.2017202185902.hdf` → **401 `HTTP Basic: Access denied.`**
- `https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/MOD14.061/…` → **401** same body.
Consistent with scout 401/403 findings. Earthdata Login (free account/token) is the only path; atoms: `EARTHDATA_TOKEN`.

## MOD14/MYD14 — doc-pinned populations

Sources: MOD14 User Guide v6 Rev C (lpdaac.usgs.gov/documents/876/MOD14_User_Guide_v6.pdf, web search this lane)
and LAADS MOD14 C6 File Specification Rev 6.2.3 (`MOD14_c6_filespec.txt` saved here):
- SDS `fire mask` uint8, valid_range 0–9, `_FillValue=0`; classes: 0 not processed (missing), 1 obsolete,
  2 not processed (other), 3 non-fire water, 4 cloud, 5 non-fire land, 6 unknown, 7 fire low-conf,
  8 fire nominal-conf, 9 fire high-conf. Fire classes = **{7,8,9}** (guide: users needing max detectability
  take all three; nominal+high only for low-false-alarm use — the metadata FIREPIXELS pin is a pre-flight check
  between {7,8,9} vs {8,9}, with {7,8,9} the documented default reading of "pixels identified as fire").
- SDS `algorithm QA` uint32 bitfield (land/water bits 0–1, potential-fire bit 5, …) — needed for QA-group definitions.
- AdditionalAttributes are INTs (file spec §1.1 list: QAPERCENTGOODQUALITY, QAPERCENTOTHERQUALITY,
  QAPERCENTNOTPRODUCEDCLOUD, QAPERCENTNOTPRODUCEDOTHER, FirePixels, GRANULENUMBER, PROCESSVERSION).
  **No formula for the four QA percents was found in the PUG or file spec** (searched both) — denominator pin is a reopening-test deliverable.

### Metadata-level finding: two independent axes (fresh CMR sums, n=25/short_name, qa_sums.json)
- `QAPERCENTGOODQUALITY + QAPERCENTOTHERQUALITY == 100` in **50/50** sampled granules (MOD14+MYD14).
- `QAPERCENTNOTPRODUCEDCLOUD + QAPERCENTNOTPRODUCEDOTHER`: MYD14 daytime sums vary 0–99 (not a partition of 100);
  MOD14 latest-25 (night) sums =100 (24×) / 99 (1×, rounding). Latest MOD14 night granules show GOOD=100
  **and** NOTPRODUCEDOTHER=100 simultaneously — impossible under a single partition, consistent with:
  - Axis A (quality of *produced* pixels): GOOD+OTHER=100 over produced pixels (degenerate 100/0 when produced=0? — pin on download).
  - Axis B (production): NOTPRODUCEDCLOUD+NOTPRODUCEDOTHER = % of granule not produced; remainder = produced %.
- Candidate populations to pin on first download (enumerate, do not assume):
  produced = fire-mask ∈ {3,5,6,7,8,9}? vs ∈ {3,4,5,6,7,8,9} (is cloud class 4 "produced"?);
  notproduced-cloud = class 4 (± maybe adjacent-cloud logic); notproduced-other = classes {0,1,2};
  good/other split from `algorithm QA` bits (exact bit definitions in file spec §fire-mask/algorithm-QA tables + PUG Table 3).
- Rounding: INT percents; the single 99-sum suggests independent rounding (allow ±½pp per field until
  rounding-vs-truncation is pinned by the residual distribution on ≥20 granules; truncation → asymmetric [0,1) envelope).

### Claim designs (deferred-credential, ready to contract after pin)
- `mod14-firepixels-v1` (exact-int): `FIREPIXELS == #{fire mask ∈ {7,8,9}}`. Zero tolerance. Lean: integer count line.
  Pre-flight variants if falsified on sample: {8,9}; fire-table row count (`fire pixel` table length) as cross-check.
- `mod14-qapercents-v1` (envelope, ±½pp INT printing, two-axis): GOOD/OTHER over produced pop.;
  NOTPRODUCEDCLOUD/OTHER over full granule grid pop. (:populations above, pinned pre-flight.)
  Lean/SMT: `|100·count·2 − stored·2·total| ≤ total` scaled-integer form (SCL1 precedent).
- Explicit non-claims: FRP per-pixel table has no stored sum in-file (scout); detection-confidence semantics not same-file.

## MOD35_L2/MYD35_L2 — doc-pinned denominators (with one contradiction to resolve)

Sources (web this lane): MODIS Atmosphere QA Plan C6.1 (2021-09-22) Table for Cloud Mask:
**"Denominator in all Percentages = Total Pixels in entire Granule"**; fields SuccessfulRetrievalPct,
ClearPct250m, CloudCoverPct250m (+ confidence splits, Day/NightProcessedPct etc. in-file);
stored as F8.2 strings in CoreMetadata.0 (MOD35 User's Guide / file spec) → **printing envelope ±0.005pp**.
MODAPS QA page: "all percentages are with respect to the total number of pixels possible; if
SuccessfulRetrievalPct < 100% then other percentages will be reduced accordingly" → expects
Clear+Cloud ≈ Successful when day-processed. ATBD (atbd_mod06): 250-m mask = bits 32–47 of the
`Cloud_Mask` SDS, 16 sub-pixels per 1-km pixel; 250-m bits meaningful only when the parent bit is set
(night granules: 250-m undefined).

Fresh CMR evidence (qa_sums.json, n=25 each): Clear+Cloud = 100.00 in most daytime granules and
**0.00 in night granules** (with Successful=100 → Clear+Cloud−Successful=−100 in 9 MOD35 / 12 MYD35 samples);
residual −96.x cases are night-with-missing-data analogs. **One anomaly:** a MOD35_L2 granule with
ClearPct250m=99.97, CloudCoverPct250m=0.03 (sum 100) but SuccessfulRetrievalPct=32.71
(sum−successful=+67.29). Either Successful counts a different population (e.g. day-only fraction,
or 1-km retrieval fraction) in mixed day/night granules, or Clear/Cloud denominators exclude
night/missing pixels there. This is the #1 pre-flight pin (see reopening test). Do not contract
`Clear+Cloud==Successful` until resolved.

### Claim design (conditional on pin)
- `mod35-qa250-v1` (envelope ±0.005pp printing + float ops): over the 250-m population
  (candidate denominators, in priority order: (a) total 250-m grid pixels in granule [QA-Plan statement],
  (b) day-processed 250-m pixels [Cloud_Mask parent-bit set], (c) successfully-retrieved 250-m pixels):
  `ClearPct250m == 100·#clear250/denom`, `CloudCoverPct250m == 100·#cloud250/denom`,
  `SuccessfulRetrievalPct == 100·#retrieved/denom_total`.
  Clear/cloud class definition from 250-m bits (confidence classes in Cloud_Mask bits; pin exact bit → class map from file spec on download).
  Night granules (DayProcessedPct=0): 250-m fields stored 0/0 by construction → exclude from % verdicts, assert stored==0 instead (degenerate-population rule, cf. RRQPE lessons).
- Provenance: CMR MD5 (LAADS) == file MD5; gate-ready without extra wiring (contrast LPCLOUD below).

## HDF4 reader requirements (shared, new code — no reuse from HDF5 readers)
1. HDF4 (HDF-EOS2) SDK reader: SDS access (`fire mask`, `algorithm QA`, `Cloud_Mask`, plus `Quality_Assurance`),
   attribute access incl. CoreMetadata.0 PVL string parsing (MOD35 percents live there as F8.2 strings;
   MOD14 ArchiveMetadata.0/CoreMetadata.0 PVL likewise), dimension scales (XDim/Dim bands, bow-tie trim rows are
   stored fill — counts must use stored values incl. fill class 0, not trimmed shapes).
2. Fill handling per-SDS (`_FillValue`), valid_range enforcement as diagnostic.
3. Vdata fire-pixel table optional (cross-check for FIREPIXELS variant only).
4. PVL parser must preserve exact decimal strings (F8.2) → Fraction, no float round-trip.
5. Performance trivial (0.3–15 MB granules).

## Provenance plan (at signed fetch)
- MOD35/MYD35 (LAADS): CMR UMM MD5 per granule → `supplier_content_md5`-style gate (32-hex). Verify MD5(bytes)==CMR MD5 at fetch.
- MOD14/MYD14 (LPCLOUD): **CMR carries no checksum** ("Not provided", fresh-confirmed). Record S3 ETag returned by the
  signed Earthdata-Cloud (S3-backed) download at fetch time; accept only single-part 32-hex ETag (=MD5) under the gate;
  if ETag is multipart (`-N` suffix), verdict capped at UNKNOWN-with-SMT (existing gate semantics) — flag in contract.

## REOPENING TEST (exact, deferred deliverable)
Gate: env `EARTHDATA_TOKEN` present (user's own Earthdata Login token; never logged/printed).
Minimal sample (18 granules, all .061): MOD14+MYD14 × {2002-07-04 era (PROCESSVERSION 6.2.3 reprocessing check),
2020-06-15, 2026-01-01} × {1 day + 1 night granule with FIREPIXELS>0 where available} (12);
MOD35_L2+MYD35_L2 × {2000-03-01, 2020-06-15, 2026-01-01} × {day, night/mixed} (12, may overlap day/night choice).
Steps: (1) download via signed LAADS/LPCLOUD URLs from CMR RelatedUrls; record ETag/MD5 vs CMR;
(2) pin fire-class set for FIREPIXELS (test {7,8,9} first); (3) pin QA% axes/populations/rounding from residual
distributions (candidate pops above); (4) MOD35: resolve the +67.29 anomaly class (mixed day/night granule mandatory)
and night-degenerate rule; (5) only then contract `mod14-firepixels-v1`, `mod14-qapercents-v1`, `mod35-qa250-v1`.
No sample results are claimed in this lane — statuses are **deferred-credential**.
