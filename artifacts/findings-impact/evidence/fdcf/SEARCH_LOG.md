# FDCF census — search log (2026-12-19)

Lane: Finding #2 FDCF-specific consumer census. Raw outputs: `github_search.txt` (first pass),
`fetch_hits.log`, `sg_power.txt`, `sg_power2.txt`. Fetched raw files under `raw_hits/`, `satpy/`, etc.

## Auth / tool limits (declared up front)

- GitHub: `gh` authenticated as `mattfaltyn` (keyring OAuth; scopes `repo`, `read:org`, …).
  Code search via `gh api search/code?…&per_page=100`. **Rate-limit episode:** after ~10
  queries the search API returned HTTP 403 (secondary rate limit, request IDs in
  `github_search.txt`). All rate-limited queries were retried later and completed
  (marked RETRY below). GitHub code search tokenizes underscores and is case-insensitive —
  totals are supersets (one false positive found, peri-scribe); exact-name strings in
  fetched files were verified by direct grep.
- grep.app: **FAILED** — both queries returned a Vercel Security Checkpoint page
  (no API JSON). Logged, not used.
- Sourcegraph: **FAILED/inconclusive** — GraphQL first attempt returned schema error
  (`Unknown argument "first"`); stream API searches (literal, `fork:yes archived:yes`)
  timed out at 21 s and 48 s (`event: alert "Timed out while searching"`, matchCount 0
  throughout, backend-missing warning). No matches event received. Not counted as evidence
  of absence.
- Network: full-network shell permission used for all fetches.

## 1. GitHub code search (authenticated)

Exact names (first pass, `incomplete_results=false`):

- `minimum_fire_temperature` → total 10: NCAR/lrose-core `GoesRnetCDF2Mdv.cc`;
  isheetasnh/wildfire-detection `stream_api_data.py`, `data-experiments/read_data.py`,
  `data-experiments/stream_data.py`; ForczykResearch/Goes16 `SRC/ReadL2Fire.m`,
  `ReadManyL2FireFiles.m`, `SRC/ReadManyL2FireFiles.m`; ksharonin/kerchunkC
  `sliderule_testing.ipynb`; mmidzik/goes-fdc-catalog `catalog/goes-18-fdcc/collection.json`;
  cedardevs/onestop-test-data `GOES/collections/C01520.xml`.
- `minimum_fire_area` → total 13: same core set plus jretz/peri-scribe (5 files, incl. tests).
- `minimum_fire_radiative_power` → total 7: NCAR/lrose-core; ForczykResearch/Goes16 (3 files);
  ksharonin/kerchunkC; mmidzik/goes-fdc-catalog; cedardevs/onestop-test-data.

FDCF-context combos (first pass):

- `minimum_fire_temperature FDCF` → 4: isheetasnh/wildfire-detection (3) + cedardevs C01520.xml.
- `minimum_fire_temperature ABI-L2-FDCF` → 3: isheetasnh (2) + cedardevs.
- `minimum_fire_temperature FDCC` → 2: mmidzik collection.json, ksharonin notebook.
- `minimum_fire_area FDCF` → 1: cedardevs C01520.xml. `… ABI-L2-FDCF` → 1: cedardevs.
- `minimum_fire_area FDCC` → 2: mmidzik, ksharonin.
- `minimum_fire_radiative_power FDCF` → 1: cedardevs C01520.xml.

Rate-limited, then RETRIED to completion:

- `minimum_fire_radiative_power ABI-L2-FDCF` → RETRY total 1: cedardevs C01520.xml.
- `minimum_fire_radiative_power FDCC` → RETRY total 2: mmidzik collection.json, ksharonin notebook.
- `ABI-L2-FDCF` → RETRY total **220** (`incomplete_results=false`). Page 1 inspected by
  repo/path (100 items): downloaders, pixel-processing scripts, EE catalog configs
  (`google/earthengine-catalog` FDCF jsonnets), docs (`microsoft/AIforEarthDataSets`,
  `awslabs/open-data-docs`, `NOAA-Big-Data-Program`), goes2go `product_table.txt`,
  mmidzik test_scan, jacobbieker `plans/goes_l2_virtual.md`, team-odsi pixel dataset jsons,
  isheetasnh producer/README. No minima-string file beyond the exact-name census can exist
  in this population by construction (explicit reads must contain the string).
