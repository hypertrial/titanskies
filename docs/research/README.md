# Local Satellite Research

[Source 412 reconstruction](source412/README.md) examines report order, repeated rainfall periods and matches across three weather measurements.

[GOES-19 and Source 412 verification](verification/README.md) covers the exact interval checker, rainfall field census, independent checks and replay instructions.

See [Mount Baker radar precipitation and modeled runoff](mount-baker/README.md) for the four-track investigation and local replay. The [Ferndale flood forecast study](mount-baker/ferndale.md) compares 18 forecast cycles before the December 2025 warning.

See [Future Data Investigation Priorities](FUTURE_DATA_PRIORITIES.md) for the ranked weather, water and climate research opportunities.

Run from the public checkout with Python 3.12 and `uv sync --frozen --all-extras`. Use `uv run --extra research python scripts/research.py doctor` to inspect local capacity. No hosted configuration or credentials are required. Keep the research cache, reports, and all live evidence out of Git.

See [Satellite Rainfall Verification](RAINFALL.md) for the local rainfall study and its offline replay workflow.

See the [Atmospheric Wind Integrity study](WIND_AUDIT.md) for the separate local GOES duplicate and layer-count audit.

## Dependency Updates and Existing Studies

The research engine includes the SHA-256 of `uv.lock` in its policy identifier.
After a dependency update, status for the new policy may show zero processed files even when
a previous run finished. Preserve the original snapshots, receipts, outputs and Git revision.
The lockfile used for the original rollout audit is available at `ce9a91e:uv.lock`.
Use `.venv/bin/python scripts/research.py audit verify` to replay an existing briefing offline without rebuilding the study.
Keep the original evidence under its original policy. A fresh analysis under the updated
dependencies requires separate results and a new validation run.

## Protocol

Freeze the protocol before looking at new outcomes. The replication study imports the four original local survey manifests from `.cache/fire/local-survey`. The manifests identify prior observations even when a revision has changed. The input files and generated data remain local. The general archive tools can be used independently of the pilot.

May 21, 2025 is a hypothesis selected from discovery files. Use the [corrected rollout announcement](https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1515.html) and [outage notice](https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1818.html). Compare the rate of impossible reported zero power minima, among nonempty count-reconciled eligible observations with independent checks, before and after each satellite's scheduled cutoff. Keep discovery observations and unresolved counts separate. Test for strict positivity across every valid power pixel allowing for rounding and clipping. Report both observed acquisition brackets and any gaps. The schedule cannot establish a root cause. Internal agreement cannot confirm fires.

## Sources

Use only NOAA's [public archive](https://registry.opendata.aws/noaa-goes/) and the [ABI Level 2 product guide](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf). The research source registry in `research/protocol.py` permits noaa-goes16, noaa-goes17, noaa-goes18 and noaa-goes19 on s3.amazonaws.com, over HTTPS, with no credentials. Reviewed December 15, 2026. Attribute NOAA, U.S. government work, no endorsement implied. Store unchanged source bytes. All derived comparisons, classification decisions and figures are TitanSkies research. Operational dates conservatively exclude handover days. Use [NOAA platform status](https://www.ospo.noaa.gov/operations/goes/status.html) and notices when updating them.

## Running a Study

Use the public checkout only. The hosted dashboard, production publication contract, and deployment credentials play no part in this workflow. Install the locked development and research tools. The CLI coordinates a single writer per study and holds a shared volume lock while it works. Use it for mutations. The lower-level archive and warehouse functions are implementation details and must run inside the coordinator.

```sh
uv sync --frozen --all-extras
.venv/bin/python scripts/research.py doctor
.venv/bin/python scripts/research.py freeze
.venv/bin/python scripts/research.py plan may-2025
.venv/bin/python scripts/research.py run survey --workers 6
.venv/bin/python scripts/research.py run may-2025 --workers 6
.venv/bin/python scripts/research.py run environmental-pilot --workers 2
```

The original survey and a confirmatory May run require the original discovery files or, for the May exclusions alone, a copy of the original frozen protocol. Restore the latter to the research directory before freezing. Keep it local. A clean checkout with no discovery manifests freezes an empty exclusion list and can run the May pipeline **only as exploratory research**. Skip the survey command there. Its May validation exits with code 2 and historical activation stays disabled. A partially restored survey fails closed.

