# Satellite Rainfall Verification

This local study asks whether legacy GOES rainfall summaries describe the accompanying grid, whether the pattern changes at deployment, and what the evidence can establish about maps or forecasts. The software has no hosted runtime or scheduler.

## Run the Study

Use the public checkout, Python 3.12, and the locked `research`, `legacy` (ecCodes), and `dev` extras. All paths follow the existing research archive selection. The earlier `rollout-2` report, archived originals and fire briefing supply the discovery and cross-product controls. Missing prior data leave those checks incomplete.

```sh
.venv/bin/python -B -m research.rainfall doctor
.venv/bin/python -B -m research.rainfall inventory
.venv/bin/python -B -m research.rainfall run --workers 6
.venv/bin/python -B -m research.rainfall status
.venv/bin/python -B -m research.rainfall resume --workers 6
.venv/bin/python -B -m research.rainfall verify
```

Use `run` for a new study and `resume` for an interrupted study. Both reuse durable stages. `status` can run concurrently. The command takes a single writer lock and shares the parent archive migration lock. A full run can take hours. Interrupting it leaves completed inputs and checksums in place.

`inventory` lists public sources and estimates outstanding satellite bytes before bulk acquisition. Estimates exclude future radar selection, follow-ups and retries. The command freezes the last complete UTC day, the prior study sample and the selection rules. The catalog retains source revisions, and a slot uses the newest listed creation. Results from superseded files are retained separately. A missing slot contributes no numerical result. Coverage counts can overlap across study phases.

For focused work, `baseline` checks the prior 400 rainfall files, `legacy` runs the census and legacy screening, `enterprise` screens the replacement, `mechanisms` replays controls, and `ground` selects and evaluates storm cases. `compare` checks matched grids. `downstream` returns the operational evidence register. `report` publishes a new local snapshot. Only a full run orchestrates follow-ups and confirmation. A verified source import requires the exact catalog URL, size, internal identity and independently supplied SHA-256.

```sh
.venv/bin/python -B -m research.rainfall import --file "$FILE" --url "$URL" --sha256 "$SHA256"
```

Use the free public sources in the study registry. Do not commit the ignored `rainfall-1` directory or contents. The study does not request credentials, send correspondence, order data, modify older studies or change the wind collector.

## Selection and Evidence

