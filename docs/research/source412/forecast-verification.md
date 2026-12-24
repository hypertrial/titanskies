# How the Rainfall Reference Changes Forecast Verification in Osaka

[Published rainfall statistics](rainfall-impact.md) · [Lean checks and replay](forecast-proof.md) · [Downstream evidence](downstream-evidence.md)

Retrospective case study, December 24, 2026. The forecasts are fixed throughout. Only the observations used to score them change.

## Main Finding

In September 2026, NOAA SSODv2 reported 1,328 mm for Osaka, compared with 244 mm reconstructed from Japan Meteorological Agency (JMA) hourly observations. We scored archived forecasts from the Global Forecast System (GFS) and Integrated Forecasting System (IFS) twice on the same 30 days. With SSODv2, GFS had lower mean absolute error (MAE) by 1.194 mm/day. With JMA, IFS had lower MAE by 0.846 mm/day. Replacing only the contributions supported by a strict station-position test left GFS ahead. On September 6, that narrow substitution changed both forecasts from hits to false alarms at 50 mm. These are reproducible consequences for a new evaluation. The sample does not identify a generally better model or demonstrate an altered historical forecast, official score or decision.

## Design and Sources

We selected Osaka because its rainfall discrepancy was already known. We recorded the [pilot design and wider comparison](forecast-proof.md#study-order) locally before the respective analyses. We had checked some forecast samples for availability before specifying the extension. No independent registration timestamp exists. The positional intervention, particular event and resampling details are exploratory. There is no untouched holdout or prospectively powered test.

For each target date we used the preceding 00 UTC operational cycle of [NOAA GFS](https://registry.opendata.aws/noaa-gfs-bdp-pds/) and [ECMWF IFS](https://www.ecmwf.int/en/forecasts/datasets/open-data). We differenced cumulative surface precipitation at +48 and +24 hours on the same 0.25° grid. We checked origin, cycle, accumulation, forecast steps, grid, missingness and archive modification dates preceding verification. This supports pre-window availability without establishing receipt by a particular user. GFS kg/m² converts numerically to mm and IFS metres multiply by 1,000. Differences were rounded to 0.001 mm, ties to even. Quantization alone can move a two-model MAE gap by at most 0.001 mm/day. This bound excludes measurement and model error.

The closest cell to Osaka (WMO 47772) was 34.75° N, 135.50° E, about 7.6 km from the station. We paired the SSOD date label with JMA hours ending 01 through 24 UTC after converting Japan time, retaining dry days. We also shifted labels to 00–23. The SSOD nominal sum can include overlapping longer periods. Its physical support is uncertain. JMA is a national reference independent of this archive transformation, potentially based on the same underlying gauge. Neither point-to-grid mismatch nor instrument uncertainty disappears in the paired design. See [station evidence and source links](rainfall-impact.md).

## Results

Mean absolute error averages the absolute difference between forecast and reference. Our primary measure averages the within-day change in this loss from SSOD to JMA. RMSE is the square root of mean squared error. All errors below are in mm/day. Negative GFS minus IFS favors GFS.

| Osaka, 30 days | GFS MAE | IFS MAE | Difference | GFS RMSE | IFS RMSE |
|---|---:|---:|---:|---:|---:|
| SSOD | 41.852 | 43.046 | −1.194 | 85.384 | 85.264 |
| JMA 01–24 | 9.985 | 9.140 | +0.846 | 17.353 | 18.302 |
| JMA 00–23 | 10.019 | 9.340 | +0.679 | 17.489 | 18.490 |

MAE fell by 31.867 for GFS and 33.906 for IFS. The seven-day resampling ranges for the paired changes were [−52.725, −11.829] and [−54.715, −13.917]. **The direction of the ranking depends on the metric.** RMSE gives the opposite ordering to MAE under each primary reference. The sums of absolute errors were 1,255.562 and 1,291.380 mm under SSOD, then 299.562 and 274.190 mm under JMA.

| ≥50 mm | Hits | False alarms | Misses | Correct negatives | Detection | False alarm ratio | Critical success index |
|---|---:|---:|---:|---:|---:|---:|---:|
| GFS, SSOD | 1 | 0 | 7 | 22 | 1/8 | 0 | 1/8 |
| IFS, SSOD | 1 | 1 | 7 | 21 | 1/8 | 1/2 | 1/9 |
| GFS, JMA | 0 | 1 | 1 | 28 | 0 | 1 | 0 |
| IFS, JMA | 0 | 2 | 1 | 27 | 0 | 1 | 0 |

Detection divides hits by observed events, false alarm ratio divides false alarms by forecast events, and critical success divides hits by the union. We also evaluated 25 and 100 mm and left ratios undefined for zero denominators. Only one JMA day met 50 mm. A change in its classification has substantial leverage.

### How Much Is Traceable to Station Assignment?

We tested a [positional rule](trace.md) on all 560 September contributions. Within an RJTD group keyed by file, hour, bulletin and sequence, require one Osaka report at the timestamp. For its zero-based index i, read slot i mod 2 of report floor(i/2). Require that report to be Kagoshima (47827), at the same timestamp, reporting the published six-hour amount. The strict test additionally requires agreement with Kagoshima JMA, a numeric named Osaka six-hour value agreeing with Osaka JMA, and blank flags on the archived contribution. The station comparison contains 371 positional matches, 367 strict matches and 167 strict differences, including 81 published zeros. Equal amounts alone cannot identify donors.

On **September 6**, 12 of 20 reports passed the strict test. Those 12 sum to 75.5 mm and their named Osaka equivalents sum to zero. Leaving the eight others unchanged gives 115 − 75.5 = 39.5 mm. Forecasts of 66.250 and 76.653 mm cross 50 mm in both runs. Only the original reference reaches the threshold, so both hits become false alarms. Both full JMA windows were dry. The 39.5 mm is an intervention on overlapping terms, not an estimate of true daily rainfall. This event was identified after inspecting outcomes.

On September 27, changing just the four positive terms gives 8.5 instead of 329 mm. Including four additional strict zero entries gives 43.5 mm. Full JMA 01–24 gives 19 mm. Changing only those four positive terms leaves the monthly MAE gap at −0.825. Changing **all** strict matches for September gives 1,120.5 mm and a gap of −1.271. Restoring the original inputs restores the scores. Thus the full monthly reversal cannot be attributed to these identified station substitutions alone. The full comparison also changes accumulation periods and unmatched records.

### Stability and Scope

Deleting any one day retains the primary MAE ordering for both references. Under 00–23 the JMA sign can change when September 7 is omitted. We drew 10,000 paired circular block samples per length (3 and 7 days, seed 412), concatenating blocks and trimming to 30. Seven-day central 95% ranges for the gap were [−3.995, 1.247] and [−1.536, 3.913]. Both include zero. The [Open-Meteo Single Runs](https://open-meteo.com/en/docs/single-runs-api) processing of the same cycles preserves the two signs. Across 33 Japanese cases its values differ from raw fields by up to 12.625 mm for GFS and 0.182 for IFS. This is a processing sensitivity, not independent replication by additional models.

The three other paired checks are Shizuoka June 2 (SSOD 4,988 vs JMA 134), Tokyo September 3 (279 vs 0) and Osaka December 7 (200 vs 5). Their selection and unequal station coverage preclude a representative pooled estimate. December 7 was the only December Osaka day with both complete inputs available here.

Of 21,629 separately selected complete station-days across 28 station prefixes, 89 lacked the next midnight and 215 had a negative difference between cumulative forecast endpoints. We dropped both models together. The remaining 21,325 pairs span 506 stations and 162 dates between April 2 and December 15, including 8,615 Brazilian rows. Japan and China are absent. The comparator here is the hourly archive shifted to 01–24, **not an independent national reference**.

| Exploratory panel | n | SSOD MAE GFS / IFS | Hourly MAE GFS / IFS | Change in gap and resampling range |
|---|---:|---:|---:|---:|
| All | 21,325 | 5.054 / 5.187 | 2.144 / 2.179 | +0.098 [−0.145, 0.238] |
| Positional signature | 1,559 | 26.260 / 26.050 | 2.463 / 2.617 | −0.364 [−1.810, 0.163] |

The full panel keeps GFS ahead. The signature subset reverses in the opposite direction from Osaka. Latvia and Portugal supply 991 and 377 of those rows. In both panels, the model ordering under each reference survives omission of any single prefix. The size and direction of the change in the gap are more sensitive. Omitting Brazil changes the full-panel shift from +0.098 to −0.023 mm/day.

The wider analysis independently resamples prefixes and seven-day periods anchored on April 1 with replacement, multiplying their frequencies in 5,000 paired draws per panel (seed 412). Prefixes are imperfect geographic clusters. These descriptive ranges do not correct selection, storm dependence across boundaries or changes in model versions. All 10,159 numerically identical pairs give exactly unchanged scores. A separate trailing-total agreement test checks 00–23 only. This last test retained 4,806 cases.

Identical comparisons serve as numerical controls only. There was no matched cohort demonstrably outside the affected data path. In the wider sample the mean change in absolute error was −2.910 mm/day for GFS and −3.007 for IFS. Central 95% resampling ranges were [−7.322, −0.967] and [−7.251, −1.130] respectively. These estimates measure sensitivity to the archive comparison. They do not measure improvement against a known physical truth.

## Interpretation

The rank reversal is exact for the retained inputs and score definition. Its generalization is unresolved. The tighter September 6 example establishes that replacing a supported subset is sufficient to change an event score. We found no evidence that an agency historically scored these forecasts against these observations. A confirmatory study would need a separately timestamped design, independently validated gauges, matched clean stations, version strata, power calculations and unseen storm blocks across regions. No inference about a climate trend follows from this case study.
