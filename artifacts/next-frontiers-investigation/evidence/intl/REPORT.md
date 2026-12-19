# Lane C — International candidates (confirmatory investigation)

Date: 2026-12-19. Protocol: `../protocol.md` (frozen). Read-only re production code;
all writes under this directory. Scout pilot: `../../next-frontiers/evidence/international/REPORT.md`
— confirmatory samples below are **fresh** except where overlap is declared per file.

Credential gate (presence-only check, this lane): `EARTHDATA_TOKEN` ABSENT, `CDSE_TOKEN`/`CDSE_PASSWORD` ABSENT.
No authenticated download attempted anywhere; no credential value read or printed.

## Per-candidate verdicts

| # | Candidate | Verdict | Key evidence |
|---|---|---|---|
| 1 | Himawari-8/9 AHI-CMSK exact counts + percent envelope | **supported** (11/11 files; denominators pinned) | `himawari/sample_results.json`, `test2_maskonly.json`, `listing.json` |
| 1b | Himawari CloudMaskBinary ⟺ class∈{2,3} | **supported (n=1)** | `himawari/test_one.json` (H8 2021 file, mismatch 0) |
| 1c | TerminatorPixPercent from CloudMask alone | **undecidable** (diagnostic-only; needs solar-geometry pop.) | stored values recorded, no mask population tested |
| 2 | MODIS MOD14/MYD14 FIREPIXELS + QA percents | **deferred-credential** (design complete; reopening test in `modis/DESIGN.md`) | `modis/cmr_probes.json`, `qa_sums.json` |
| 3 | MODIS MOD35_L2/MYD35_L2 QA250 percents | **deferred-credential** (one denominator anomaly to resolve at reopening) | `modis/DESIGN.md`, `qa_sums.json` |
| 4 | Sentinel-3 SLSTR FRP summary claims | **deferred-credential, conditional** (Branch A/B in `slstr/DESIGN.md`); checksums + .SEN3 structure metadata-settled | `slstr/followup.json`, `odata_probes.json` |
| 5 | Landsat 9 QA_RADSAT port | **port-ready** (4/4 SAT under promoted `landsat-qa-v2` claim; 1 scene scout-overlap declared) | `landsat9/port_audit.json`, `landsat8_ref_diff.json`, MTLs |
| 6 | MTG FCI / GK2A AMI / FY-4 AGRI | **deferred-access** (registration/portal-gated; no scalar inventory obtainable) | `mtg_gk2a_fy4/portal_probes.json`, `DESIGN.md` |
| 7 | S5P / TEMPO / ECOSTRESS / GEDI | no scalar claim (one-paragraph dispositions) | `mtg_gk2a_fy4/DESIGN.md` |

Claim register (machine-readable): `claim-register.json` in this directory.

---

## 1. Himawari-8/9 AHI-CMSK — range-read prototype + ≥10-file confirmatory sample

### Reader (which path was taken)
**Range-read proven practical; no full file downloaded.** `scripts/himawari_range.py`:
a file-like adapter for h5py over anonymous S3 (`noaa-himawari8`/`noaa-himawari9`), persistent
`requests.Session`, 64 KiB block cache (8,192-block cap), retry/backoff, exact byte/request metering.
Two recorded failures shaped it: v1 exact-range-per-read died on S3 connection resets under TLS churn
(`ConnectionResetError`, terminals log in scout-style probe — see DESIGN notes in script docstring);
256 KiB blocks worked but inflated fetches ~4× (55.3 MB incl. Binary on the test file).
Final mask-only config (`test2_maskonly.json`): **13,067,290 B fetched = fetched-union, 200 requests, 42.8 s**
for the 232 MB H8 test object. CloudMask layout (all files): int8 (5500,5500), chunks [200,200], gzip, `_FillValue=-128`.

Reader cost characterization (per file, CloudMask+scalars only; `sample_results.json`):
H8 (v1r0, 228–240 MB objects): 12.65–13.58 MB fetched, 193–208 requests, ~40 s.
H9 (v1r1, 337–363 MB objects): 20.65–23.33 MB fetched, 316–356 requests, ~62–80 s.
Total sample: **205.8 MB range-fetched for 3,408 MB of objects (6.0%)**, 3,144 requests.
Budget honesty: the protocol's ≤60 MB full-download cap plus "≥10 files exact-count" cannot both hold
literally — exact counts require every CloudMask chunk (~13–23 MB/file compressed). No full file was
downloaded and retained evidence is <1 MB; recommended production budget is per-scan ~13–23 MB range
reads (≈6% of object), not whole-file ingest. Adding CloudMaskBinary costs roughly another mask-sized
fetch (test-file run: mask+binary at 256 KiB blocks = 55 MB; binary-only marginal ≈ mask cost at 64 KiB blocks).