* The [installation notice](https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1515.html) sets the May 21, 2025 cutoffs at 17:01 UTC for GOES-18 and 17:31 for GOES-19. Use scan start for the 14 days on each side, with a separate crossing label. The [GOES-19 delivery notice](https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1818.html) covers the expected 17:40 slot. It cannot establish why a particular file was absent.
* Hold out one in five seeded census hours. Exclude previously examined slots, scans crossing deployment and ground overlaps from strict confirmation. Test placebo cutoffs a week to either side and 24-hour controls four weeks away. Report GOES-16 and GOES-17 controls and product versions separately.
* Follow both products at two rotating UTC hours per day where available, with one screen and one confirmation sample. Keep the dense deployment window separate. Screen for changes in version, raw range, missing totals and closest population. Freeze additional slots and the budget before opening the daily confirmation sample. Sample both products within a day of a change and expand a persistent signal to seven days on either side as the budget permits. Require seven consecutive paired days of recovery with no later relapse. Missing intervals remain unknown.
* Check the [Enterprise product](https://www.star.nesdis.noaa.gov/smcd/emb/ff/SCaMPR.php) on its own terms. A clear failure bit can coexist with other flags. Compare its retrieval count to successful flags and its optimal percentage to unflagged pixels among non-fill flags. Keep the alternative bit-zero percentage in the measurements export. The analysis tested this interpretation first on matched deployment examples. The [retirement notice](https://www.ospo.noaa.gov/data/messages/2026/10/MSG_20261030_1330.html) gives November 2, 2026 at 15:00 UTC. Retain the original midnight window and include the announced time and any later listed legacy scans.
* Require matching satellite, time interval, projection, shape and coordinates before comparing maps. Include all matched deployments, sampled events and change windows, with a seeded monthly sample of ordinary pairs. Independently decode every rainfall grid. Cross-check at least one in ten selected map comparisons per available satellite, month and case type, and repeat exceptional differences. Distinct algorithms can give different rates even when each summary is internally consistent.

## Interpret the Numbers

The [GOES Product User's Guide, volume 5, section 5.17](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf#page=440) uses good pixels strictly above 1 mm/h for rain counts and totals. Other statistics use good pixels strictly between 0 and 100 mm/h. Compare those calculations with all good pixels, the above-one calculation and each file's declared validity limits. Preserve raw minima, maxima, means, standard deviations, totals, retrieval and rain counts, outlier diagnostics, quality percentages and default masking. Treat an explicit fill, nonfinite number, masked value and numeric zero separately.

The netCDF4 and HDF5 readers use separate packed-grid reductions and independent summaries. Compare counts, histograms, flags and attributes before interpreting any mismatch. The flag supplement rereads the original percentage attributes with HDF5. It tests fractions under a common non-fill denominator and exports both fractional and percentage units. A positive attribute for a flag absent from all non-fill pixels deserves investigation. The producer's denominator and treatment of off-Earth points remain open.

Interval certificates allow a packed-code step on either side, optional boundary membership, clipping, uncertainty around thresholds and rounding of the reported statistic. Assumptions about internal accumulation are explicit. An encoded zero could hide very light rain. A nearest reconstructed average is descriptive. A file-range violation or an invalid raw number alone cannot prove an impossible numerical claim. A contradiction requires documentary support, two agreeing readers, a reconciled population and disjoint bounds under all supported interpretations. The standalone solver check tests interval intersection. It cannot identify producer code.

Compare the existing fire evidence and selected temperature controls, keeping their separate eligibility rules. Synthetic checks distinguish changes to pixel selection, denominators, initialization, missing values, packing and aggregation. A shared change date can motivate further investigation. Confirming a shared defect requires direct evidence.

## Ground and Forecast Evidence

Select six high-rain periods and six matched controls with independent radar records. Use the Gulf Coast, southern Plains and two held-out western pairs. At the same locations compare duration-weighted satellite accumulation, radar-only precipitation with an adequate quality index, and pre-event flash flood guidance for one, three and six hours. Require complete temporal and spatial matches. Gauge checks accept a report within seven minutes across UTC day boundaries. Gauge coverage and event-level uncertainty are reported separately.

Each case binds input hashes, method versions and the result digest. Cross-check delivery and operational documentation in the evidence register. To attribute a forecast error, require a linked operational field, a controlled run changing only that field and worse agreement with independent observations. Comparing two different map products or a threshold exceedance cannot meet that standard.

## Local Limits and Replay

The transfer ceilings are 14 GiB for the legacy census, 5 for older and daily legacy files, 8 for Enterprise, 7 for ground checks, 8 for follow-ups and 3 for metadata. The total ceiling is 45 GiB. Failed reservations remain charged. Keep at most 20 GiB of new retained material and 4 GiB of temporary space, preserving 40 GiB free plus the wind study's remaining allocation. The worker pool runs on battery, reduces concurrency under memory pressure and yields capacity when wind owns its lock. Preserve the census, controls, cases, representative originals, hashes and completed results. Only verified, reproducible inputs from this study may be released.

Open `rainfall-1/report/index.html` offline. The snapshot includes a one-page decision PDF, eight figures, CSV and Parquet tables, the full analysis record and `Rainfall-Evidence.zip`. Verify the receipt, extract the archive to a separate directory and run `python -I -B replay.py` and `python -I -B replay_rows.py` with NumPy and h5py installed. The second script recomputes the rows containing only fill values for the count anomalies and adjacent observations. `verify` also checks retained originals, checkpoint hashes, source assignments, case records and table row counts. Passing integrity checks is compatible with missing public coverage and unresolved operational use.

## Exploratory Checks Added During Review

The strict confirmation sample also excludes scans shared with ground comparisons. A separate sensitivity check excludes scans crossing the deployment, durations outside eight to twelve minutes, and retrieval counts below 95% of the satellite's census median. These exclusions leave the original census intact.

A July 2026 change in the encoding of missing totals prompted a comparison with the [NOAA cloud migration notice](https://www.ospo.noaa.gov/data/messages/2026/07/MSG_20260709_1935.html). Use the last observed fill and first observed nonfinite value as bounds. The exact transition inside an archive gap and any software cause remain unresolved.

A separate, explicitly exploratory supplement follows up unreconciled retrieval counts in the screening series only. Check both products within 24 hours on either side under the remaining expansion budget. Store the new request list, its triggers and any deferred coverage separately. Reuse original assignments and preserve the anomaly for independent replay. A partial grid can invalidate whole-disk comparisons without explaining which processing step produced it.

## Revised Checks and Prior Snapshots

The rainfall readers now unpack values at the source scale precision before testing strict thresholds. For a float32 scale of 0.1, code 10 is exactly 1 mm/h and is excluded from the above-one population. Earlier reports could overstate above-one counts and map detections. Regenerate those comparisons before citing them. Radar screening and case evaluation now check the MRMS field identifiers and valid time against each requested hour.

The original study at `37ec194` uses an earlier policy. Its exported ZIP remains self-contained. Follow its bundled replay instructions to reproduce the historical calculations. Use that revision for a full ledger check. The current `status` command reports `stale_selection` when the frozen follow-up uses another policy. The runner stops before new downloads in that case. Preserve the original study and use a fresh research archive for a revised run, subject to the same resource limits.

Rejected catalog responses are discarded for retry. Their transfer charges remain recorded. Rechecking evicted quality inputs may require public downloads with the original hashes. The local report pointer moves only after the candidate snapshot passes the ledger, table and replay checks. A failed or empty candidate leaves the previous report available.