- `OR_ABI-L2-FDCF` → RETRY total **55**. Page 1 inspected similarly (pixel/download scripts,
  `naubergois/ceara-queimadas _scan_fdcf.py` spot-fetched: reads DQF/Temp/Power/Area pixels).

## 2. Per-hit verification (raw fetches, `raw_hits/` + `fetch_hits.log`)

- NCAR/lrose-core `GoesRnetCDF2Mdv.cc` (113,932 B): minima constants at lines 3106/3111/3115,
  zero other references in file; no `FDCF`/`FDCC` string in file. → dead constant.
- isheetasnh/wildfire-detection: `stream_api_data.py:20` `min_fire_temp =
  ds['minimum_fire_temperature'].values`, emitted as `min_temp_k`; lat/lon
  `random.uniform` (lines 28–29); `producer.py` streams `ABI-L2-FDCF` to Kafka localhost;
  `flink_job.py` lines 12–14/59–61/73: `MIN(min_temp_k)` in schema/aggregation,
  alert `HAVING MAX(max_temp_k) > 1000` only; README: *"simulates a real-time data
  pipeline"*; `gh repo view`: created 2025-11-05, 0 stars, no description. → dead-demo.
- ForczykResearch/Goes16: interactive `uigetfile` MATLAB reader, 2020–2021; minima stored
  to `FireTempS/FireAreaS/FirePowerS.values1` (lines 2122/2134/2146); GOES-16, generic file.
  → dead-demo/store-unused.
- ksharonin/kerchunkC notebook: variable-name listing output for a 2018 **FDCC** file. → dead-demo (FDCC).
- mmidzik/goes-fdc-catalog `collection.json`: FDCC-only; temporal extent
  2025-01-07T00:02:35Z → 2025-01-20T23:57:35Z (pre-DO.15); variables include the three
  minima as `time`-dimension data (generic copy); description says demo. → catalog-copy (FDCC demo).
- cedardevs/onestop-test-data `C01520.xml` (191,738 B): ISO test metadata; example record
  `OR_ABI-L2-FDCF-M3_G16_…`; minima listed at lines 2103/2191/2279 among bands. → catalog-copy (test data).
- jretz/peri-scribe: fetched files contain `MINIMUM_FIRE_AREA = 25.0 * units.acres`
  (selection.py:38), **not** the dataset name `minimum_fire_area`. → false positive of
  GitHub tokenization; excluded.

## 3. Direct ecosystem inspection (raw fetches)

- Satpy: `https://raw.githubusercontent.com/pytroll/satpy/main/satpy/etc/readers/abi_l2_nc.yaml`
  (24,160 B, saved `satpy/abi_l2_nc.yaml`). Fire section lines 278–297: datasets
  `Area/Temp/Power/Mask` only, `file_type: abi_l2_fdc`; file pattern lines 638–644
  `L2-FDC{scene_abbr}` (matches FDCF). No minima variables. Readers dir listing fetched
  (`satpy/readers_listing.json`); no other ABI fire reader exists.
- AWIPS: `Unidata/awips2-goesr` tree via git/trees (1,515 paths, `awips_tree.txt`).
  Fetched `…/satellite/goesr/descriptions/Level2/FDC.xml` → saved `awips_FDC.xml`:
  match pattern `ABI-L2-FDC(C|F|M1|M2)`, variables Area/Power/Temp/Mask only.
  Fetched menus `notused/goesrLevel2Fire.xml` → `awips_goesrLevel2Fire_notused.xml`:
  Fire Mask/Area/Power/Temperature pixel elements only. `satSplitFire.xml` is an L1b
  channel-difference derived parameter, unrelated.
- goes2go: repo is `blaylockbk/goes2go` (not Unidata — 404s logged for the guessed path).
  Tree (958 paths) + `src/goes2go/{data,accessors,__init__}.py` fetched. No `minimum_fire`
  string; product download is free-form; FireTemperature RGB = L1b channels (7,6,5).
- Earth Engine: catalog pages for `NOAA_GOES_16/18/19_FDCF` + FDCC (web search extracts);
  raw `google/earthengine-catalog` `NOAA_GOES_19_FDCF.jsonnet` saved (`ee_19_fdcf.jsonnet`):
  `eo:bands` = Area/Temp/Mask/Power/DQF only (lines 80–180).
