# Operations

## Health and logs

```sh
docker compose logs fire-ingest
scripts/run_python.sh scripts/check-publication.py --fire   # fire/v1 pointer, manifest hash, assets, freshness
```

Before the first fire publication there is no pointer yet; that initializing state is expected on first start. Fire freshness is reported independently in `fire/status.json` (`freshness`/`ingestion`/`verification`) and enforced by the `fire-ingest` Compose healthcheck (`check-publication.py --fire`, 30-minute minimum window).

## Backup and recovery

Stop the Compose project before copying the `data` volume. The cache volume is disposable. Restore the publication volume, start the project, and run one ingest. The atomic pointer and retained previous manifest prevent a half-published state.

## Updates and rollback

`latest` advances only after a verified release. To update on that channel:

```sh
docker compose pull
docker compose up -d
```

For reproducible deployments, set `TITANSKIES_VERSION=vX.Y.Z`. For exact digest pinning, replace the image reference with `ghcr.io/hypertrial/titanskies@sha256:...` in an operator Compose override file.

Before an update, record the running digest. Keep the old image until `scripts/check-publication.py --fire` passes against the publication volume. Roll back by restoring the prior immutable tag or digest and running `docker compose up -d` again. Publication and cache volumes remain independent of the image.

The independent static research website is maintained in the private website repository. Its current deployment has no Blob store or ingestion schedule.

## Fire verification worker (fire/v1)

The default Compose service is `fire-ingest`. It polls `noaa-goes19.s3.amazonaws.com` every `FIRE_POLL_SECONDS` (default 120), audits new `ABI-L2-FDCC` objects (five-minute cadence), and publishes atomically under the `fire/` namespace in the same data volume. Independent health lives at `fire/status.json` (freshness, ingestion, verification) and is enforced by the Compose healthcheck (`scripts/check-publication.py --fire`). Durable deduplication state is `fire-checkpoint.json` in the data volume; downloaded NetCDF files live in the cache volume and may be deleted safely.

Operational notes:

- A contradiction (UNSAT) is a successful audit. A corrupt scan is marked `unavailable`. The worker publishes only if at least one successful scan remains after retention. On a first run with only corrupt scans, check the checkpoint and status file. There is no pointer yet.
- Unavailable scans remain in the timeline when other scans succeed. Only successful audits count toward `scansAnalysed`, freshness and the latest verification results. An idle poll can initialize or prune the checkpoint without publishing a manifest.
- When the interpretation changes, the worker starts a separate set of decisions for the new policy. It keeps the last publication visible until a new scan has been audited successfully or a valid current-policy checkpoint can be restored. While the upgrade is pending, the publication flags the older policy in `fire/status.json`. Freshness and verification counts describe the active publication. Ingestion counters describe the latest attempt, whose outcome can be `pending_interpretation` or `failed`.
- `docker compose run --rm fire-ingest fire-ingest-once` performs one polling pass (also `npm run ingest:fire:once` on a host checkout).
- The local worker uses the `fire/v1` namespace; the hourly Vercel cron handler (`api/fire.py`) publishes the hosted `fire/v2` index from the same worker code.
- The discovery lookback window (24 h) plus `max_new_scans` per pass bounds catch-up work; newest scans are processed first.
- To backfill history without publishing, use `scripts/run_python.sh scripts/fire.py backfill` (see [`FIRE_VERIFICATION.md`](FIRE_VERIFICATION.md)); keep its cache and JSONL checkpoint outside Git.

## Troubleshooting (fire)

- `initializing` fire page: the worker has not published yet; check `docker compose logs fire-ingest` and outbound HTTPS to `noaa-goes19.s3.amazonaws.com`.
- stale badge: compare `fire/status.json` `freshness.latestScanStart` with the archive; solver timeouts appear as TIMEOUT findings, not stalls.
- disk growth: retention keeps the newest `retainedScans` (576) manifest entries and garbage-collects unreferenced assets after each publish; the cache volume holds raw downloads and can be cleared when the worker is stopped.

## Troubleshooting

- `initializing`: run a single ingest (`docker compose run --rm fire-ingest fire-ingest-once`) and inspect `docker compose logs fire-ingest`. The committed synthetic demo under `public/demo/fire/` can confirm evidence replay without network access.
- stale fire publication: verify outbound HTTPS/DNS access to `noaa-goes19.s3.amazonaws.com` and available volume space.
- permission errors: the fire-ingest worker needs write access to publication and cache volumes; readers mount the publication volume read-only.
- low space: preserve publication data, clear only cache, then rerun ingest. Recommended persistent capacity is 1 GiB minimum.

Never log or publish credentials. Do not manually edit a manifest or pointer; regenerate through ingest.
