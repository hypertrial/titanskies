# RRQPE scalar-consumers search log

Date run: 2026-12-19 (UTC+2 session). Investigator lane: consumers of the
GOES-19 ABI-L2-RRQPEF stored summary scalars. READ-ONLY except this directory.

## Exact variable names (pinned before searching)

From `ingest/rrqpe/reader.py` (`_SCALAR_FLOATS`/`_SCALAR_INTS`), confirmed in a
real file header (see `header-dump-2025-01-15.txt`, first file
`.cache/rrqpe-audit/files/*2025*` =
`OR_ABI-L2-RRQPEF-M6_G19_s20250150000194_e20250150009502_c20250150009588.nc`,
dumped with the repo `.venv` python + h5py because system python3 lacks
h5py/netCDF4 and `ncdump` is absent):

- `minimum_rainfall_rate` (float32 scalar, `_FillValue=-999`, valid_range 1..100)
- `maximum_rainfall_rate` (float32 scalar)
- `mean_rainfall_rate` (float32 scalar; this file: 8.444230079650879)
- `standard_deviation_rainfall_rate` (float32 scalar; 13.71014404296875)
- `total_rain_volume`, `total_pixels_with_rain`,
  `total_pixels_with_successful_retrieval`, `rainfall_rate_outlier_pixel_count`
- `accounted_rainfall_rate` = 1.0, `accounted_rainfall_rate_bounds` = [1.0, 100.0]
- Pixel grid: `RRQPE` (5424x5424 uint16, scale_factor 0.00152602), `DQF`.

Magnitude anchor (parent scope lane, `evidence/scope/test2.json` same file):
stored mean 8.444 vs all-good recomputed 0.124 mm/h (**68x**), stored std
13.71 vs all-good 1.95 (7x); late-era file (`testlate.json`, 2026-01-10)
stored mean 0.0941 matches all-good. A scalar time series spanning the
boundary therefore shows a spurious ~98% drop in mean (and ~86% in std)
with no in-file discriminator.

Variants also searched: `mean_rain_rate`, `rainfall_rate_mean` (a WebSearch
synthesis hallucination — the in-file name is `mean_rainfall_rate`),
`RRQPE mean`, `total_rain_volume`, `accounted_rainfall_rate`, `RRQPEF`.

## WebSearch calls (22)

1. `"mean_rainfall_rate" RRQPE GOES code` → no code consumer; ATBD, netCDF4-python issue #794 (grid), TOWR-S, hydrotools false positive.
2. `"standard_deviation_rainfall_rate" GOES` → PUG Vol.5 §5.17 only (definition).
3. `"minimum_rainfall_rate" "RRQPE" OR "ABI-L2-RRQPEF"` → PUG, OSPO readmes, Planetary Computer, retirement notice.
4. `Satpy ABI L2 RRQPE rainfall rate reader GOES` → Satpy `abi_l2_nc` reader (pixel).
5. `Google Earth Engine GOES RRQPE ABI L2 Rainfall Rate catalog band` → **no RRQPE collection in GEE** (tag pages list FDCC + MCMIPC/F/M only).
6. `AWS Registry Open Data GOES ABI-L2-RRQPEF noaa-goes19 RRQPE zarr kerchunk` → raw S3 NetCDF buckets; NOAA kerchunk registry lists only OFS/RTOFS/NWM (no GOES).
7. `Source Cooperative GOES RRQPE zarr ABI-L2-RRQPEF` → no RRQPE zarr listing found (weak negative; see limitations).
8. `GOES-16 ABI RRQPE validation MRMS rainfall rate evaluation paper` → Tang et al. 2021 (pixel).
9. `"RRQPE" "mean rainfall" OR "mean_rainfall_rate" GOES validation climatology` → no scalar-based paper/climatology.
10. `METplus GOES RRQPE QPE verification GridStat rainfall rate` → generic GridStat use cases (WRF vs Stage II/IV); no RRQPE-specific use case.
11. `"ABI-L2-RRQPEF" xarray tutorial OR notebook OR panoply OR THREDDS examples` → goes2go issue (selects `["RRQPE"]`), AMS short-course notebook (`parse_cf('RRQPE')`), gist.
12. `NOAA CLASS GOES-19 ABI L2 RRQPEF product variables mean_rainfall_rate` → NCEI C01517 (NetCDF files, pixel description); no variable-level scalar exposure.
13. `planetary computer goes RRQPE COG conversion bands DQF RRQPE github goes-cogs` → PC storage page: NetCDF + COG-per-band, G16/17/18, not in STAC API.
14. `"mean_rainfall_rate" netCDF GOES ABI -titanskies` → NCEI/NODD docs, PC; no code reader.
15. `AWIPS GOES RRQPE decoder plugin derived product RRQPE1 sampling` → TOWR-S page (pixel display/sampling).
16. `"GOES-19" RRQPE rainfall rate 2025 validation study paper` → FNO papers (pixel), SBSR-2025 (pixel, G16).
17. `"total_rain_volume" OR "accounted_rainfall_rate" GOES RRQPE code` → PUG v2.5/v3.0 definitions only.
18. `Copernicus WEkEO DIAS GOES ABI RRQPE rainfall catalog` → WEkEO has no GOES RRQPE.
19. `THREDDS UCAR GOES RRQPE catalog satellite products RainRateQPE` → TDS `RainRateQPE` catalog (generic NetCDF/OPeNDAP serving).
20. `GOES RRQPE machine learning dataset WeatherBench RainBench precipitation training data` → TUPANN (G16 pixels 2020-2023); WeatherBench=EPA5/TIGGE, RainBench=IMERG/ERA5/SimSat (no RRQPE).
21. `STAR NESDIS RRQPE product monitoring anomaly diagnosis mean rainfall rate statistics AWG` → ATBD §5.3 pixel validation; PUG "supports diagnosis of algorithm anomalies" (internal).
22. `"mean_rainfall_rate" OR "minimum_rainfall_rate" github python netCDF` → unrelated precipitation-index/generic repos; no RRQPE scalar reader.

