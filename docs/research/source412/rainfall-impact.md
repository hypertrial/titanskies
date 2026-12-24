# What Changed in Published Rainfall Statistics?

**Osaka, September 2026.** NOAA reported six days with at least 100 mm of rain.
Japan Meteorological Agency (JMA) observations yield zero under every hourly
day boundary tested. Changing just four suspect contributions moves the
wettest day from September 27 to September 4. Substituting the entire JMA
month changes the September ranking from first to fifth.

This retrospective comparison, checked December 24, 2026, concerns selected
published statistics. A [new evaluation of archived forecasts](forecast-verification.md)
found a change in model ranking and two event classifications. The
[downstream investigation](downstream-evidence.md) found no evidence of
a changed issued forecast, historical agency score, warning, payment,
previously published study conclusion or climate trend.

[Osaka proof and replay](osaka-proof.md) · [Rainfall study](../../../research_notes/source-412/REPORT.md) · [Observation and release timeline](timeline.md)

## How the Discrepancy Can Arise

A multi-station BUFR bulletin can contain several precipitation amounts per
station. Taking the entry at the receiving station's position in a flattened
list of occurrences can select a different station and a different period.
Adding overlapping six-hour amounts can then count rain repeatedly. A drier
donor can also reduce a total. In Latvia on July 5, Daugavpils showed 847.2 mm
against a national comparison of 0.7 mm, while Zīlāni showed 4.2 against 25.5 mm.

The [field comparisons](trace.md) also show positional matches for temperature,
wind and station pressure while dew point can stay with the named station.
[Tests of competing rules](decisions.md) show why one fixed number of
occurrences cannot explain every bulletin. These are numerical reconstructions.
Identifying the production stage requires the actual received messages,
corrections, decoder build, pre-merge fields and publication decisions.
The [technical note](technical-note.md) remains an unsent draft. The status
of any production fix is unknown.

The earliest detected three-field matches have observation time April 1,
2026 at 15 UTC. The April 22 GHCNh v1.1.0 archive had no Source 412 fields.
The May 2 archive already contained matches for April observations. Neither
date establishes when processing changed. Inspect both `FM12` and `FM94_1`
in older releases and preserve each study's original filter for replication.

## What the Calculations Establish

| Osaka, September 2026 | Total (mm) | Largest day (mm) | Wettest date | Days ≥25.4 mm | September rank |
|---|---:|---:|---|---:|---:|
| NOAA monthly file, reproduced from SSODv2 | 1,328 | 329 | September 27 | 9 | 1 |
| Change four positive contributions on September 27 only | 1,007.5 | 305.5 | September 4 | 8 | 1 |
| JMA hourly amounts with hour labels 00–23 UTC | 244 | 52.5 | September 8 | 2 | 5 |
| JMA hourly amounts with hour labels 01–24 UTC | 244 | 52 | September 8 | 2 | 5 |