- Source.coop: live `https://data.source.coop/mmidzik/goes-fdc/catalog.json` fetched:
  one child collection `goes-18-fdcc` only; GitHub repo tree confirms single
  `catalog/goes-18-fdcc/` directory. No FDCF collection exists.
- Planetary-datasets: `plans/goes_l2_virtual.md` (21,605 B, saved `pd_goes_l2_virtual.md`)
  lines 26–28 design statement + FDCF table row (line 156); provider
  `planetary_datasets/providers/virtualized/goes_l2.py` (37,699 B, saved `pd_goes_l2.py`)
  docstring lines 1–13 and `open_day` docstring (lines 405–413): per-file statistics stored
  inline along `t`; grep found no minima exclusion/filter. `tests/test_fire_goes_fdc.py`
  saved (`pd_test_fire.py`): FDCF detections provider test uses pixel variables only.
- Planetary Computer: `GET /api/stac/v1/collections` → GOES ids `['goes-cmi', 'goes-glm']`.
  (First POST search attempt errored on collection selection; listing used instead.)
- Microsoft AI for Earth: raw `data/goes-fdc.md` saved (`ms_goes_fdc.md`): lists FDCC/FDCF
  products, documentation only.
- Spot fetch `naubergois/ceara-queimadas backend/scripts/_scan_fdcf.py` (`ceara_scan.py`):
  reads DQF/Temp/Power/Area pixels; prints variable list (transient display, no consumption).

## 4. Operational / literature (web search extracts, URLs in REPORT)

- OSPO DO.15 notice `MSG_20250521_1515.html` fetched raw (curl + strip): deployment
  1701Z G18 / 1731Z G19, 2025-05-21; NCCF intermediate-products line quoted in REPORT.
- NESDIS 5-year plan (NESDIS-PLN-1003.4) Sky Cover §2.1.4.12 input list via web extract:
  cloud products only, no fire input.
- TOWR-S GOES Fire Hot Spot page (web extract): AWIPS parameters Mask/Area/Power/Temp,
  sectors Full Disk/CONUS/Meso, no scalars.
- HMS product page (web extract): per-detection pixel columns incl. FRP.
- FIRMS geostationary wiki (web extract): FDC-HSC via NOAA CLASS (pixel), FRP-PIXEL via CAMS/KCL.
- Literature: Li et al. AGU 2020 abstract; Zhang et al. 2012; RAVE ATBD v2 (2023) —
  all pixel-FRP based. Searches:
  "GOES ABI full disk fire radiative power diurnal cycle global fire climatology pixel FRP study";
  "NCCF CONUS Sky Cover GOES DO.15 deployment intermediate products FDCF fire";
  "Earth Engine GOES ABI FDCC FDCF fire collection bands NOAA_GOES";
  "source.coop GOES fire FDCC FDCF virtual zarr kerchunk";
  "NOAA Hazard Mapping System HMS GOES fire pixels FIRMS GOES active fire pixel FRP product source";
  "NCEI CLASS GOES-19 ABI L2 FDCF archive THREDDS subset service variables".

## 5. Scout evidence reuse (no new data downloads)

Boundary slots re-extracted locally from
`artifacts/next-frontiers/evidence/goes-l2plus/do15_probes.json` +
`current_probes.json` (dataset `value` fields) and `sample_keys.tsv` rows 36/70/71.
No pixel data and no granule downloads were made in this lane (well under the ≤20 MB
spot-check allowance; total fetched text ≈ 1 MB).

## 6. Failures summary (all logged, none silently dropped)

1. GitHub search API secondary rate limit (403) after ~10 queries → all complete on retry.
2. `Unidata/goes2go` guessed repo → 404; correct repo `blaylockbk/goes2go` found via repo search.
3. Satpy guessed path `abi_l1b_nc.yaml` → 404 (actual `abi_l1b.yaml`); `abi_l2_nc.yaml` fetched OK.
4. grep.app → Vercel Security Checkpoint, no results (both queries).
5. Sourcegraph → GraphQL schema error, then two stream searches timed out at 21 s/48 s
   with matchCount 0 and no matches event (inconclusive).
6. Planetary Computer POST search → error (ambiguous collection); collections listing used.
7. One shell `echo ===` glob error in fetch script (no data lost; output in `fetch_hits.log`).
