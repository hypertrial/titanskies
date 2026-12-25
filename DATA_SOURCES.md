# Data sources and terms

TitanSkies is MIT-licensed software, but it does not own or relicense upstream data. A self-hosted ingest downloads current public government data for local use. The repository contains synthetic demo fixtures only; it does not redistribute fetched live datasets.

The product audits NOAA GOES-19 ABI Fire/Hot Spot Characterization files (`ABI-L2-FDCC`) for internal consistency.

> TitanSkies uses preliminary observations that may be delayed, incomplete, inaccurate, retained from an earlier update, or unavailable. Mathematical consistency or contradiction in a file does not establish whether a real-world fire occurred. It is not an emergency alert or medical service. Check source timestamps and official guidance before acting.

The authoritative machine-readable inventory is [`shared/data-sources.json`](shared/data-sources.json). It records owners, runtime host allowlists, attribution, terms, credentials, transformations, freshness limits, and review dates. `python scripts/check_public_release.py` checks that the GOES-19 source (local fire/v1 and hosted fire/v2) is registered and that runtime data URLs use only the declared government host.

| Source | Product role | Terms and attribution | Credentials |
| --- | --- | --- | --- |
| NOAA GOES-19 ABI (`ABI-L2-FDCC`) | Fire/hot-spot characterization observations audited for internal consistency (local fire/v1 and hosted fire/v2) | U.S. public-domain NOAA data; no endorsement implied | None |

GOES-19 `ABI-L2-FDCC` objects are read as original NetCDF files from `https://noaa-goes19.s3.amazonaws.com/ABI-L2-FDCC/YYYY/DDD/HH/` at a nominal five-minute cadence. TitanSkies reads raw packed values plus the file's embedded scale/offset, valid ranges, mask/DQF semantics, reported statistics, and fixed-grid projection; it never alters published values in evidence. Interpretation assumptions are versioned as `fire-interpretation-v2` in `shared/fire-contract-v1.json` — see [`docs/FIRE_VERIFICATION.md`](docs/FIRE_VERIFICATION.md). The regression archive object for 2026-05-25 09:36:18.3 UTC is fetched by SHA-256 verification and is not committed.
