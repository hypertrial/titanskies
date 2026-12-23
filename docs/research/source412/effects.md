# Conditional Effects on Station Statistics

## Scenario

We used the [56-hour snapshot](five.md) to ask how much sample statistics could move if a matched positional value were replaced by the named station's primary value. This is a sensitivity test. A match does not establish that the alternative is correct.

The December 21 comparison retained 1,981 eligible publication rows. The screen required either a code-9 wind-pair match or a complete shifted primary temperature and wind match. A field changes only if it matches the prediction and a different named primary is available. Competing versions with inconsistent vectors are excluded. Ineligible observations are held fixed. This selection favors agreement with the positional model.

| Field | Changed values | Station-days with substitutions | Changed daily minima | Changed daily maxima | Changed monthly sample means |
|---|---:|---:|---:|---:|---:|
| Temperature | 1,436 | 386 | 210 | 166 | 270 of 271 |
| Wind speed | 1,879 | 416 | 199 | 194 | 262 of 263 |
| Station pressure | 1,172 | 352 | 195 | 180 | 251 of 251 |
| Wind direction | 1,854 | 413 | — | — | — |

The table compares the all-substitutions scenario with the published subset. Minima and maxima overlap. Direction is circular, so we suppress scalar summaries. A station-day can have few samples. Among the five temperature days with 24 retained values, two minima and no maxima changed. These observations alone cannot establish complete hourly coverage.

## Bounds and coverage

We group eligible FM94_1 records by station and UTC date or calendar month. Both quality and measurement flags must be blank. We require numeric WMO IDs, minute timestamps and values with at most three decimal places. We retain integer thousandths, sample counts and sums. A duplicate station-minute suppresses summary statistics for its window. December coverage ends before month end.

For a fixed field and fixed coverage, take the lower and upper of the two supplied values at each eligible row. Sum each sequence and divide by the fixed count for exact mean bounds. Take the minimum or maximum of each sequence for the corresponding extreme bounds. These functions are monotone in each component. The bounds are sharp if each row can independently take either value. They are conservative outer bounds for any narrower joint model using those values. Endpoints for different fields need not be attainable together. The unchanged series is allowed, so the data establish no necessary nonzero impact.

The comparison cannot bound unknown observations or certify changes in downstream products. Historical rankings require a complete reference series with known inclusion rules. Product attribution requires verified data lineage, local time conventions and processing rules. The [existing downstream analysis](trace.md) provides separate historical scenarios.

## Replay

Run from the repository root with the archived release partitions and a fresh destination. The replay verifies each edited publication row against its key and value. The tests compare the computed endpoints to exhaustive binary assignments.

```sh
.venv/bin/python -m research.station.sigma_effects "$S/results/cases.csv" "$RELEASES" "$O/effects"
.venv/bin/python -m pytest -q tests/research/test_sigma_effects.py
```