## Direct fetches (WebFetch 6 + targeted raw pulls)

- `github.com/search?q=mean_rainfall_rate&type=code` → **403 Forbidden**.
- Satpy `abi_l2_nc.yaml` (raw.githubusercontent) → only `rainfall_rate: {name: RRQPE, file_key: RRQPE}` (lines 331-335); no scalar datasets.
- `gribstream.com/models/goes19rrqpef` → sole parameter `RRQPE` surface pixel grid/timeseries, from 2025-04-08.
- OSPO Enterprise Rain Rate page → pixel product description (NetCDF4, 2 km, 10 min); no scalar mention.
- goes2go `data.py` (raw) → `xr.open_mfdataset(...)` generic whole-file load; grep shows no scalar names.
- Unidata `awips2-goesr` repo tree (GitHub API, unauthenticated) → `descriptions/Level2/RRQPE.xml` + `rrqpe.xml` fetched raw:
  both configure **only `<variable name="RRQPE"/>` with DQF=0 discreteMask**; legacy file marked deprecated 2025-06-06 (SCN25-13 Enterprise transition).
- `source.coop/search?q=RRQPE` → 404 (route/listing not found; weak).
- goes2go initial guessed path → 404, then correct `src/goes2go/data.py` via repo tree API.

## Code-search engines — limitations (honest)

- **GitHub authenticated code census: NOT achieved.** Local `gh auth status`:
  token in keyring invalid. Unauthenticated `api.github.com/search/code?q=mean_rainfall_rate` → **401 Requires authentication**. github.com web code search → 403. This lane is therefore **weaker than the FINDINGS.md FDCC census** (which was authenticated/complete).
- **grep.app**: all 7 queries (`mean_rainfall_rate`, `minimum_rainfall_rate`, `standard_deviation_rainfall_rate`, `maximum_rainfall_rate`, `total_rain_volume`, `RRQPEF`, `mean_rain_rate`) returned a **Vercel Security Checkpoint** bot wall — no results obtainable.
- **Sourcegraph** (`.api/search/stream`, 4 exact-name queries): every observed progress event had `matchCount: 0`, but output was truncated (`head -c 2500` per query) before any `done:true`/matches event; forks (282) and archived repos (31,506 utility count) excluded by default. **Inconclusive beyond "0 matches in the first ~15-20 s per query"** — not a complete census.
- **searchcode.com API**: 404 on the tried endpoint. **Debian codesearch API**: empty response (no matches returned / inconclusive).
- Compensating targeted checks (above): Satpy, AWIPS goesr, goes2go, METplus use-case library, TUPANN — the known ecosystems named in the task — were each inspected directly rather than relying on search-index completeness.
- WebSearch is an index/synthesis of uneven quality: several syntheses hallucinated (e.g. a GOES kerchunk zarr on AWS; `rainfall_rate_mean` as the variable name). Every load-bearing claim below was re-checked against a fetched primary page/config/header.
- Planetary Computer Azure COG band enumeration requires a SAS token; not enumerated directly. Inference rests on the PC page's "COG files (one file per band)" + CMI band-naming example.
- Internal NOAA systems beyond public AWIPS configs (STAR/OSPO internal monitoring dashboards) are not publicly enumerable; the PUG is the only public statement of intended scalar use.
- GOES-16/17/18 scalar eras were **not** audited in this lane (claim is GOES-19); literature hits are mostly GOES-16 pixel products, unaffected either way.
