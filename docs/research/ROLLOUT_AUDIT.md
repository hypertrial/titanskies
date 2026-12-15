# Local Rollout Audit

This follow-up studies the May 2025 ABI rollout using the original research snapshots.
Run it from the public checkout. It has no website, account, messaging or publication integration.
The draft and all outputs remain in the ignored research volume. Never add live observations or outputs to Git.

## Running the Study

Use the locked research environment in [Local Satellite Research](README.md).
Complete the original May and environmental pilot studies first. The baseline is specific to the frozen discovery exclusions and inventory.
The following commands use the selected research root and keep its original snapshot identities.

```sh
.venv/bin/python scripts/research.py audit status
.venv/bin/python scripts/research.py audit freeze
.venv/bin/python scripts/research.py audit baseline
.venv/bin/python scripts/research.py audit run --workers 6
.venv/bin/python scripts/research.py audit verify
```

The full command is resumable. To work one stage at a time use `fire`, `environment`, `releases`, `hypotheses`, `report`, `package` and `verify` in place of `run`.
The coordinator serializes writers and holds the existing volume lock. Only the audit uses full throughput on battery, with no charge threshold.
Shutting the lid or losing power can interrupt a run. Restart the same command after waking.
The root must have over 40 GiB free plus working space. All fire originals are retained.
The 40 GiB non-fire cap covers unique resident pilot and follow-up inputs.
An exhausted capacity guard pauses progress with an error and preserves prior work. Keep protected anomalies and controls.

## Protocol and Provenance

The first freeze records an exclusive UTC end date, pilot snapshot hashes, a seed, release times and source references.
The run uses the original NOAA archive allowlist, no credentials, and the attribution and retention rules in the research README.
For the pinned documentary evidence, store local copies under the research root as `noaa-guide.pdf`,
`notices/2025.html`, `notices/2026.html` and `notices/YYYYMMDD_HHMM.html` before freezing.
The plan records missing document hashes explicitly. Public references used for this investigation include

- [May deployment](https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1515.html) and [delivery gap](https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1818.html)
- [January ancillary patch](https://www.ospo.noaa.gov/data/messages/2026/01/MSG_20260112_2209.html) and [July migration](https://www.ospo.noaa.gov/data/messages/2026/07/MSG_20260709_1935.html)
- [November release concerning another instrument](https://www.ospo.noaa.gov/data/messages/2026/11/MSG_20261116_1700.html)
- [Product guide, volume 5, section 5.20](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf#page=478)

The release registry is manually reviewed. The July timestamp describes completion of the archive delivery transition.
Notice times are hypotheses, never observed code changes. The September 2025 guide is retrospective for May.
The embedded valid range permits a zero power minimum. Applying the guide's stricter range makes that statistic unavailable.
This profile disagreement limits attribution. A positive single measurement above 75 MW can independently show that zero cannot be the minimum of that population.

## Sampling and Interpretation

The May population, original controls, scan starts and exclusions remain frozen.
After May 21 the daily design selects one observation per six-hour band per satellite and sector.
A seeded band is reserved for confirmation. Previously seen identities cannot enter confirmation.
Report gaps when an unseen observation is unavailable. Full release windows extend 24 hours before and after each event.
A switch between homogeneous daily zero and nonzero states triggers denser inspection. Persistence for the next two days expands the radius to seven days.
Only the screening subset drives this decision. Separate confirmation and screening agreement on seven consecutive UTC days is required for sustained recovery.
A later contradictory scan disqualifies sustained recovery.

Each environmental product has 50 matched pairs per satellite, balanced by UTC band.
A shift of at least 50 percentage points in zero or invalid minima or a formal minimum contradiction triggers a 24-hour expansion on each side.
The quality-zero grid is a diagnostic. It cannot establish the producer's population. Aerosol land and water summaries are separate.
Repeated archive revisions retain their own source hashes. The analytical table selects the newest revision by creation timestamp.
A filename/metadata time mismatch is quarantined and documented separately from numerical outcomes.

Raw fill, nonfinite, absent and out-of-range categories remain separate from the exact-zero flag.
Check counts and outlier diagnostics are conditional on documented masks and observable inputs.
The alternative eligibility comparison uses available quality-zero fire classes and is exploratory.
The original power proof requires reconciled counts and two independent positive-grid calculations with rounding and clipping uncertainty.
Scalar ordering and singleton diagnostics cannot establish a defect in producer code.
The UTC-day bootstrap omits the split deployment day. Segmented regression uses daily rates, one-lag Newey-West errors and Holm correction where estimable.
A constant series can yield a degenerate interval and no estimable p-value.

## Output and Verification

Open `rollout-2/report/index.html` locally. The filtered table and history chart are offline.
The sibling `audit.duckdb` contains the latest fields, archived revisions, metadata and diagnostics.
The SQLite ledger retains sealed, compressed per-source audit records, eligibility details and proof links.
Review `daily.json`, the Parquet diagnostics, version histories and sampling receipts before interpreting gaps.
`noaa-briefing` points to the last independently replayed package. Its standalone script reads packaged HDF5 bytes and checks scalar and grid values.
It does not run TitanSkies or prove software causation. The original solver evidence stays in the local warehouse.
Always rerun verification after changes. No communication is sent.


The report and briefing distinguish daily windows without a selection from files quarantined after acquisition.
The study summary lists the affected windows under `coverage.missing_daily_bands` and the files under `coverage.quarantine`.
A completed report records all six individual PDF hashes in `report/figures.json`.
If the report is interrupted, stale or altered, rerun `audit report`, then `audit package` and `audit verify`.
The previous briefing stays available until the replacement passes replay.

## Frozen Inputs and Reanalysis

Retries reuse successful daily inventories. A changed source hash or ETag can prevent recovery.
If the originally listed bytes cannot be recovered, stop audit processes, rename the entire
`rollout-2` directory to an unused sibling name such as `rollout-2-archive-001`, and leave the shared
raw files and original snapshots in place. Run `audit freeze` and `audit run` for a new study.
Review the new cutoff and inventory separately. Moving the old directory preserves its evidence.
Keep each archived acquisition ledger in place under the `rollout-2-archive-*` prefix.
The runner counts retained non-fire inputs from these ledgers once per hash against the shared cap
and excludes previously downloaded observations from later confirmation samples.

The derived analysis excludes discovery rows from recovery and relapse tests. For fire minima,
maxima and means, it maps missing, fill and nonfinite values in the original sealed records
to unavailable under the guide. Unknown remains available for statistics without a guide rule.
The version 2 synthetic order control reduces both partitions of the same population.
These transformations preserve the original packet hashes.
