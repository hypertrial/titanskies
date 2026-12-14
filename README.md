# TitanSkies

TitanSkies is a self-hostable platform for **continuous verification of satellite fire observation data**, maintained under the Hypertrial umbrella. It continuously ingests NOAA GOES-19 ABI Level 2 Fire/Hot Spot Characterization data (`ABI-L2-FDCC`, five-minute CONUS scans), checks whether the statistics published inside each file can mathematically agree with the measurements in that same file, and publishes independently reproducible evidence.

> The primary question is: *"Can the statistics published in a satellite observation file mathematically agree with the measurements contained in that same file?"* Consistency is not ground truth: a compatible file does not prove a real-world fire occurred, and a contradiction does not prove one did not. TitanSkies is not an alert or emergency service.

## What a finding looks like

In the GOES-19 scan at 09:36:18.3 UTC on May 25, 2026, the only eligible fire pixel has 65.222672 MW of radiative power. The mean and maximum match that reading, but the minimum is 0 MW. A single reading cannot have two different extrema. The raw temperature and area minima fall outside their fields' valid ranges, so TitanSkies treats both as unavailable. Their means and maxima agree within the encoding precision.

The dashboard leads with the most frequent individual discrepancy and the number of comparable scans. Select a point in the two-hour plot or use the hour picker below the 48-hour verification history and choose a five-minute observation to inspect a scan. Expand a measurement to see the reported values, calculations and eligible pixel count. The optional geographic view links each mapped pixel to its measurements.

Select the synthetic 09:36 demo scan and expand **Fire power**. Open **Methodology and evidence**, download the evidence JSON, save it as `evidence.json`, and replay it offline. The separate SMT-LIB download contains the solver query. Checks without a numerical claim have only a digest to verify.

```sh
scripts/run_python.sh scripts/fire.py replay evidence.json
```

Formal guarantees, tolerances, and limitations are specified in [`docs/FIRE_VERIFICATION.md`](docs/FIRE_VERIFICATION.md).

## Quick start — offline demo (no network)

```sh
npm ci
uv sync --all-extras
npm run generate:fire-demo   # regenerates the committed synthetic demo publication
npm run dev:fire-demo
```

Open <http://127.0.0.1:3000> (Next dev default port): three synthetic scans (compatible multi-pixel, singleton contradiction, empty) demonstrate the full workflow.

## Quick start — live continuous ingestion (Docker Compose)

```sh
cp .env.example .env
docker compose up -d            # web + fire-ingest worker
docker compose logs -f fire-ingest
```

The `fire-ingest` service polls the public NOAA S3 archive (`noaa-goes19.s3.amazonaws.com`), downloads new FDCC objects, audits them, and atomically publishes `fire/v1` (immutable assets → immutable manifest → `fire/latest.json`). The `web` service mounts the publication read-only. A discovered contradiction is a **successful** audit; a corrupt input becomes an `unavailable` scan and never replaces the last healthy publication.

For a single pass instead of the loop:

```sh
npm run ingest:fire:once
```

## CLI

```sh
out=$(mktemp -d)
scripts/run_python.sh scripts/fire.py fetch --regression --dest "$out/regression.nc"
scripts/run_python.sh scripts/fire.py audit "$out/regression.nc" --out "$out"
for record in "$out"/evidence/evidence-*.json; do
  scripts/run_python.sh scripts/fire.py replay "$record"
done
scripts/run_python.sh scripts/fire.py prove                        # minimum-reducer proof obligations (expect UNSAT)
scripts/run_python.sh scripts/fire.py prove --broken               # negative control (expect SAT counterexamples)
scripts/run_python.sh scripts/fire.py backfill --start 2026-05-25T00:00:00Z --end 2026-05-31T23:59:59Z --max-scans 24 --out .cache/fire/report.json
```

## Source development

```sh
npm test && npm run lint && npm run typecheck && npm run build
scripts/run_python.sh -m mypy
scripts/run_python.sh -m pytest
npm run check:public
scripts/verify-checks
```

The default test suite runs fully offline (synthetic NetCDF fixtures are generated in-test). The real regression file test activates only when `TITANSKIES_FIRE_REGRESSION_FILE` points at a fetched copy.

## Architecture

- `ingest/fire/` — discovery, download, raw NetCDF decoder (exact rational arithmetic), deterministic validation, Z3 verification (algorithm proofs + observation consistency), evidence, atomic publication, polling worker, historical backfill.
- `shared/fire-contract-v2.json` — hosted hourly publication layout. Run `scripts/run_python.sh scripts/benchmark_fire.py` for offline payload and cost checks.
- `shared/fire-contract-v1.json` — versioned `fire/v1` contract: interpretation policy (`fire-interpretation-v2`), rule IDs, budgets, suffixes, solver timeouts. GOES-19 is registered in `shared/data-sources.json`.
- `src/data/fire/`, `src/components/fire/` — typed client, SVG comparison plot, verification history, scan details, optional map and evidence downloads.
- `src/server/firePublicationContract.ts`, `app/api/fire-data` — pointer/manifest validation and the read-only hosted path (local files or Vercel Blob redirect), fail-closed like v8.

## Data and licensing

Software and bundled synthetic demo files are MIT-licensed. Live NOAA data is U.S. government data under NOAA open-data terms; it is fetched at runtime, never committed, and not relicensed. See [`DATA_SOURCES.md`](DATA_SOURCES.md), [`shared/data-sources.json`](shared/data-sources.json), and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). Python additions: `netCDF4` and `z3-solver` (see notices).

## Legacy v8 rollback

The former smoke-forecast/AQI product (contract v8: 37 hours, eight providers) is no longer the default interface, but its ingest and contract remain isolated in-tree. Roll back by reverting the Phase 8 cutover change or redeploying the prior image; `docker compose --profile legacy up -d ingest` re-enables the v8 worker (`npm run ingest:legacy`) against its unchanged `context/latest.json` namespace. See [`docs/OPERATIONS.md`](docs/OPERATIONS.md).

## Read-only HTTP interfaces

- `GET /api/fire-data` returns the local `fire/v1` pointer or redirects to the hosted `fire/v2` pointer. The [hosted dashboard](docs/VERCEL.md) updates hourly with five-minute observations. A compact overview covers the retained scans. The browser requests older detail pages, pixels, boundaries and evidence on demand.
- `GET /data/fire/...` streams only allowlisted, hash-verified fire JSON beneath `TITANSKIES_DATA_DIR`; traversal, symlinks, oversized bodies, and wrong hashes fail closed.
- `GET /api/healthz` is a process liveness probe. Fire publication health is `scripts/check-publication.py --fire` (Compose healthcheck).

Docker has no HTTP ingest or administration endpoint. No deployment or infrastructure change is made by the verification commands above.
