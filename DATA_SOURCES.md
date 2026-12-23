# Data sources and terms

TitanSkies is MIT-licensed software, but it does not own or relicense upstream data. A self-hosted ingest downloads current public government data for local use. The repository contains synthetic demo fixtures only; it does not redistribute fetched live datasets.

The primary product audits NOAA GOES-19 ABI Fire/Hot Spot Characterization files (`ABI-L2-FDCC`) for internal consistency. The eight legacy v8 sources below remain registered for the isolated rollback ingest and are not part of the default fire product.

> TitanSkies uses preliminary observations that may be delayed, incomplete, inaccurate, retained from an earlier update, or unavailable. Mathematical consistency or contradiction in a file does not establish whether a real-world fire occurred. It is not an emergency alert or medical service. Check source timestamps and official guidance before acting.

The authoritative machine-readable inventory is [`shared/data-sources.json`](shared/data-sources.json). It records owners, runtime host allowlists, attribution, terms, credentials, transformations, freshness limits, and review dates. `python scripts/check_public_release.py` checks that all eight v8 sources plus GOES-19 (local fire/v1 and hosted fire/v2) are registered and that runtime data URLs use only those declared government hosts.

| Source | Product role | Terms and attribution | Credentials |
| --- | --- | --- | --- |
| ECCC FireWork | Base smoke forecast | Open Government Licence – Canada; attribute ECCC | None |
| NOAA HRRR-Smoke | U.S. smoke forecast enhancement | U.S. public-domain NOAA data; no endorsement implied | None |
| AirNow | Provider-reported PM2.5 AQI | AirNow Data Exchange Guidelines; attribute EPA/reporting agencies and treat readings as preliminary | Optional `AIRNOW_API_KEY` |
| B.C. ENV | Hourly PM2.5 observations | Open Government Licence – British Columbia | None |
| INECC/SINAICA | Hourly PM2.5 observations | Public Government of Mexico service; provider terms apply | None |
| ECCC AQHI | Canadian AQHI observations | Open Government Licence – Canada; attribute ECCC | None |
| WFIGS | U.S. reported wildfire incidents | U.S. government public data; item-specific provider terms apply | None |
| CWFIS | Canadian reported wildfire incidents | Open Government Licence – Canada; attribute NRCan/CWFIS | None |
| NOAA GOES-19 ABI (`ABI-L2-FDCC`) | Fire/hot-spot characterization observations audited for internal consistency (local fire/v1 and hosted fire/v2) | U.S. public-domain NOAA data; no endorsement implied | None |

Legacy v8 note: forecasts are model guidance, not observations. WFIGS and CWFIS incidents do not prove plume origin. Station readings apply only at monitor locations. AirNow AQI remains provider-reported. TitanSkies calculates U.S. EPA NowCast AQI for B.C. ENV and SINAICA PM2.5 concentrations. AQHI remains a separate Canadian scale and is never converted to AQI.

GOES-19 `ABI-L2-FDCC` objects are read as original NetCDF files from `https://noaa-goes19.s3.amazonaws.com/ABI-L2-FDCC/YYYY/DDD/HH/` at a nominal five-minute cadence. TitanSkies reads raw packed values plus the file's embedded scale/offset, valid ranges, mask/DQF semantics, reported statistics, and fixed-grid projection; it never alters published values in evidence. Interpretation assumptions are versioned as `fire-interpretation-v2` in `shared/fire-contract-v1.json` — see [`docs/FIRE_VERIFICATION.md`](docs/FIRE_VERIFICATION.md). The regression archive object for 2026-05-25 09:36:18.3 UTC is fetched by SHA-256 verification and is not committed.

Operators are responsible for reviewing provider terms for their jurisdiction and intended use. The registry's `lastReviewed` field makes that review auditable; update it whenever endpoints or terms change.

The [local eight-product research pilot](docs/research/EIGHT_PRODUCT_PILOT.md#acquisition-and-storage) has a separate source registry for NOAA GOES archives, NASA Earthdata and USGS LandsatLook. Those inputs and credentials stay outside the hosted dashboard and deployment registry.

## Local Source 412 Boundary Audit

The [research collector](docs/research/source412/boundary-replay.md) uses public WIS2 core notifications over TLS from globalbroker.meteo.fr and downloads matching GTS objects from wis2.dwd.de. See [WMO transition guidance](https://community.wmo.int/site/knowledge-hub/programmes-and-initiatives/wmo-information-system-wis/guidance-transition-from-gtswis1-wis2) and the [DWD legal notice](https://www.dwd.de/EN/service/legal_notice/legal_notice_node.html). National reports and station metadata come from [Belgium's RMIB node](https://wis2node.meteo.be/), and receiver extracts and metadata from [Iowa State IEM](https://mesonet.agron.iastate.edu/request/wmo_bufr_srf.php). Station snapshots come from [NOAA GHCNh on AWS](https://registry.opendata.aws/noaa-ghcnh/) at noaa-ghcnh-pds.s3.amazonaws.com. Retain origin, licence metadata and attribution. Public access does not establish redistribution permission for every national feed. These are bounded research downloads kept outside the dashboard and repository.

The [Latvian statistic study](docs/research/source412/sigma.md) uses the [US and UK WIS2 Global Cache](https://registry.opendata.aws/wis2-global-cache/), [Japan WIS2 Global Cache](https://registry.opendata.aws/wis2-global-cache-jma/), [WMO first-order statistics table](https://codes.wmo.int/bufr4/codeflag/_0-08-023) and historical national observations and station metadata from [Latvia's open data portal](https://data.gov.lv/). The two caches can mirror the same message. Preserve versions and originating attribution.

The [historical Latvian comparison](docs/research/source412/overlap.md) uses [Iowa State MTArchive](https://mtarchive.geol.iastate.edu/) hourly IS containers and [IEM processed surface records](https://mesonet.agron.iastate.edu/request/wmo_bufr_srf.php). Keep the binary messages, station files and derived evidence local. Respect the archive's published crawl delay.
