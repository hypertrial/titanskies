# Do these records exaggerate heavy rain?

**Retrospective analysis · 21 December 2026 · Not peer reviewed**

Some published totals are dramatically too high relative to the available station observations. Other totals are lower. The strongest evidence concerns particular stations and the order of the values inside weather reports. The evidence cannot establish how many real storms worldwide were invented or missed.

## What the station comparisons say

At 50 mm, about two inches of rain, the daily file crossed the threshold 356 times, compared with 76 using the corresponding local hourly readings in the archive. They agreed on only 13 of those heavy days. Both were below the threshold on another 21,210 days.

| Daily threshold | Published only | Archive only | Both | Neither | Net per 1,000 |
|---|---:|---:|---:|---:|---:|
| 25 mm | 726 | 272 | 79 | 20,552 | +20.99 |
| **50 mm** | **343** | **63** | **13** | **21,210** | **+12.95** |
| 100 mm | 144 | 7 | 1 | 21,477 | +6.33 |
| 200 mm | 53 | 0 | 0 | 21,576 | +2.45 |

The unit is one station on one date. A storm can affect many stations. Each row uses the same 21,629 complete pairs, with amounts compared before rounding. A second analyst independently reconstructed every pair with the earlier results withheld. The same archived measurements and daily product limit the independence of that test.

**Why this can’t be generalized.** Only 2.68% of 807,679 station-days with nominal source 412 rainfall had all the required hours on both sides. Of the retained days, 20,593 came from April through July. There were just 14 in November. No Japanese or Chinese day qualified, including the best-known examples. Half of the published-only crossings came from Latvia, and 61 of the 63 archive-only crossings came from Brazil. Reweighting and dropping individual countries preserves a positive estimate, but resampling whole geographic codes and weeks gives a 95% sensitivity range from −0.53 to +44.20 per 1,000. It includes zero.

## A specific release change for NOAA to investigate

Comparing the July 19 and 20 releases uncovered **285 suspect readings at 28 stations** that remained in the December file. On July 19, 281 of the fields were blank. Four timestamps were missing and could simply have arrived later. For example, an Australian station gained 170 mm for April 14 at 23 UTC while the same report gave zero for its 24-hour total. This narrows the search to a specific backfill. The comparison used 1,404 shared station files from two partial archives, so it cannot date the worldwide onset.

## How one location can receive another’s rain

One report may contain many stations, each with several amounts covering different periods. A sequence of output stations often takes successive amounts from that list. A sum of overlapping six-hour readings can count rain more than once. The result can also be too small if the other location was drier.

* **Osaka.** The September monthly product says 1,328 mm. Japan’s national observations total 244 mm in the local month and in two UTC windows. The published 329 mm maximum on September 27 compares with 19 mm locally. The four positive amounts match overlapping six-hour figures from Kagoshima. The discrepancy changes the apparent ranking among the 34 populated Septembers from first to fifth if only this value is replaced. This is a sensitivity calculation.
* **Latvia.** On July 5, Daugavpils shows 847.2 mm versus 0.7 mm, while Zīlāni shows 4.2 mm versus 25.5 mm. The national records support those comparison values under two possible time conventions. Uncertainty about hour labels remains. At Ventspils the national gauge and airport have different identifiers.
* **Manaus.** On April 4, the published total was 9 mm versus 116 mm in the local hourly archive. Brazil’s national gauge total is unresolved. The satellite estimate of about 22 mm covers a much larger area. It cannot settle the station value.
* **Norfolk.** On November 6, 1,440 minute readings produced about 160 mm. All 288 five-minute reports agree after rounding. Independent radar estimated 117 mm at the station. The coarse satellite cell showed only 12.5 mm. This illustrates why satellite estimates alone cannot reject real storms. The only nominal source 412 amount there was zero. This case does not implicate that source in the daily discrepancy.

## What is established

The two screening rules identified 165,294 exact patterns at 1,400 stations in 50 geographic codes. They missed or excluded many other differences by design. Published daily sums and counts were reproduced for 39,677 of 40,442 days with such a pattern. Another official daily product contains the same value with source flag 2 on 229 of those days. The filters favour positive reports, so these numbers cannot measure the direction of all errors.

The mathematical proof identifies a unique five-position rule in a specified family for six observations. Across the wider archive, four Mexican amounts contradict that rule and five have no usable prediction. We have no authenticated production build or trace to isolate a coding error. A [subsequent verification experiment](../../docs/research/source412/forecast-verification.md) changed scores for archived forecasts. We have no evidence of an altered issued forecast, insurance decision, previously published study conclusion or global climate trend.
