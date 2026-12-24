# TitanSkies

TitanSkies is a self-hostable platform for **continuous verification of satellite fire observation data**, maintained under the Hypertrial Labs umbrella. It continuously ingests NOAA GOES-19 ABI Level 2 Fire/Hot Spot Characterization data (`ABI-L2-FDCC`, five-minute CONUS scans), checks whether the statistics published inside each file can mathematically agree with the measurements in that same file, and publishes independently reproducible evidence.

> The primary question is: *"Can the statistics published in a satellite observation file mathematically agree with the measurements contained in that same file?"* Consistency is not ground truth: a compatible file does not prove a real-world fire occurred, and a contradiction does not prove one did not. TitanSkies is not an alert or emergency service.

## Research and Website

[Mount Baker radar precipitation and modeled runoff](docs/research/mount-baker/README.md) includes the scientific findings, limitations and local replay. The static website uses the reviewed summary and figure at an exact public commit. The GOES-19 dashboard and verification tools remain available locally.

## Publishing the Research Website

**Pushing to this repository’s `main` does not deploy [www.titanskies.com](https://www.titanskies.com/).** Vercel builds the private `hypertrial/titanskies-vercel` repository. The independent website repository maintains its research citation, summary and figure manually.

For an authorized release, follow the [wrapper deployment guide](https://github.com/hypertrial/titanskies-vercel#build-and-verify). Report a public push as pushed until you verify the production revision and the visible change on the live site.

## What a finding looks like

In the GOES-19 scan at 09:36:18.3 UTC on May 25, 2026, the only eligible fire pixel has 65.222672 MW of radiative power. The mean and maximum match that reading, but the minimum is 0 MW. A single reading cannot have two different extrema. The raw temperature and area minima fall outside their fields' valid ranges, so TitanSkies treats both as unavailable. Their means and maxima agree within the encoding precision.

Open `/scans/goes-19/2026-05-25/093618` on a running instance for the original NOAA file, calculation and replay instructions. This page is independent of the dashboard’s rolling window. [Reproduce the weekly comparison](docs/FIRE_VERIFICATION.md#counting-zero-power-minima) for all 2,016 scans from May 25–31, 2026.

The header identifies NOAA’s GOES-19 weather satellite as the public source. The offline demo uses simulated readings and is labelled **Simulated Data**.

The dashboard opens with the latest example of the most frequent individual mismatch in the past 48 hours. The two figures compare the reported statistic with the value calculated from the same file’s usable readings. The frequency counts only scans where TitanSkies could check that statistic. When no such mismatch exists, the dashboard summarizes the available checks and their coverage.

**Check the Evidence** shows the calculation, readings in ascending order, exclusions and other checks for the featured scan. **Explore Scans** opens the two-hour plot and 48-hour history. Select a point or choose an hour and a five-minute observation. Use the left and right arrow keys to navigate either chart and Escape to dismiss a tooltip. Browsing does not change the featured example. The map and measurements table share a pixel selection.

In the offline demo, open **Check the Evidence** for the 09:36 UTC example. Expand **Methodology and Evidence**, download the evidence JSON, save it as `evidence.json`, and replay it offline. The separate SMT-LIB download contains the solver query. Checks without a numerical claim have only a digest to verify.

```sh
scripts/run_python.sh scripts/fire.py replay evidence.json
```

Formal guarantees, tolerances, and limitations are specified in [`docs/FIRE_VERIFICATION.md`](docs/FIRE_VERIFICATION.md).

## Quick start — offline demo (no network)

Use Node.js 22.13 or later in the 22.x series, Python 3.12 and uv. Initial dependency installation requires network access unless the packages are cached.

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

Use Chicago title case (18th edition) for UI labels and headings. Keep explanatory sentences in sentence case and preserve scientific units. Run `npm run check:titles` for the focused check included in `npm test`. Add test cases for new text generated by helpers, since the markup check cannot evaluate arbitrary expressions.

```sh
npm test && npm run lint && npm run typecheck && npm run build
scripts/run_python.sh -m mypy
scripts/run_python.sh -m pytest
npm run check:public
scripts/verify-checks
```

The default test suite runs fully offline (synthetic NetCDF fixtures are generated in-test). The real regression file test activates only when `TITANSKIES_FIRE_REGRESSION_FILE` points at a fetched copy.

## Make commands

We follow [Hypertrial Make v0.1.0](https://github.com/hypertrial/standards/blob/v0.1.0/standards/make.md).
Run `make help` for this project's commands and prerequisites.

| Command | Runs here |
| --- | --- |
| `make setup` | `npm ci`, `uv sync --frozen --all-extras` |
| `make build` | `npm run build` |
| `make test` | `lake build` (all Lean checkers), `npm test`, `pytest tests/python` |
| `make lint` | `npx eslint .`, `ruff check` |
| `make format` | `ruff format` on Python sources. No JavaScript formatter is configured. |
| `make format-check` | `ruff format --check` on the same sources |
| `make typecheck` | `npm run typecheck`, `mypy` |
| `make check` | format-check, lint, typecheck and test |
| `make verify` | `npm run check:public`, `gitleaks git`, `fire.py prove`, `fire.py prove --broken`, Lean differential tests, NASA product checks (`make nasa-check`), replay of the committed synthetic evidence |
| `make lean-test` | Build Lean checkers and run the offline fire and [Source 412](docs/research/source412/README.md) regression tests. |
| `make verify-water` | [Mount Baker Lean and Z3 proofs](docs/research/mount-baker/verification.md), synthetic water checks. Compiled Fortran and archived replay run separately. |
| `make nasa-check` | `pytest tests/python/landsat tests/python/viirs tests/python/imerg tests/python/glm tests/python/sentinel2`, synthetic NASA demo evidence check |
| `make audit` | `npm run audit:prod`, which needs npm registry access |
| `make ci` | build, check, verify and audit, each once |
| `make clean` | Removes Next.js, lint, test and Python caches. Keeps `node_modules`, `.venv`, `.cache` (fetched data) and `artifacts/`. |

`make verify` checks six declared claims, all locally and without network access. The reducer obligations hold under Z3, and the broken control produces counterexamples. The Lean checkers re-decide their products' claims on synthetic inputs and agree with the Python checkers. The NASA product suites (Landsat, VIIRS fire, IMERG, GOES-19 GLM, Sentinel-2, GOES-19 RRQPE) pass and their committed synthetic demo evidence verifies; the GOES-19 RRQPE checker is promoted under contract v2 for its counts+maximum claim only (320/320 SAT on the withheld confirmation audit; minimum/mean/std remain diagnostics — see `docs/RRQPE_VERIFICATION.md`). Landsat's promoted claim is the QA_RADSAT reserved-bit discipline under contract v2; its cloud-cover comparison is diagnostic-only after the 480-scene audit showed the compared quantities differ semantically. Supplier provenance is now satisfiable for Landsat (Planetary Computer `Content-MD5`, verified on real bytes) and Sentinel-2 (CDSE multihash-suffix SHA3-256 / S3 ETag MD5, likewise verified). Each committed synthetic fire evidence record replays with a matching digest, and re-solves its SMT-LIB query where it has one. The public tree contains no credentials or local deployment state, and the git history has no gitleaks findings. It does not establish that any satellite file or fire is correct. Consistency is not ground truth. `gitleaks` and Lean 4.35.0 (elan or `make lean-setup`) must be on `PATH`, or `make verify` fails.

Not run by `make`: Playwright end-to-end tests, Docker and Compose smokes, the research suite, live `fetch` and `backfill`, the regression file test (it needs a live download), and release verification. Hosted Heavy and release workflows cover these. `scripts/verify-demo` rewrites tracked demo files, so it stays out of `verify`.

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

- `GET /api/fire-data` returns the local `fire/v1` pointer or redirects to the hosted `fire/v2` pointer. The former hosted dashboard is retired. A compact overview covers the retained scans. The browser requests older detail pages, pixels, boundaries and evidence on demand.
- `GET /data/fire/...` streams only allowlisted, hash-verified fire JSON beneath `TITANSKIES_DATA_DIR`; traversal, symlinks, oversized bodies, and wrong hashes fail closed.
- `GET /api/healthz` is a process liveness probe. Fire publication health is `scripts/check-publication.py --fire` (Compose healthcheck).

Docker has no HTTP ingest or administration endpoint. No deployment or infrastructure change is made by the verification commands above.

## Source 412 Rainfall Study

For Osaka in September 2026, switching rainfall references reversed the GFS and IFS ranking by mean absolute error. Replacing only the matched station contributions changed both models’ September 6 classifications at 50 mm but left the monthly ranking intact. This was a new evaluation of archived forecasts.

[Forecast scores and the September 6 event](docs/research/source412/forecast-verification.md) · [Downstream evidence](docs/research/source412/downstream-evidence.md) · [Lean checks](docs/research/source412/forecast-proof.md)

[Published rainfall impacts and downstream tests](docs/research/source412/rainfall-impact.md) · [Osaka Lean proof and replay](docs/research/source412/osaka-proof.md)

See the [2026 rainfall comparison](research_notes/source-412/README.md) for the findings, sampling limitations, analysis code and offline checks.
