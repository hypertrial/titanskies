# Operations

## Health and logs

```sh
curl -fsS http://127.0.0.1:8080/api/healthz
curl -sS http://127.0.0.1:8080/api/fire-data                  # fire/v1 pointer (default deployment)
docker compose logs web fire-ingest
scripts/run_python.sh scripts/check-publication.py --fire   # fire/v1 pointer, manifest hash, assets, freshness
# Legacy v8 only (requires the legacy profile; not part of the default deployment):
# docker compose --profile legacy up -d ingest
# curl -sS http://127.0.0.1:8080/api/context-health?expectedVersion=8
# docker compose --profile legacy logs ingest
```

HTTP 503 from `/api/fire-data` is expected during first-start initialization (before the first fire publication). Fire freshness is reported independently in `fire/status.json` (`freshness`/`ingestion`/`verification`) and enforced by the `fire-ingest` Compose healthcheck (`check-publication.py --fire`, 30-minute minimum window). Legacy v8 semantics (only under `--profile legacy`): HTTP 503 during initialization; `degraded` with HTTP 200 means a valid v8 publication remains usable but a provider failed, went stale, or was retained; AirNow `unavailable` is expected when `AIRNOW_API_KEY` is empty; the v8 heartbeat expires after twice `CONTEXT_WATCH_SECONDS` (30-minute minimum). `COMPOSE_CONCURRENCY` (1-4, default 1) parallelizes legacy v8 frame composition; raise it only after `scripts/benchmark_context.py` shows a wall-time win under the 768 MiB RSS cap.

## Backup and recovery

Stop the Compose project before copying the `data` volume. The cache volume is disposable. Restore the publication volume, start the project, and run one ingest. The atomic pointer and retained previous manifest prevent a half-published state.

## Updates and rollback

`latest` advances only after a verified release. To update on that channel:

```sh
docker compose pull
docker compose up -d
```

For reproducible deployments, set `TITANSKIES_VERSION=vX.Y.Z`. For exact digest pinning, replace the image reference with `ghcr.io/hypertrial/titanskies@sha256:...` in an operator Compose override file.

Before an update, record the running digest. Keep the old image until `/api/healthz` succeeds, `/api/fire-data` returns a valid fire/v1 pointer, and `scripts/check-publication.py --fire` passes. Roll back by restoring the prior immutable tag or digest and running `docker compose up -d` again. Publication and cache volumes remain independent of the image.

Vercel rollback promotes the recorded prior deployment or reverts the private wrapper repository's public-core submodule pin. Blob publications are immutable and must not be deleted or rewritten during rollback.

## Fire verification worker (fire/v1)

The default Compose services are `web` and `fire-ingest`. `fire-ingest` polls `noaa-goes19.s3.amazonaws.com` every `FIRE_POLL_SECONDS` (default 120), audits new `ABI-L2-FDCC` objects (five-minute cadence), and publishes atomically under the `fire/` namespace in the same data volume. Independent health lives at `fire/status.json` (freshness, ingestion, verification) and is enforced by the Compose healthcheck (`scripts/check-publication.py --fire`). Durable deduplication state is `fire-checkpoint.json` in the data volume; downloaded NetCDF files live in the cache volume and may be deleted safely.

Operational notes:

- A contradiction (UNSAT) is a successful audit. A corrupt scan is marked `unavailable`. The worker publishes only if at least one successful scan remains after retention. On a first run with only corrupt scans, check the checkpoint and status file. There is no pointer yet.
- Unavailable scans remain in the timeline when other scans succeed. Only successful audits count toward `scansAnalysed`, freshness and the latest verification results. An idle poll can initialize or prune the checkpoint without publishing a manifest.
- When the interpretation changes, the worker starts a separate set of decisions for the new policy. It keeps the last publication visible until a new scan has been audited successfully or a valid current-policy checkpoint can be restored. While the upgrade is pending, the dashboard flags the older policy. Freshness and verification counts describe the active publication. Ingestion counters describe the latest attempt, whose outcome can be `pending_interpretation` or `failed`.
- `docker compose run --rm fire-ingest fire-ingest-once` performs one polling pass (also `npm run ingest:fire:once` on a host checkout).
- Hosted deployments expose the same worker at the bearer-authenticated `/api/fire` endpoint. The [checked-in Cron schedule](../vercel.json) is effectively paused. See the [Vercel notes](VERCEL.md#fire-verification-viewer-firev1) before expecting regular updates. The checkpoint lives in Blob at `fire/checkpoint.json` and downloads use a temporary cache.
- The discovery lookback window (24 h) plus `max_new_scans` per pass bounds catch-up work; newest scans are processed first.
- To backfill history without publishing, use `scripts/run_python.sh scripts/fire.py backfill` (see [`FIRE_VERIFICATION.md`](FIRE_VERIFICATION.md)); keep its cache and JSONL checkpoint outside Git.
- Rollback to the v8 forecasting product: redeploy the prior image, or run `docker compose --profile legacy up -d ingest` with the legacy UI restored by reverting the cutover change. The v8 `context/` namespace is untouched by fire publication.

## Troubleshooting (fire)

- `initializing` fire page: the worker has not published yet; check `docker compose logs fire-ingest` and outbound HTTPS to `noaa-goes19.s3.amazonaws.com`.
- stale badge: compare `fire/status.json` `freshness.latestScanStart` with the archive; solver timeouts appear as TIMEOUT findings, not stalls.
- disk growth: retention keeps the newest `retainedScans` (576) manifest entries and garbage-collects unreferenced assets after each publish; the cache volume holds raw downloads and can be cleared when the worker is stopped.

## Troubleshooting

- `initializing`: run a single ingest (`docker compose run --rm fire-ingest fire-ingest-once`) and inspect `docker compose logs fire-ingest`. Demo mode (`npm run dev:fire-demo`) can confirm the application without network access.
- stale fire publication: verify outbound HTTPS/DNS access to `noaa-goes19.s3.amazonaws.com` and available volume space.
- legacy v8 (profile only): one failed provider leaves the v8 publication intact by design (source isolation); check the provider's official status and retry later.
- permission errors: web needs read-only access to the publication volume; the ingest/fire-ingest workers need write access to publication and cache volumes.
- low space: preserve publication data, clear only cache, then rerun ingest. Recommended persistent capacity is 1 GiB minimum.

Never log or publish credentials. Do not manually edit a manifest or pointer; regenerate through ingest.
