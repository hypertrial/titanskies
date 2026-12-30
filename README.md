# TitanSkies

TitanSkies is a self-hostable platform for **continuous verification of satellite fire observation data**, maintained under the Hypertrial Labs umbrella. It continuously ingests NOAA GOES-19 ABI Level 2 Fire/Hot Spot Characterization data (`ABI-L2-FDCC`, five-minute CONUS scans), checks whether the statistics published inside each file can mathematically agree with the measurements in that same file, and publishes independently reproducible evidence.

> The primary question is: *"Can the statistics published in a satellite observation file mathematically agree with the measurements contained in that same file?"* Consistency is not ground truth: a compatible file does not prove a real-world fire occurred, and a contradiction does not prove one did not. TitanSkies is not an alert or emergency service.

## Research and Website

[Research citations and technical reports](PAPERS.md)

[Mount Baker radar precipitation and modeled runoff](docs/research/mount-baker/README.md) includes the scientific findings, limitations and local replay. The static website uses the reviewed summary and figure at an exact public commit. The GOES-19 verification tools remain available locally.

## Publishing the Research Website

**Pushing to this repository’s `main` does not deploy [www.titanskies.com](https://www.titanskies.com/).** Vercel builds the private `hypertrial/titanskies-vercel` repository. The independent website repository maintains its research citation, summary and figure manually.

For an authorized release, follow the [wrapper deployment guide](https://github.com/hypertrial/titanskies-vercel#build-and-verify). Report a public push as pushed until you verify the production revision and the visible change on the live site.

## What a finding looks like

In the GOES-19 scan at 09:36:18.3 UTC on May 25, 2026, the only eligible fire pixel has 65.222672 MW of radiative power. The mean and maximum match that reading, but the minimum is 0 MW. A single reading cannot have two different extrema. The raw temperature and area minima fall outside their fields' valid ranges, so TitanSkies treats both as unavailable. Their means and maxima agree within the encoding precision.

The committed offline demo publication under `public/demo/fire/` carries the original NOAA file's evidence for this scan, independent of the rolling publication window. [Reproduce the weekly comparison](docs/FIRE_VERIFICATION.md#counting-zero-power-minima) for all 2,016 scans from May 25–31, 2026. The offline demo uses simulated readings and is labelled **Simulated Data**.

The publication overview highlights the latest example of the most frequent individual mismatch in the past 48 hours. The evidence compares the reported statistic with the value calculated from the same file’s usable readings, with exclusions and other checks for the featured scan. The frequency counts only scans where TitanSkies could check that statistic. When no such mismatch exists, the overview summarizes the available checks and their coverage.

In the offline demo, take the evidence JSON for the 09:36 UTC example, save it as `evidence.json`, and replay it offline. The separate SMT-LIB file contains the solver query. Checks without a numerical claim have only a digest to verify.

```sh
scripts/run_python.sh scripts/fire.py replay evidence.json
```

Formal guarantees, tolerances, and limitations are specified in [`docs/FIRE_VERIFICATION.md`](docs/FIRE_VERIFICATION.md).

## Quick start — offline demo (no network)

Use Python 3.12 and uv. Initial dependency installation requires network access unless the packages are cached.

```sh
uv sync --all-extras
npm run generate:fire-demo   # regenerates the committed synthetic demo publication
```

The committed demo publication under `public/demo/fire/` holds three synthetic scans (compatible multi-pixel, singleton contradiction, empty) demonstrating the full workflow; replay their evidence with `scripts/fire.py replay`.

## Quick start — live continuous ingestion (Docker Compose)

```sh
cp .env.example .env
docker compose up -d            # fire-ingest worker
docker compose logs -f fire-ingest
```

The `fire-ingest` service polls the public NOAA S3 archive (`noaa-goes19.s3.amazonaws.com`), downloads new FDCC objects, audits them, and atomically publishes `fire/v1` (immutable assets → immutable manifest → `fire/latest.json`). Readers mount the publication read-only. A discovered contradiction is a **successful** audit; a corrupt input becomes an `unavailable` scan and never replaces the last healthy publication.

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

## Bettong Verification

[GLM hierarchy](docs/GLM_VERIFICATION.md) and [Fire Capacity](research/fire_capacity/README.md) use the
optional Bettong 4.1.0 wheel on Apple Silicon with Python 3.12. It targets macOS 27.0 and was tested
on 27.3. [Source 412](research/source412/STUDY.md) uses its own lock and environment.
The ingestion service does not install Bettong.

Use a new environment outside this checkout for the verification extra. Keep the original checkout,
lock, environment and evidence together for historical replay. Running `make setup` in a historical
checkout would change its environment.

```sh
umask 077
export BETTONG_ENV="$(mktemp -d)/env"
UV_PROJECT_ENVIRONMENT="$BETTONG_ENV" uv sync --locked --all-extras --python 3.12
"$BETTONG_ENV/bin/python" -B -c 'from ingest.bettong_runtime import require_bettong; require_bettong()'
export PATH="$BETTONG_ENV/bin:$PATH"
make PY=python check
make PY=python verify
```

On other platforms the root lock omits Bettong from installation. Run the separate verification checks
on a supported Mac before accepting a new investigation.

## Source development

Use Chicago title case (18th edition) for publication headings and chart labels. Keep explanatory sentences in sentence case and preserve scientific units.

```sh
make check
scripts/run_python.sh -m mypy
scripts/run_python.sh -m pytest
scripts/run_python.sh scripts/check_public_release.py
scripts/verify-checks
```

The default test suite runs fully offline (synthetic NetCDF fixtures are generated in-test). The real regression file test activates only when `TITANSKIES_FIRE_REGRESSION_FILE` points at a fetched copy.

## Make commands

We follow [Hypertrial Make v1.0.0](https://github.com/hypertrial/standards/blob/v1.0.0/standards/make.md) (Hypertrial Standards `v1.0.0`, commit `e44c167649320672768e64fca5f4fce2982dd09a51a18539b6240d161cfdcd06`). Its extension rules and the other v1 standards are not yet assessed here.
Run `make help` for this project's commands and prerequisites.

| Command | Runs here |
| --- | --- |
| `make setup` | `uv sync --frozen --all-extras` |
| `make test` | `lake build` (all Lean checkers), `pytest tests/python` |
| `make lint` | `ruff check` |
| `make format` | `ruff format` on Python sources |
| `make format-check` | `ruff format --check` on the same sources |
| `make typecheck` | `mypy` |
| `make check` | format-check, lint, typecheck and test |
| `make verify` | `scripts/check_public_release.py`, `gitleaks git`, `fire.py prove`, `fire.py prove --broken`, Lean differential tests, NASA product checks (`make nasa-check`), replay of the committed synthetic evidence |
| `make lean-test` | Build Lean checkers and run the offline fire and [Source 412](docs/research/source412/README.md) regression tests. |
| `make verify-water` | [Mount Baker Lean and Z3 proofs](docs/research/mount-baker/verification.md), synthetic water checks. Compiled Fortran and archived replay run separately. |
| `make nasa-check` | `pytest tests/python/landsat tests/python/viirs tests/python/imerg tests/python/glm tests/python/sentinel2`, synthetic NASA demo evidence check |
| `make ci` | check and verify, each once |
| `make clean` | Removes lint, test and Python caches. Keeps `.venv`, `.cache` (fetched data) and `artifacts/`. |

`make verify` checks six declared claims, all locally and without network access. The reducer obligations hold under Z3, and the broken control produces counterexamples. The Lean checkers re-decide their products' claims on synthetic inputs and agree with the Python checkers. The NASA product suites (Landsat, VIIRS fire, IMERG, GOES-19 GLM, Sentinel-2, GOES-19 RRQPE) pass and their committed synthetic demo evidence verifies; the GOES-19 RRQPE checker is promoted under contract v2 for its counts+maximum claim only (320/320 SAT on the withheld confirmation audit; minimum/mean/std remain diagnostics — see `docs/RRQPE_VERIFICATION.md`). Landsat's promoted claim is the QA_RADSAT reserved-bit discipline under contract v2; its cloud-cover comparison is diagnostic-only after the 480-scene audit showed the compared quantities differ semantically. Supplier provenance is now satisfiable for Landsat (Planetary Computer `Content-MD5`, verified on real bytes) and Sentinel-2 (CDSE multihash-suffix SHA3-256 / S3 ETag MD5, likewise verified). Each committed synthetic fire evidence record replays with a matching digest, and re-solves its SMT-LIB query where it has one. The public tree contains no credentials or local deployment state, and the git history has no gitleaks findings. It does not establish that any satellite file or fire is correct. Consistency is not ground truth. `gitleaks` and Lean 4.35.0 (elan or `make lean-setup`) must be on `PATH`, or `make verify` fails.

Not run by `make`: Docker and Compose smokes, the research suite, live `fetch` and `backfill`, the regression file test (it needs a live download), and release verification. Hosted Heavy and release workflows cover these. `scripts/verify-demo` rewrites tracked demo files, so it stays out of `verify`.

## Architecture

- `ingest/fire/` — discovery, download, raw NetCDF decoder (exact rational arithmetic), deterministic validation, Z3 verification (algorithm proofs + observation consistency), evidence, atomic publication, polling worker, historical backfill.
- `shared/fire-contract-v2.json` — hosted hourly publication layout. Run `scripts/run_python.sh scripts/benchmark_fire.py` for offline payload and cost checks.
- `shared/fire-contract-v1.json` — versioned `fire/v1` contract: interpretation policy (`fire-interpretation-v2`), rule IDs, budgets, suffixes, solver timeouts. GOES-19 is registered in `shared/data-sources.json`.
- `api/fire.py` — Vercel cron handler that runs one fire-ingest pass per hour into the local or Blob publication store.

## Data and licensing

Software and bundled synthetic demo files are MIT-licensed. Live NOAA data is U.S. government data under NOAA open-data terms; it is fetched at runtime, never committed, and not relicensed. See [`DATA_SOURCES.md`](DATA_SOURCES.md), [`shared/data-sources.json`](shared/data-sources.json), and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md). Python additions: `netCDF4` and `z3-solver` (see notices).

## Publication health

Fire publication health is `scripts/check-publication.py` (the Compose `fire-ingest` healthcheck; `--fire` is accepted for compatibility). Docker has no HTTP ingest or administration endpoint. No deployment or infrastructure change is made by the verification commands above.

## Source 412 Rainfall Study

For Osaka in September 2026, switching rainfall references reversed the GFS and IFS ranking by mean absolute error. Replacing only the matched station contributions changed both models’ September 6 classifications at 50 mm but left the monthly ranking intact. This was a new evaluation of archived forecasts.

[Forecast scores and the September 6 event](docs/research/source412/forecast-verification.md) · [Downstream evidence](docs/research/source412/downstream-evidence.md) · [Lean checks](docs/research/source412/forecast-proof.md)

[Published rainfall impacts and downstream tests](docs/research/source412/rainfall-impact.md) · [Osaka Lean proof and replay](docs/research/source412/osaka-proof.md)

See the [2026 rainfall comparison](research_notes/source-412/README.md) for the findings, sampling limitations, analysis code and offline checks.