Repeating a run resumes acquisition and processing and writes a new snapshot. A changed verification policy requires fresh processing. Each object has its own URL, version identifier, SHA-256 and state. A missing scheduled observation has no object in the inventory. A failed listing, failed transfer, unreadable source, inconclusive result and superseded revision have different meanings. Retain each one in coverage accounting. The original grid survey counted all non-fill power values and reported invalid values separately. Compare its non-fill count less its invalid count with the current valid-grid count. The original survey has one documented unreadable input. Replication requires that exact exclusion and matching readable hashes.

```sh
.venv/bin/python scripts/research.py status may-2025
.venv/bin/python scripts/research.py retry may-2025 --quarantine
.venv/bin/python scripts/research.py retry environmental-pilot --evicted
.venv/bin/python scripts/research.py inventory may-2025
.venv/bin/python scripts/research.py fetch may-2025
.venv/bin/python scripts/research.py process may-2025 --workers 6
.venv/bin/python scripts/research.py snapshot may-2025
.venv/bin/python scripts/research.py finalize may-2025
.venv/bin/python scripts/research.py export may-2025
```

For a single command after inventory, use `process <study> --follow`. It fetches pending inputs first, then processes the local queue under the same study lock. It exits when that queue is exhausted. It does not wait for a separate fetch process.

Use retry after diagnosis. Failed downloads are retried once per resumed run after bounded HTTP retries. Quarantined or evicted inputs require the corresponding explicit flag. The retained hash must match when the same archived input is reacquired. Run the study again after requeueing. A restored environmental file counts toward the budget once. If the current policy already has a sealed result, the runner checks the bundle and input hash before returning the file to completed status. Study validation replays evidence and rehashes available inputs. It returns a nonzero status on an incomplete study. A snapshot, export, or successful integrity check alone does not establish study completion. The selected snapshot lives under the ignored research directory in `warehouse/<study>/<snapshot>/`. Open `report/index.html` locally. Use an exact ID or hash from the observations CSV with `replay <study> <identifier> --source`.

## Scope of the Comparisons

The two 28-day fire series per satellite cover 24,192 nominal scans. Four weeks before and after the cutoffs, the control windows add 1,728 nominal scans. Times are UTC scan starts. Operational minus superseded and prior discovery cases define the confirmation population. Analyze a scan crossing a cutoff again with that scan excluded. Both day-block bootstrap intervals and change-point screens are exploratory. Inspect the recorded delivery outage before interpreting the observed transition. The schedule alone cannot establish why an observation changed.

For the environmental pilot, select five days per stratum using the frozen hash seed. Rank observations within that pool by hash, rotate across six-hour UTC bands, and use a single latest creation per interval. Shortfalls remain visible. Both decoders check every selected grid. See [environmental diagnostics](environment.md), [paired observations](pairing.md), [reports](reporting.md) and [reproducibility](reproduction.md) for limitations.

## Storage and Historical Expansion

Keep at least 40 GiB free. The local non-fire budget is 40 GiB and the configured external budget is 250 GiB. Fire sources are permanent. Run `compact --bytes 1073741824` for a dry run. Add `--execute` only when reclaiming space. It can remove eligible environmental inputs up to the first whole file meeting the requested bytes. A smaller amount may be reclaimed when protected inputs dominate.

```sh
.venv/bin/python scripts/research.py history-plan
.venv/bin/python scripts/research.py benchmark --rows 1000000
.venv/bin/python scripts/research.py migrate "/Volumes/Research/TitanSkies"
.venv/bin/python scripts/research.py migrate "/Volumes/Research/TitanSkies" --execute
.venv/bin/python scripts/research.py backfill --start 2025-05-01 --end 2025-06-01 --platforms G18 G19
.venv/bin/python scripts/research.py progress
.venv/bin/python scripts/research.py backfill
.venv/bin/python scripts/research.py recent --days 2 --every-hours 24
```

The example path stands for an existing empty directory on a selected external drive. The benchmark measures a synthetic inventory and resumed checkpoint. It contributes zero real comparisons. The external runner requires a validated May snapshot, a verified archive and enough room for the next stage. Full backfill covers GOES-16 through GOES-19 up to the last complete UTC day. It is resumable at monthly boundaries and inside a month. Recent refresh is a foreground command. Repetition stops when that command stops. No scheduler is installed. See [storage](storage.md) and [history](history.md) for operating details.

See [Local Rollout Audit](ROLLOUT_AUDIT.md) for the separately versioned follow-up and its battery policy.

For the separately versioned multi-product study, see the [Eight-Product Satellite Verification Pilot](EIGHT_PRODUCT_PILOT.md).
