# Empirical probe log — 2026-12-19 (transcribed; statuses verbatim)

All probes anonymous (User-Agent `TitanSkies-research/1.0`). HEAD successes that contradict
GET are noted — GET is authoritative where they differ.

## NASA CMR (anonymous metadata) — all 200

- `GET https://cmr.earthdata.nasa.gov/search/granules.umm_json?short_name=MOD14&provider=LPCLOUD&page_size=1`
  → hits 2,770,862. AdditionalAttributes: `QAPERCENTGOODQUALITY=100, QAPERCENTOTHERQUALITY=0,
  QAPERCENTNOTPRODUCEDCLOUD=0, QAPERCENTNOTPRODUCEDOTHER=100, FIREPIXELS=0, PROCESSVERSION=6.2.3`.
  MYD14 sample: `FIREPIXELS=8, QAPERCENTNOTPRODUCEDCLOUD=2, …OTHER=3`.
  `DataGranule.ArchiveAndDistributionInformation = [{Size 0.33 MB}]` — **no checksum (LPCLOUD)**.
  URLs: `https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/MOD14.061/<granule>/<file>.hdf`,
  `s3://lp-prod-protected/…`.
- `…?short_name=MOD35_L2&provider=LAADS` → `ClearPct250m=0, CloudCoverPct250m=0,
  SuccessfulRetrievalPct=100` (night granule); MYD35_L2: `SuccessfulRetrievalPct=96.57`.
  Checksum **MD5** `41dfc165c637a4404c4a535701989bc0`, size 1,496,737 B.
  URLs: `https://data.laadsdaac.earthdatacloud.nasa.gov/prod-lads/MOD35_L2/…hdf`, `s3://prod-lads/…`.
- `…?short_name=MOD04_L2&provider=LAADS` → `SuccessfulRetrievalPct_Land=0, _Ocean=0`;
  MD5 `510795cbabd285fe23785af91947d957`, 390,504 B.
- `…?short_name=MOD14A1&provider=LPCLOUD` → `QAPERCENTGOODQUALITY=56, OTHER=44`,
  MeasuredParameters `"FireMask, QA, MaxFRP, sample"`, 0.239 MB, no checksum.
  MYD14A1: 32/68, 0.716 MB.
- `…?short_name=TEMPO_NO2_L2` → MD5 `8a51cc1d04a806d2c6b2f1374e234f50`, 89.7 MB,
  `https://data.asdc.earthdata.nasa.gov/asdc-prod-protected/TEMPO/TEMPO_NO2_L2_V03/2023.08.02/…`,
  no summary attributes.
- `…?short_name=ECO_L2_LSTE` → 674,543 granules, 153.24 MB, **no checksum**, DOI attrs only.
- `…?short_name=GEDI02_B` → **SHA-512** `5024344c…62` per .h5, 16,411,547 B,
  attrs `Reference_Ground_Track, SEGMENT_NUMBER` only.
- Note: `short_name=MOD35` (without `_L2`) and `provider=LAADS,LPCLOUD` (comma) return 0 hits;
  correct forms are `MOD35_L2/MYD35_L2` with a single provider.

## MODIS file access (Earthdata)

- `GET https://data.laadsdaac.earthdatacloud.nasa.gov/prod-lads/MOD35_L2/MOD35_L2.A2000055.0000.061.2017202185902.hdf`
  → **401 `HTTP Basic: Access denied.`** (free Earthdata Login). Same for MOD04_L2 and LPDAAC MOD14.
  (One unauthenticated HEAD returned 200 via a CloudFront signed URL with ETag
  `41dfc165…`; GET repeated 401 — treated as gated.)
- `GET https://prod-lads.s3.amazonaws.com/MOD35_L2/…hdf` and `…MOD04_L2/…` → **403** anon.
- `GET https://lp-prod-protected.s3.amazonaws.com/MOD14.061/…hdf` → **403** anon.
- OPeNDAP `.das` → 200 HTML **Earthdata Login** page (auth wall, not data).

## Himawari AWS (anonymous) — verified

- `GET https://noaa-himawari8.s3.amazonaws.com/?list-type=2&delimiter=/` → 200:
  prefixes `AHI-L1b-FLDK/`, `AHI-L2-FLDK-Clouds/`, `…-RainfallRate/`, `…-SST/`, `…-Winds/`, `README.txt` (6,194 B, saved).
- `GET https://noaa-himawari9.s3.amazonaws.com/?list-type=2` → 200 (bucket exists, listable).
  `…/AHI-L2-FLDK-Clouds/2025/12/19/0000/` objects:
  `AHI-CMSK_v1r1_h09_…nc` 350,598,080 B ETag `b7a6c537ca87d1031d7eb6235c484d96`;
  `AHI-CPHS_…` 85,046,700 B; `AHI-CHGT_…` 806,911,280 B. (No fire prefix in either bucket.)
