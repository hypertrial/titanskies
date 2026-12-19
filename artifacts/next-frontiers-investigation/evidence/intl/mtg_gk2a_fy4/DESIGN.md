# MTG FCI / GK2A AMI / FY-4 AGRI — access attempts (Lane C task 5)

Anonymous probes only (GET, no login attempted, no credentials exist in env for these portals).
Raw record: `portal_probes.json`. Statuses fresh this lane; scout pilot findings agree.

## MTG FCI L2 CLD/FRP (EUMETSAT) — BLOCKED, catalogue path unpinned
- `GET https://user.eumetsat.int/data-centre/data-services` → 200 HTML SPA shell ("EUMETSAT - User Portal"); requires JS + EUMETSAT account (OAuth2 client registration) for data.
- Guessed APIs: `https://api.eumetsat.int/datahub/collections?limit=3` → 404 (WSO2 fault);
  `https://api.eumetsat.int/data-store/collections` → 404; `https://www.eumetsat.int/mtg-fci-l2-cloud-product-cld` → 404;
  CDS guess `satellite-mtg-fci-l2-cloud` → 404.
- No public bucket found in probes; no anonymous header/sample obtainable → **no scalar inventory possible**.
  Stored cloud-fraction summary in FCI L2 CLD remains unverified. Reopening requires: free EUMETSAT Data Centre
  account + pinned catalogue API path from the portal's own docs, then one CLD sample header inspection
  (look for MSG-CLA-heritage percent/count attributes) + checksum mechanism check (unknown until then).
  Verdict: **deferred-access** (not credential-in-env gated like MODIS/SLSTR; registration+path-pinning gated).

## GK2A AMI L2 (KMA NMSC) — BLOCKED, session-gated portal
- `GET https://nmsc.kma.go.kr/` → 200 (Korean portal shell → /homepage/html/main/main.do).
- `…/satellite/gk2a/dataSearch/totalDataList.do`, `…/satellite/gk2a/data.do` → 200 HTML shells with no data/API
  payload (scout recorded error page without session; fresh snippets are generic portal HTML).
- Guessed `…/openapi/gk2a/ami` → 200 HTML shell (not JSON) — no anonymous API at that path.
- No scalar inventory obtainable anonymously. AMI L2 cloud/fire global attributes must be pinned from a
  registered download or product guide PDF. Verdict: **deferred-access** (NMSC registration required).

## FY-4A/B AGRI L2 (CMA NSMC) — BLOCKED, login-gated portal
- `http://satellite.nsmc.org.cn/PortalSite/Default.aspx` → 200 redirector/shell;
  `…/DataPortal/en/data/dataset.html?satelliteCode=FY4B` → 200 JS-driven catalogue shell (http and https both 200);
  scout verified a login window element in the portal HTML.
- No anonymous API/sample found in probes. Stored summary scalars unverified. Verdict: **deferred-access** (NSMC registration required).

For all three, the TitanSkies-shaped fallback if no stored scalar exists after pre-flight is closure-only
(valid_range/dimension/geospatial-bounds vs arrays) — low yield; do not commit effort until a stored scalar
*and* a supplier checksum mechanism are both verified on one sample (scout recommendation, reaffirmed).

## One-paragraph dispositions (below top-8; fresh CMR spot-checks in portal_probes.json)
- **Sentinel-5P TROPOMI L2 NO2:** No stored summary statistic in product metadata (per-pixel `qa_value` only, scout);
  CDSE OData product carries MD5+BLAKE3 (fresh-confirmed `6cf4d3cb…`/`035f7ead…`), files ~618 MB. Fallback closure
  (`geospatial_lat_min/max` vs lat/lon arrays) is exact but low-impact at that size. **No scalar claim; not ranked.**
- **TEMPO NO2 L2:** Earthdata-gated (~90 MB .nc granules, CMR MD5 fresh-confirmed `8a51cc1d…`, attrs={} —
  no summary attributes in CMR). Geospatial-closure fallback only. **No scalar claim; not ranked.**
- **ECOSTRESS L2 LSTE:** LPCLOUD, ~153 MB granules, CMR carries **no checksum** and no QA-summary attributes
  (fresh-confirmed: attrs are DOI only, ArchiveAndDistributionInformation "Not provided"). Internal QA-count scalar
  unverified; provenance would need ETag-at-fetch like MOD14. **No scalar claim; not ranked.**
- **GEDI02_A/B:** The closure exception — CMR carries **SHA-512** per granule (fresh-confirmed for both A and B;
  provider filter must be omitted, `provider=ORNL` returns 0 hits), attrs Reference_Ground_Track/SEGMENT_NUMBER only.
  A GLM-style closure claim (`number_of_shots`/metadata vs per-beam geolocation lengths, exact ints) is decidable
  but Earthdata-HDF5-large and closure-yield only. **Appendix candidate if a closure family is wanted; no scalar claim.**
