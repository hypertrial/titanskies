# Historical Hourly Fire Dashboard on Vercel

The hosted dashboard, hourly schedule and Blob store have been retired. The current [static website](https://www.titanskies.com/) is maintained independently in the [website repository](https://github.com/hypertrial/titanskies-vercel). It has no submodule, ingestion schedule or Blob store.

The following instructions record the former deployment configuration. They are historical and cannot restore the removed store or deployment without a new setup.

The private deployment wrapper pins a reviewed public commit by HTTPS submodule.
Keep the project root at `titanskies`. The [fire/v2 layout](../shared/fire-contract-v2.json)
shares the [local science policy](../shared/fire-contract-v1.json). Docker retains the
local fire/v1 format and the optional legacy forecast profile. The hosted Python
environment omits the forecast dependencies and exposes no forecast writer.

## From a Public Commit to Production

1. Record the full public app SHA containing the requested change. A push to `hypertrial/titanskies` runs CI only. Redeploying the existing Vercel build repeats its existing pin.
2. For an authorized deployment, work in [hypertrial/titanskies-vercel](https://github.com/hypertrial/titanskies-vercel#promotion). Run `./scripts/promote <public-sha>` there and follow the wrapper’s release checks, preview, PR and activation steps. Keep the public SHA distinct from the wrapper commit.
3. In the wrapper run `./scripts/deployment-status <public-sha>`. Confirm the live change on [www.titanskies.com](https://www.titanskies.com/) at desktop and mobile widths and verify the live scan loads. A green build alone cannot confirm the domain switched.

## Environment and spend protection

- Preview uses `STORAGE_BACKEND=local`, `CONTEXT_SOURCE=demo`,
  `NEXT_PUBLIC_CONTEXT_URL=/demo/context/latest.json` and
  `NEXT_PUBLIC_FIRE_URL=/demo/fire/latest.json`. Keep all production credentials out of Preview.
- Production uses `STORAGE_BACKEND=blob`, `CONTEXT_SOURCE=live`, `BLOB_STORE_ID`,
  `PUBLIC_BLOB_BASE_URL` (the HTTPS store origin), `BLOB_READ_WRITE_TOKEN`,
  `CRON_SECRET` and `TITANSKIES_GIT_REV` (the full public pin).
  Leave the public fire URL override unset. Keep secrets server-side.
- Create a **project** [spend budget](https://vercel.com/docs/spend-management)
  of $4 per billing cycle with notifications, automatic project pausing disabled
  and a webhook at the production domain's `/api/fire_budget`. A project budget
  counts metered usage before the Pro credit. Set `FIRE_TEAM_ID`, `FIRE_PROJECT_ID`,
  `FIRE_BUDGET_ID` and the sensitive `FIRE_BUDGET_SECRET` to match that budget.
- The 50% event warns at $2. At 75% ($3) or higher, the signed webhook stores an
  immutable pause marker. The 100% event alerts at $4. The job checks for pauses
  before discovery, between scans and before publication. The last dashboard
  stays online. Spend checks, webhook delivery and storage visibility can lag.
  Visits, builds and shared resources can still cost money. Budget alerts do
  not guarantee a $5 ceiling.
- Leave `FIRE_INGEST_ENABLED` unset or false until the budget, webhook, pin and
  rollback checks pass. Enable it with `true` and redeploy the same pin.
  For an immediate operational stop disable it and redeploy. After a budget stop,
  confirm a new billing cycle in Vercel, set `FIRE_BUDGET_RESUME_AFTER` to that
  cycle's actual UTC start (ISO 8601 with a time zone), then redeploy.
  Never delete historical pause markers to resume.

## Processing and recovery

The sole cron calls `GET /api/fire` at minute 10 UTC each hour. It requires
the bearer secret. Each pass discovers current and previous hours and spreads
older prefix reconciliation over multiple invocations. The worker checks each
five-minute NOAA scan, prioritizes recent arrivals, and attempts up to 24 files.
A 420-second exclusive lease covers the 360-second function and its 300-second
work budget. The worker saves one checkpoint and retries failed sources while
inside the rolling 48-hour window. Longer outages may need a separate offline backfill.

Expired pending scans are discarded before download. When the interpretation
changes, the worker keeps the old publication readable until a new audit
succeeds. It excludes earlier results from the new generation.

A new generation writes immutable scan files, UTC-day pages, a plot overview and a compact index
before replacing `fire/v2/latest.json`. The head carries up to 12 observations
and totals for up to 576 retained scans. Scan assets are limited to 400 MiB.
Daily cleanup protects the current and previous generation. It only deletes
allowlisted v2 objects unreferenced at two checks at least 23 hours apart.
The local v1 and legacy v8 namespaces remain separate.

Each new scan carries a compact comparison derived from its audited summary.
The worker also reads up to 24 older summaries per run, prioritizing recent
scans. Missing comparisons appear as pending. The worker can rebuild a damaged
overview from the retained entries without downloading or auditing new NOAA data.
The same pause, interpretation and runtime checks apply to recovery.

The browser follows `/api/fire-data` to the v2 pointer. While it is missing,
`/api/fire-data?version=1` provides the previous snapshot. The browser checks
freshness against the newest observation even if the last status said healthy.
Expect a stale label after 90 minutes. The initial data consists of the pointer,
status, head, overview and selected summary. Detailed history pages, evidence,
pixels and map boundaries load on demand. The browser checks the
overview against the head's measurements and outcomes and the number of older
scans indexed for each UTC day. If the overview is missing or disagrees, the
dashboard identifies the limited coverage and keeps individual scans accessible.
The finding and coverage use only the validated overview or a complete v1
manifest with inline comparisons. Browsing a scan cannot change those totals.
The initial selection is the latest numerical discrepancy for the leading
statistic, then the latest comparable pair, then the latest available scan.
When the example is outside the head, the plot uses the overview alone until
the reader requests details. The latest observation still controls freshness.
Pending comparisons, empty populations, and missing time slots are separate.
Pointer requests time out after 15 seconds. Initial load failures receive
bounded retries. Use **Retry evidence** to retry a failed evidence request.

## Verification and rollback

1. Run the release checks against the merged public commit. Capture the previous
   deployment ID, pointer identities, health, domain, store ID and environment names
   privately. Keep values and credentials out of source control.
2. On every promotion, compare the wrapper gitlink from
   `git ls-tree HEAD titanskies` with the production `TITANSKIES_GIT_REV`
   setting. Block activation on any mismatch. The wrapper commit itself is a
   different identifier. Inspect the demo preview and require matching passing
   checks before promotion. Verify production readiness and a 401 response to an
   unauthenticated cron request. Verify a bad webhook signature cannot pause ingestion.
3. After activation, check the first two scheduled executions, the public pin in
   new evidence, stale and paused states, previous pointer readability and the
   hourly scan count. Compare actual spending and runtime at 24 hours and seven days.
4. If checks fail, disable ingestion and restore the recorded deployment or
   revert the wrapper pin. Preserve all pointers and artifacts for rollback.

## Reproducible cost estimate

Run `scripts/run_python.sh scripts/benchmark_fire.py` with synthetic data, or
add `--files DIRECTORY` with 24 consecutive standard FDCC files ending near
an hour boundary. This runs the worker on local storage with a seeded full
timeline and a separate cold recovery batch. It reports local CPU, elapsed time,
storage calls and initial JSON bytes. The synthetic 576-scan benchmark used
16,693 bytes for the head and 27,223 bytes for the overview, with 47,171 bytes
of initial JSON overall. The respective benchmark limits are 25 KB, 60 KB and
100 KB. Network latency and production cold starts require live measurement.

The [model](../scripts/benchmark_fire.py) reserves $1 for builds and at least
10 CPU seconds, 60 wall seconds at 2 GB, 100 advanced operations and 1.5 MB of
storage reads per hourly run over 31 days. It allows for 24 reads of saved
summaries per run, at least 100 KB of initial data per visit and a 50 KB
evidence record on 20% of visits. It also budgets for a 400 KB history page,
100 KB of pixel data and 652 KB of map boundaries, each on 10% of visits.
It conservatively prices the static boundaries alongside Blob delivery and
includes origin transfer. The model estimates about $2.34 monthly for
10,000 visits and $3.48 for 50,000 visits before the Pro credit using the
[listed rates](https://vercel.com/pricing) and available shared Pro edge and
transfer allowances. Reprice when regional rates, interaction patterns or shared
usage change. The stress case can activate the $3 ingestion pause.
