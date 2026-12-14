# Vercel deployment

TitanSkies production runs on Vercel Pro with Fluid Compute. The private deployment repository contains only deployment metadata and a public HTTPS submodule named `titanskies`, pinned to an exact reviewed commit from this repository. Configure the Vercel project's Root Directory as `titanskies`; promote production only through a reviewed submodule-pin change.

## Environment separation

Production requires these server-side variables:

- `STORAGE_BACKEND=blob`
- `CONTEXT_SOURCE=live`
- `BLOB_READ_WRITE_TOKEN`
- `BLOB_STORE_ID`
- `PUBLIC_BLOB_BASE_URL`
- `CRON_SECRET`
- `CONTEXT_WATCH_SECONDS=3600` (legacy v8 health freshness window; the hosted hourly v8 cron was removed from `vercel.json` to cut idle compute cost — see below)
- optional provider credentials such as `AIRNOW_API_KEY`

`PUBLIC_BLOB_BASE_URL` must be the HTTPS origin of the selected Vercel Blob store. Blob mode refuses to start when any required storage setting is missing or malformed. `BLOB_READ_WRITE_TOKEN`, `CRON_SECRET`, and provider credentials must never use a `NEXT_PUBLIC_` name.

Preview deployments set `STORAGE_BACKEND=local`, `CONTEXT_SOURCE=demo`, `NEXT_PUBLIC_CONTEXT_URL=/demo/context/latest.json`, and `NEXT_PUBLIC_FIRE_URL=/demo/fire/latest.json` (or `TITANSKIES_DATA_DIR=public/demo`). Do not assign Blob credentials, provider keys, or `CRON_SECRET` to Preview. Without a valid Cron secret, `/api/context` fails closed with HTTP 401; preview rendering reads only bundled synthetic data.

## Cutover and rollback

Before promoting a new pin, record the current production deployment ID, `/api/context-health` response, `context/latest.json` pointer, domain, Blob store ID, and environment-variable names without recording their values. Deploy and inspect a demo-only preview, then promote the reviewed pin.

After promotion, verify that the previous pointer remains readable, the next Cron run publishes successfully, `/api/context-health?expectedVersion=8` is healthy or intentionally degraded, and `www.titanskies.com` serves the v8 contract.

Rollback by promoting the recorded deployment or reverting the private repository's submodule pin. Never delete or rewrite Blob publications during rollback.

## Fire verification viewer (fire/v1)

The default application is now the fire verification dashboard. The read-only hosted path is `GET /api/fire-data`, which redirects to `${PUBLIC_BLOB_BASE_URL}/fire/latest.json` when `STORAGE_BACKEND=blob` (same fail-closed rules as `/api/context-data`), or validates and returns the local `fire/latest.json` pointer otherwise. Preview deployments must also set `NEXT_PUBLIC_FIRE_URL=/demo/fire/latest.json` to use the bundled synthetic fire demo (or rely on `STORAGE_BACKEND=local` with `TITANSKIES_DATA_DIR=public/demo`). The hosted fire writer is the bearer‑authenticated `GET /api/fire` Vercel Cron function (`api/fire.py`, schedule pseudo-paused at `0 0 29 2 *` — effectively never fires; restore `*/5 * * * *` to resume 5-minute ingest), which runs the same fire worker against Blob storage with its dedup checkpoint stored at `fire/checkpoint.json` in the Blob store (serverless filesystems are ephemeral). It fails closed without `CRON_SECRET`, exactly like `/api/context`. The v8 `/api/context` function remains in-tree as the legacy rollback path only — its hourly hosted cron schedule was removed from `vercel.json` because each run burned ~114 CPU-seconds (plus ~194 MB of provider downloads) while the legacy publication was already stale; refresh v8 by invoking the endpoint manually with the cron secret or by running the Compose `legacy` profile. The endpoint does not publish fire data.