**Publication.** We checked the live [NOAA monthly station
file](https://www.ncei.noaa.gov/data/global-summary-of-the-month/access/JAM00047772.csv) and
[SSODv2
file](https://www.ncei.noaa.gov/oa/synoptic-summary-of-the-day/v2/access/by-year/2026/csv/SSOD_JAM00047772_2026.csv)
on December 24. They still showed the monthly numbers above and the 329 mm daily value
respectively. The proof uses the saved December snapshots. The 560 nominal amounts reproduce
all 30 daily sums. Python checks the report counts. The NOAA fields are PRCP, EMXP, DYXP and
DP1X. Rank is computed here as one plus the number of strictly larger observations among 33
earlier populated Septembers. Some have missing days. No official rank or correction is
implied.

**September 27.** At 16, 17, 19 and 20 UTC the positive amounts are 101.5, 101.5, 78.5 and
47.5 mm. Each matches the six-hour amount ending then at Kagoshima. We kept the same
endpoints, six-hour periods, overlaps and summation rule. Changing only the station used for
those four amounts gives 1, 0.5, 2 and 5 mm. Their sum of 8.5 mm is an artificial
intervention to isolate the effect of station choice. It is unsuitable as a daily gauge
total. Both complete UTC comparisons give 19 mm for September 27. The JMA civil day gives
5.5 mm. The four-report intervention changes the maximum and its date while leaving the
month ranked first. The full comparison changes both station assignment and accumulation
treatment. The gap cannot be attributed in full to a single defect.

**Time sensitivity.** The JMA data contain 744 hour-ending observations from September 1
through October 1 in Japan, UTC+9. Treat the no-rain symbol as zero. For offsets 0 through
24 start at that many hours from the first label and form 30 disjoint 24-hour sums. This
covers 24 clock times with one repeated on the next date. All 25 totals are 244 mm. The
highest daily sum is 59 mm. At most five days reach 25.4 mm, at most one reaches 50 mm and
none reaches 100 mm in any one partition. NOAA's 30 SSODv2 amounts yield nine, eight and six
respectively. The boundary test rules out this class of time shifts as a sufficient
explanation.

**December 7.** All four available contributions (103.5, 78, 13.5, 5 mm) equal the Kagoshima
six-hour sums at 05, 06, 16 and 19 UTC. The 200 mm SSODv2 value also appears in
[GHCN-Daily](https://www.ncei.noaa.gov/pub/data/ghcn/daily/all/JAM00047772.dly) as 2000
tenths, measurement H, blank quality flag, source 2. We confirmed both live values on
December 24. Keeping the same windows at Osaka gives 6 mm summed with overlap. The 24 Osaka
hours give 5 mm. Both fall below the study's 50 mm threshold. The same live GHCN-Daily file
lacked a September precipitation row. A historical September build is needed for complete
monthly lineage.

## Where the Publication Trail Ends

[NOAA derives SSODv2 from GHCNh](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly/synoptic-summary-of-the-day).
[Daily source 2](https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt)
identifies SSODv2. The [monthly specification](https://www.ncei.noaa.gov/pub/data/cdo/documentation/gsom-gsoy_documentation.pdf)
describes GHCN-Daily inputs and permits the most common source to represent
a mixed month. A flag alone cannot establish exclusive sourcing. The September
sums, maxima, dates and threshold counts agree across products, but the missing
daily records prevent reconstruction of the exact historical build. Obtain
the build-time daily snapshot, quality decisions and revision history from
NCEI. Agreement between related products provides evidence of propagation
without independently validating rainfall.

## How Representative Are These Examples?

At 50 mm the [paired study](../../../research_notes/source-412/APPENDIX.md)
found the following counts using 00–23 UTC report labels.

| Published SSODv2 | Reference ≥50 mm | Reference <50 mm |
|---|---:|---:|
| ≥50 mm | 13 | 343 |
| <50 mm | 63 | 21,210 |

The two saved analyses agree on all 21,629 station-date pairs and amounts.
The totals are 356 versus 76, a difference of 280 or 12.95 per 1,000.
The 343 and 63 count disagreements in opposite directions. Station-days can
share a storm, and equal time labels can cover different accumulation periods.

Only 2.68% of 807,679 candidate days qualified. No Japanese or Chinese day
qualified. Latvia contributed 170 of the 343 published-only crossings and
Brazil 61 of the 63 reference-only crossings. The geographic and weekly
resampling sensitivity range (−0.53 to +44.20 per 1,000 at 95%) includes
zero. These counts support no global estimate of bias or false storms.

## What External Users Have Seen

- [Wetterdienst's maintainers](https://github.com/earthobservations/wetterdienst/issues/3016)
  retained precipitation marked `source:412` and [tested Denver rows](https://github.com/earthobservations/wetterdienst/pull/3067).
  On April 2 at 11:53 UTC, Denver (72565) published 13 mm. In the archived
  KWBC ISNN04 group 633, zero-based position 22 selects position 11's first
  occurrence, Chicago O'Hare (72530) at 11:51, six hours and 13 mm.
  Denver's own one-hour amount was zero. This comparison concerns one report.
- [worldmet](https://openair-project.github.io/worldmet/reference/import_ghcn_hourly.html)
  omits codes by default. Use `append_codes = TRUE` and inspect raw records
  with `hourly = FALSE`. Preserve source, period and flags before summing.
  Compare analyses with suspect fields excluded and with independently
  supported replacements. Report lost coverage and never count missing as dry.
- A local replay of [Climate Explorer](https://climateexplorer.app/guides/ghcnh/)
  exported 275 as `precip_1h_mm` for Tokyo at 00 UTC on September 3 from
  [NOAA's station file](https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/access/by-year/2026/parquet/GHCNh_JAI0000RJTD_2026.parquet).
  This demonstrates software behavior. We have no evidence of a user download.

## What Would Establish Historical Use?

The [follow-up investigation](downstream-evidence.md) records the available
evidence and missing inputs for each route. These tests remain necessary
for attributing a historical consequence.

Recover the exact accepted inputs, code, configuration and archived output.
First reproduce the released result. Hold unrelated inputs fixed, change only
the supported observations and rerun screening and every dependent step.
Test removal and replacement separately, include unaffected controls and
restore the original inputs to recover the baseline. Report unchanged results
and unresolved cases. A formal check can establish that a specified rule
changes its answer. An actual decision also requires records of use, timing,
thresholds and overrides.

1. **CHIRPS.** The [Climate Hazards Center](https://climatehazardscenter.beehiiv.com/p/climate-hazards-center-july-2026-newsletter/)
   reported adding over 38,000 SSOD station records to its database.
   The [April 2026 rollout](https://wiki.chc.ucsb.edu/CHIRPS_Reality_Checks)
   covered blending screened SSOD reports into CHIRPS v3 Final in 11 countries.
   Confirm coverage for each country and month before testing station use.
   GHCN-Daily source preference cannot shield that direct route. Check June
   Shizuoka and September Osaka and Ji’an in Preliminary and Final separately.
   The [station lists and diagnostics](https://www.chc.ucsb.edu/data/chirps3/diagnostics)
   identify leads. Obtain the station crosswalk, alternate feeds, accepted
   amounts, exclusions and blend weights before attributing a changed cell.
2. **Forecast verification.** Freeze genuinely issued forecasts. Preregister
   stations, periods, controls and metrics before inspecting outcomes.
   Rescore against original and validated references. Compare absolute and
   squared errors, detection, false alarms, critical success index and model
   rankings. Account for shared stations and storms. A changed score says
   nothing by itself about changes to the issued forecast.
3. **Published studies.** Confirm observation dates, dataset vintage and
   survival through filtering. Reproduce the paper's tables and rerun its
   decision rule with supported substitutions. A 2026 publication can use
   only earlier observations. Distinguish a new experiment from a reversal
   of an existing conclusion.
4. **Forecasts, reanalyses and decisions.** Trace a particular cycle through
   input cutoff, assimilation and quality-control logs before requesting a
   paired model run. Shared upstream BUFR establishes neither use of the
   suspect archive nor immunity. For warnings or insurance, recover the
   issued record, applicable rules and evidence of reliance. A hypothetical
   crossing cannot establish a historical action.