### Sample frame (fresh; 1 CMSK per prefix, 0000 UTC unless noted)
H8: 2021-06-15, 2022-06-15, 2022-12-12, **2022-12-13** (transition day). H9: 2023-10-15, 2023-12-15,
2024-06-15 0600, 2025-06-15, 2025-12-19 (**scout-overlap file, declared** — scout header-only; this lane
reads its mask+scalars), 2026-06-15, 2026-12-19. = **11 files**.
Recorded empty prefixes (listing 200, 0 CMSK objects): H9 2022-12-13 (true transition day) and H9 2023-08-15 0000.
Delimiter listing (fresh, `scripts/himawari_explore.py`): the `noaa-himawari9` AWS archive **starts 2023-08**
(months 08–12 present), while `noaa-himawari8` CMSK ends 2022-12-13 — an AWS-side continuity gap
2022-12-14…2023-07 (H9 took over operationally 2022-12-13 per JMA, but those months are not in this bucket).

### Denominators pinned (the scout's open question — resolved)
Stored dtypes (all 11 files): `TotalPixel`/`TotalCloudMaskPixel` **int32** scalars;
`ClearProbClear`/`Cloudy`/`ProbCloudy`/`ProbClear`/`Clear`/`TerminatorPixPercent` **float32** scalars
(valid_range [0,100], _FillValue −999, no rounding/printing attrs).

1. **`TotalPixel == 5500×5500 = 30,250,000` (grid size)** — 11/11 exact.
   The scout's first hypothesis (`== count(CloudMask != fill)`) is **falsified**;
   the scout's parenthetical alternative (full grid population) is the pinned semantics.
2. **`TotalCloudMaskPixel == #{CloudMask ∈ {0,1,2,3}} == #{≠ −128}`** — 11/11 exact.
   (No out-of-range values in any file; fill = off-disk space pixels — identical valid/fill counts
   23,138,460 / 7,111,540 across files because the geostationary fixed grid's disk mask is constant;
   class histograms differ per file, confirming distinct scenes.)
3. **Percent envelope:** `ClearProbClear==100·#{0,1}/TotalCloudMaskPixel`,
   `Clear==100·#{0}/TCP`, `ProbClear==100·#{1}/TCP`, `ProbCloudy==100·#{2}/TCP`, `Cloudy==100·#{3}/TCP`.
   Denominator = stored `TotalCloudMaskPixel` (= valid count), **not** TotalPixel/grid
   (grid-denominator residuals are 1.2–14.3 pp — falsified). Max |residual| over all 55 checks = **3.12e-6 pp**,
   within ½ float32 ulp at 100 (ulp = 7.63e-6 pp). The four "test-outcome" long_names notwithstanding,
   values are exactly the mask-class fractions (the tests define the classes). Contract envelope:
   2 float32 ulps at 100 (≈1.53e-5 pp, Sentinel-2 precedent) — observed residuals are 5× inside it.
4. `TerminatorPixPercent`: recorded (3.08–5.31%); no population derivable from CloudMask alone → diagnostic-only.
5. Secondary: `CloudMaskBinary==1 ⟺ CloudMask∈{2,3}` on valid pixels — **0 mismatches** on the one
   file where Binary was read (H8 2021-06-15, `test_one.json`; fill pixels carry Binary=−128).
   n=1: promote only with a held-out frame including Binary reads.

### Provenance (ETag per file — recorded in sample_results.json)
H8 files and H9 2023–2024 files carry **multipart ETags** (`<md5>-28…-44`); H9 from 2025-06-15 sampled
files carry **single-part 32-hex MD5 ETags** (incl. scout file `b7a6c537ca87d1031d7eb6235c484d96` ✓ matches scout).
Under current TitanSkies gate rules (multipart ETags rejected as non-MD5), UNSAT verdicts on multipart-ETag
files would be capped at UNKNOWN. Promotion prerequisite: a gate decision for Himawari (accept multipart
ETag as supplier lineage only, or recompute multipart MD5 from part MD5s fetched via ListParts — untested here).

### Per-claim verdicts (Himawari)
- `himawari-cmsk-counts-v1` (TotalPixel=grid; TotalCloudMaskPixel=valid count): **supported** (exact-int, 11/11).
- `himawari-cmsk-percents-v1` (5 float32 percents over TCP): **supported** (envelope 2 ulp; max resid 3.12e-6 pp).
- `himawari-binary-v1`: supported n=1 — needs held-out Binary frame before promotion.
- `TerminatorPixPercent`: diagnostic-only (no same-file population).