- Range `GET …AHI-CMSK…nc` header `Range: bytes=0-262143` → **206**, `Content-Range: bytes 0-262143/350598080`;
  HDF5 signature present; patched-EOF h5py inventory in `CMSK_h09_header_inventory.txt`
  (CloudMask 5500×5500 int8, fill −128, flags 0–3; summary datasets listed).
- Non-existent/private guesses: `jma-himawari8` 403 (exists, private listing),
  `himawari9`/`jma-himawari9`/`himawari-8` 404 NoSuchBucket, `noaa-himawari9` 200.

## CDSE / Copernicus (Sentinel-3, Sentinel-5P)

- `GET https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter=contains(Name,'SL_2_FRP')&$top=2&$select=Name,Id,ContentLength,S3Path`
  → 200. First hit `S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3`,
  68,757,484 B, Id `0a9798ab-9366-4fa3-80e7-eaae981d7dcf`.
- `GET …/odata/v1/Products?$filter=contains(Name,'S5P_OFFL_L2__NO2')&$top=1` → 200;
  sample 618,084,383 B with `Checksum:[{MD5 6cf4d3cb…},{BLAKE3 035f7ead…}]`, S3Path `/eodata/Sentinel-5P/…`.
- `GET https://download.dataspace.copernicus.eu/odata/v1/Products(0a9798ab-…)/$value` (Range 0-1023)
  → **401 `{"code":"DAT-ZIP-604","message":"Token not found"}`**. HEAD → 405.
  `…/Nodes(<…SEN3>)` → 401 same code. (Free CDSE OIDC account required.)
- `GET https://stac.dataspace.copernicus.eu/v1/collections/sentinel-5p-l2-no2/items?limit=1` → 200
  (asset `file:size 614959827`, `file:checksum d50110b8…55`, S3 enclosure). Collection
  `sentinel-3-slstr-l2-frp` → 404 on this STAC (OData is the working catalogue for SL_2_FRP).

## Landsat 9

- `GET https://planetarycomputer.microsoft.com/api/sas/v1/sign?href=<…LC09_…_MTL.txt>` → 200 anonymous SAS.
  Signed GET → 200, 13,494 B MTL (saved; `CLOUD_COVER = 0.04`, `SENSOR_ID="OLI_TIRS"`,
  scene `LC09_L2SR_059122_20261217_20261218_02_T2`).
- `GET https://landsatlook.usgs.gov/stac-server/collections/landsat-c2l2-sr/items/LC09_L2SR_082125_20261218_20261219_02_T2_SR`
  → 200 anonymous; `platform=LANDSAT_9`; assets `qa_pixel`/`qa_radsat` carry `file:checksum`
  (64-hex, e.g. qa_pixel `13404f72ffcd3e…`), hrefs under `https://landsatlook.usgs.gov/data/collection02/…`.
  HEAD on qa_pixel href → 200 `text/html` (landing page, not file bytes).
- `HEAD https://usgs-landsat.s3.amazonaws.com/collection02/…/LC09_…_MTL.txt` → **403** anon (requester-pays).
- `GET https://storage.googleapis.com/storage/v1/b/gcp-public-data-landsat/o?delimiter=/` → 200 but
  prefixes stop at `LC08/` (+LE07/LT…): **no LC09**; frozen legacy bucket. `gcp-public-data-modis` → 404.

## Other international portals (reachable ≠ data-accessible)

- JMA: `https://www.jma.go.jp/jma/jma-eng/satellite/` → 200 (links to `data.jma.go.jp/mscweb`);
  guessed quasi/himawari-data page → 404. HSDC official L2 = JMA registration/FTP (not probed further).
- KMA: `https://nmsc.kma.go.kr/` → 200 (→ `/homepage/html/main/main.do`);
  `…/satellite/gk2a/dataSearch/totalDataList.do` → 200 error page (no session);
  `…/satellite/gk2a/data.do` → same error page.
- CMA: `http://satellite.nsmc.org.cn/PortalSite/Default.aspx` → 200 redirector;
  `…/DataPortal/en/data/dataset.html?satelliteCode=FY4B` → 200 (JS-driven catalogue,
  login window element present); `data.nsmc.org.cn/DataPortals/clientService/root/index.html` → 404.
- EUMETSAT: `https://user.eumetsat.int/data-centre/data-services` → 200 (SPA shell);
  `https://api.eumetsat.int/datahub/collections?limit=3` → 404 (wrong path; catalogue API unpinned);
  guessed `eumetsat.int/mtg-fci-l2-cloud-product-cld` → 404.
- Search engines unusable as evidence: DuckDuckGo html → 202 challenge; Brave → 429; Bing RSS → junk locale results.

## Cross-platform buckets

- `GET https://noaa-goes16.s3.amazonaws.com/?list-type=2&prefix=ABI-L2-FDCC/2026/353/00/` → 200, KeyCount 0
  (bucket listable; that hour empty — status to confirm for the continuity family).
  GOES-19 FDCC is the covered baseline (`noaa-goes19`, per repo contract).
