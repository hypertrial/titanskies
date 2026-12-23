# What could explain the other rainfall discrepancies?

The original ledger contained 432,797 numerical discrepancies. Removing the 52,253 with a known ordering signature leaves 370,090 nominal and 10,454 daily fields. We replayed every one. Nominal means a field label. We used one hour for comparison, an assumption that may fail at individual stations.

## Alternative mechanisms

The positive nominal subset has 240,547 fields. Zero amounts are common and analyzed separately. Each row below is a separate screen, so counts overlap.

| Screen | Matches |
|---|---:|
| Two-position prediction from a different station | 64,941 |
| Five-position prediction from a different station | 24,731 |
| Both predictions | 8,834 |
| Equal to a different positive-duration amount at the same station and time | 14,121 |
| Equal to a reference at ±1, 3, 6 or 24 hours | 19,583 |
| Exact factor of ten with a positive reference | 1,203 |
| Within 0.1 mm of the comparison | 27,037 |

The first two screens use the [archived ordering model](../../../research_notes/source-412/APPENDIX.md) with weaker conditions than the original signatures. The union covers 80,838 fields (33.61%). Missing predictions cannot count as hits. This tests where familiar rules might extend. It does not establish a new cause. Of 9,492 positive daily discrepancies, 25 match another period and 1,213 match a shifted time.

## Controls and counterexamples

Within 3,958 station-month strata with both positive agreements and positive discrepancies, we compared 132,704 discrepancies with 21,378 agreements after dropping marked or flagged fields. Giving each comparable stratum equal weight, two-position matches were 13.84 percentage points higher and five-position matches 12.22 points higher among discrepancies. Each rule uses available predictions. Other-period and time-shift match rates were lower by 4.27 and 13.10 points. Rain persistence, available reports and selection can affect all rates. These descriptive differences cannot estimate population bias.

We selected a candidate station from [three other variables](weather.md) without using rainfall. Of 19,080 positive nominal discrepancies in this intersection, 141 matched the candidate's one-hour amount, 16,175 differed and 2,764 lacked a decisive comparison. Among 4,175 positive agreements, 40 matched that candidate. This argues against a simple transfer of all four measurements together. Shared zeros offer weak evidence.

The files mechanisms.parquet, mechanisms.csv, windows.csv, controls.csv and transfer.csv retain the comparisons. The study has no authenticated production order, exhaustive search over arbitrary combinations of mechanisms, or evidence that any particular software instruction caused the observed discrepancies.