## 2. MODIS — deferred-credential (see modis/DESIGN.md for the full deliverable)
Fresh anonymous CMR (collections + temporal granule samples + 25-granule sums) and one fresh 401 probe per
archive. Metadata-level findings: (i) QA-percent axes are two independent axes (GOOD+OTHER=100 in 50/50;
NOTPRODUCEDCLOUD+OTHER is a separate % -of-granule axis; night MOD14 shows GOOD=100 ∧ NOTPRODUCEDOTHER=100);
(ii) MOD35 Clear+Cloud=100 daytime / 0 night, with **one anomaly** (Clear+Cloud=100 vs Successful=32.71)
that must be resolved before contracting; QA Plan C6.1 pins "denominator = total pixels in entire granule"
and F8.2 printing (±0.005 pp). PUG/file-spec pin Fire_Mask classes {7,8,9} for FIREPIXELS (exact-int design);
no QA% formula exists in the docs found → candidate populations enumerated for the reopening pin.
Provenance: LAADS CMR MD5 gate-ready; LPCLOUD has **no** CMR checksum → S3 ETag at signed fetch.
Reopening test (token env `EARTHDATA_TOKEN`, 24-granule minimal sample, pin steps) is written in DESIGN.md.
No sample results fabricated; statuses deferred-credential.

## 3. Sentinel-3 SLSTR — deferred-credential, conditional (see slstr/DESIGN.md)
Settled anonymously: full OData entity carries **MD5+BLAKE3** checksums (`$expand=Checksum`→400, plain GET works);
`.SEN3` internal structure via anonymous Nodes listing (16 parts; `FRP_in.nc` only 208,677 B);
download → fresh 401 `DAT-ZIP-604 Token not found`. Internal summary existence **UNVERIFIED** (Nodes exposes
names/sizes only). Two-branch claim sketch (summary→exact count + float32 FRP-sum envelope; else closure-only)
and exact reopening test (env `CDSE_TOKEN`, 2 products incl. `FRP_in.nc`+`xfdumanifest.xml` inspection,
68 MB×2 — itself over this lane's download budget, hence deferred) in DESIGN.md.

## 4. Landsat 9 port audit — port-ready
Method: Planetary Computer STAC (platform value is lowercase `landsat-9` — a query with `LANDSAT_9` returns 0;
recorded), SAS-sign anonymous, MTL + QA_RADSAT per scene; **production checker imported read-only**
(`ingest.landsat.checker.count_radsat`/`check_radsat_reserved`, reader `read_qa_band`) so the audited claim is
verbatim the promoted one: reserved bits {7,9,10,12–15} == 0 over QA_RADSAT (`landsat-qa-v2` verdict subclaim).
Cloud-cover stays diagnostic-only (v2 semantics retained).
Scenes (4): LC09_L2SR_084082_20220730 (2022), LC09_L2SP_081244_20240730 (2024),
LC09_L2SP_091091_20251230 (2025), LC09_L2SR_059122_20261217 (2026; **scout-overlap, declared**).
Verdict: **4/4 SAT**, reserved_nonzero=0, total 60.7–66.5M px/scene; provenance_verified=True via PC
Azure `Content-MD5` header → `supplier_content_md5` (32-hex) — the exact gate key the checker accepts.
QA_RADSAT downloads were 230–253 kB/scene (all-zero bands compress well; TIFF bytes deleted after counting,
sha256+counts retained). MTL diff vs a fresh Landsat-8 L2SP MTL (same-day 2024 scene):
`SPACECRAFT_ID` differs as expected (LANDSAT_9 vs LANDSAT_8), `SENSOR_ID=OLI_TIRS` identical,
`CLOUD_COVER` present with same semantics (CFMask scene % — diagnostic note unchanged; values 0.04–93.08
in sample, incl. negative `CLOUD_COVER_LAND=-1` sentinel on the 93% scene — MTL parser must not assume ≥0);
L9 L2SP MTLs lack 11 L8-only keys (TIRS_SSM_*, GEOMETRIC_RMSE/GCP model keys, TRUNCATION_OLI) and one L9 MTL
adds `EPHEMERIS_TYPE`. Production checker parses none of those keys (grep-verified), so **no checker change
is needed**; only the MTL-ingest side must tolerate the key-set differences. **Verdict: port-ready** — same
contract (`landsat-qa-v2`), same checker, PC SAS fetcher; expect SAT (continuity value, low novelty yield).

## 5. MTG FCI / GK2A AMI / FY-4 AGRI + below-cut dispositions
See `mtg_gk2a_fy4/DESIGN.md`. All three deferred-access (portal/registration-gated; EUMETSAT catalogue API
path still unpinned after fresh guesses — 404s recorded; KMA/NSMC serve session/login-gated shells, no
anonymous API/sample). No scalar inventory was obtainable; nothing fabricated. S5P/TEMPO/ECOSTRESS: no
scalar claim (fresh CMR checksums/attrs recorded). GEDI02_A/B: SHA-512-provenanced closure-only appendix candidate.

## 6. Cross-platform continuity (same-contract portability + changepoint hooks for Lane D)

Same-contract families (one contract text, platform in claim scope; semantics identical, values differ):
- **VIIRS SNPP/N20/N21** (VNP14IMG/VJ114IMG/VJ214IMG): already one checker in production — Lane D needs
  per-file oracle inputs (stored scalars + recomputed counts) keyed by platform, plus PROCESSVERSION-equivalent
  fingerprint (VIIRS package version string per file/granule) to split residual series by processing version.
- **Landsat 8/9**: one `landsat-qa-v2`; this lane proves L9 SAT on the identical checker. Lane D fingerprint:
  MTL `SPACECRAFT_ID` + `PROCESSING_LEVEL` (L1TP/L1GT embedded) + collection number; note L8-only MTL keys absent on L9 (above).
- **GOES-16/18/19 FDCC**: one `fire-interpretation-v2` across `noaa-goes16/18/19` buckets (scout noted GOES-16
  2026-12-19 slot empty — freshness check is Lane B/D's, not this lane's). Lane D fingerprint per file:
  processing version / scan metadata already in FDCC headers.
- **Himawari-8/9 CMSK**: one ECM contract fits both — verdicts above hold across the v1r0(H8)→v1r1(H9) filename
  version token with **identical semantics** (denominators, dtypes, envelope). Lane D fingerprint fields:
  filename version token (`v1r0`/`v1r1`), root attrs `history`/`ECM_LUT_NAME`, `satellite_name`, and ETag form
  (multipart vs single-part — itself a changepoint candidate: sampled flip between 2024-06 multipart `-41`
  and 2025-06 single-part). Caveat: AWS continuity gap 2022-12-14…2023-07 (no H9 objects) must be modeled
  as missing-data, not as a residual step.
- **MODIS Terra/Aqua** (when reopened): one HDF4 reader, two contracts (fire + cloud); fingerprint:
  CMR `PROCESSVERSION` (6.2.3 sampled) per granule joined to per-file residuals; LPCLOUD-vs-LAADS packaging
  is the provenance split (no-checksum vs MD5).
- **SLSTR S3A/S3B** (when reopened): fingerprint = product baseline/timeliness suffix (`…LN2_O_NT_004`) + OData MD5/BLAKE3.

Processor-changepoint hooks (what Lane D needs from each family, uniform shape): per file — stored scalar(s),
recomputed exact count(s)/residual(s) in pp or counts, file fingerprint string(s) above, supplier checksum
(+ form), platform, sensing time. Changepoint *detection* stays a diagnostic over formally-decided residuals
(never a verdict), aligned against fingerprint-string change points — the DO.15/RRQPE pattern. Families where
this lane found zero residual variance (Himawari percents ≤3.2e-6 pp across v1r0→v1r1 and 2021→2026;
Landsat reserved-bits identically 0) are the negative controls: any future step there is signal, not noise.

Cross-file equations (MOD14→MOD14A1 aggregation) remain the strongest future family (scout §Cross-1) but are
gated on the same `EARTHDATA_TOKEN` reopening; no new evidence this lane beyond CMR MOD14A1 collection
presence (fresh, 1 hit).

## Evidence index (this directory)
- `REPORT.md` (this file), `claim-register.json`
- `scripts/himawari_range.py` (range-read prototype + sample driver), `himawari_explore.py` (bucket-prefix explore)
- `himawari/listing.json`, `himawari/sample_results.json` (11 files: counts/scalars/residuals/ETags/costs),
  `himawari/test_one.json` (Binary n=1 test, 256 KiB-block run), `himawari/test2_maskonly.json` (cost-pinned rerun)
- `scripts/modis_slstr_probes.py`, `modis/cmr_probes.json`, `modis/qa_sums.json`, `modis/MOD14_c6_filespec.txt`, `modis/DESIGN.md`
- `scripts/slstr_followup.py`, `slstr/odata_probes.json`, `slstr/followup.json`, `slstr/DESIGN.md`
- `scripts/landsat9_port.py`, `scripts/landsat8_ref.py`, `landsat9/port_audit.json`, `landsat9/landsat8_ref_diff.json`, 5× `*_MTL.txt`
- `scripts/other_portals.py`, `mtg_gk2a_fy4/portal_probes.json`, `mtg_gk2a_fy4/DESIGN.md`
- `scripts/modis_qa_sums.py`

No production files modified. No authenticated downloads. Retained evidence ≈0.5 MB.
(Full-file downloads: none. Range-read network transfers are itemized per file in sample_results.json.)
