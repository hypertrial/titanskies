# Which Observations Distinguish the Indexing Rules?

**Counting the actual number of occurrences in each subset predicts the published numeric fields in all 105 distinguishing single-frame cases.** A fixed two-occurrence rule fails on all 105. The two rules made identical predictions throughout the original 104-pair correction experiment. That experiment alone cannot distinguish them.

This exploratory analysis uses the [frozen December census](falsification-results.md), both overlapping annual GHCNh releases and the [paired reconstruction](precedence.md). It distinguishes value attribution, bulletin selection, missingness and the final published source. Even a perfect replay under a chosen rule cannot identify the responsible production stage.

## Variable Occurrence Counts

For a target at zero-based index i, flatten all the actual occurrences in transmitted order and take element i. The rival takes occurrence i modulo two in subset floor(i/2), predicting four missing fields if the slot is absent. Both use the same reported precision. Filtering was based on frame identities, provenance and input disagreement. The published fields were already known before this analysis. The replay scores both rules on each disagreement. Its Lean certificate accepts either winner, a tie or a joint failure after checking both routes.

Of 5,012 station-minutes in the December 21 census, 72 had ambiguous addresses or times and 15 had unresolved metadata or no usable numeric fields. Of 4,925 retained, 3,413 had a single retained frame. The two predictions agreed on 3,308 and differed on 105 across 45 frames, 15 station IDs and 23 observation times. This extends an [earlier complete-triple comparison](falsification-results.md) to all available quartet components.

| Test on the 105 | Actual widths | Fixed two |
|---|---:|---:|
| Match every published numeric Source 412 field | 105 | 0 |
| Also reproduce explicit blanks | 99 | 0 |

For 55 cases the fixed rule conflicts with at least one numeric value. In the other 50 it supplies no number for at least one reported field. Five fields attributed to Source 413 across the sample are outside both comparisons. The 22 distinguishing station-minutes from the December 18 edition all recur in the later sample. Do not count them as independent replications.

At station 61968 on December 18 at 01 UTC, the published quartet is 28.6 °C, 4.0 m/s, 70° and 1010.8 hPa. The actual-width rule reproduces it. The fixed rule gives 15.1 °C, 16.4 m/s, 280° and 990.9 hPa. The 105 cases come from ISNG20 NWBB (44), ISNS20 FMEE (30), ISMG01 NWBB (19) and ISIG01 NWBB (12).

**Six cases fail the unscreened blank test.** All six select a secondary code-9 occurrence. The published wind fields match, while temperature and pressure are blank. Applying ordinary measurement conversion to the supplied statistical codes would yield temperatures between −273.15 and −272.65 °C and pressure zero. These are hypothetical decoder outputs. They are neither physical temperatures nor published values. A suppression rule would need independent evidence. The remaining 99 include 82 primary and 17 secondary selections.

## Testing a Lower Cutoff for Published Values

Across the full single-frame panel, a simple screen explains all 598 discrepancies confined to blanks. All 598 select code 9. They span 342 frames and 73 station IDs. We computed the midpoint of the gap between the largest predicted-but-blank and smallest predicted-and-present values in the December 18 panel. We retained temperature at or above −137.775 °C and pressure at or above 422.0 hPa. These are illustrative separators in a large gap. The model was developed after inspecting the later release. The added keys are a retrospective transfer check with shared stations and bulletin families.

| Single-frame panel | Eligible | Unscreened exact | Screened exact | Numeric failures |
|---|---:|---:|---:|---:|
| December 18 | 831 | 670 | 815 | 16 |
| Additional December 21 keys | 2,582 | 2,119 | 2,572 | 10 |
| December 21 total | 3,413 | 2,789 | 3,387 | 26 |

The replay checks that all 831 earlier records recur unchanged, including the frame, predicted quartet and published field classifications. Missing, changed or repeated keys invalidate this nested-panel comparison. Exact agreement requires all published 412 values and all explicit blanks, leaving verified alternate sources unconstrained. No previous fit is lost. All six residuals among the 105 distinguishing cases pass after screening. The 26 remaining failures span nine frames, with 24 keys at five Brazilian stations and one each at 45007 and 85743. A missing prediction for a published number counts as a numeric failure.

| December 21 field | Blank | Numeric | Largest prediction at blank | Smallest prediction at numeric |
|---|---:|---:|---:|---:|
| Temperature | 365 | 2,192 | −272.45 °C | −2.80 °C |
| Station pressure | 581 | 2,597 | 0.2 hPa | 592 hPa |

For this table we require a prediction and either a blank or a numeric 412 publication. The Lean proof characterizes every fitting lower cutoff in integer thousandths. Each cutoff must exceed the fourth column and may equal the fifth. The kernel also checks batches of full quartets against the chosen thresholds in each panel, including code-9 status for every gained fit. Python supplies the rows, totals the batches and checks overlap.

All 946 suppressed predictions at comparable fields occur at code 9. The screen also removes 17 temperature predictions at alternate-source fields, which are excluded from the comparison. Yet 216 other comparable code-9 temperature predictions agree exactly with numeric publications from 0 to 0.15 °C. Dropping every code-9 temperature fails. Range screening, field-specific processing and upstream omissions can be observationally indistinguishable here. These observations identify neither operational thresholds nor a responsible production stage. A useful independent test would target predictions inside the gaps and preserve alternative bulletin versions.

### Limits of Broader Reconstruction

Using the unscreened model, we also grouped all eligible keys by their exact set of retained frame digests. For each set we enumerated all nonempty ordered subsets without repetition and took the first available value per field. Each order must serve all keys in its group. The number of orders is 1, 4 or 64 for one, two or four frames. Overlapping but unequal frame sets can receive different orders. This is a retrospective upper bound within that model, not a single ordering of the whole archive.

| Frames | Keys | Groups | Numeric fits using actual widths | Fits also including blanks |
|---:|---:|---:|---:|---:|
| 1 | 3,413 | 1,156 | 1,147 | 805 |
| 2 | 1,417 | 140 | 132 | 132 |
| 4 | 95 | 13 | 13 | 13 |

In particular, nine single-frame and eight two-frame groups fail even the numeric test. Missing versions or transformations remain possible. The 105-case comparison cannot be extrapolated to all outputs.

## A Missing Correction Recovered After Locking the Forecast

At 20:22:33.804 UTC on December 23, a timestamp authority signed the [roster prediction](roster-prediction.md) commitment. At 21:20:14.648 UTC the local collector recorded the December 16 14 UTC container. It holds the anticipated 13 UTC correction, ISAI01 SBBR 161300 CCC. Both decoders agree on the entire 11-station order, with two occurrences per station. All six predicted primary quartets agree with that bulletin, including missing fields.

**Station 86971 is 11th. Its published values equal the primary of station 81812 in position six.** The recovered primary for 86971 itself differs in all four fields.

| December 16 at 13 UTC | Temperature | Wind speed | Direction | Station pressure |
|---|---:|---:|---:|---:|
| GHCNh 86971 and BUFR 81812 | 27.5 °C | 0.5 m/s | 147° | 1008.6 hPa |
| BUFR 86971 | 27.1 °C | 2.8 m/s | 160° | 1013.1 hPa |

Five of the six predicted targets have joined rows in both editions. The predicted values agree on all 17 numeric fields and three blanks per edition. Four targets differ from their named primary. The first target, 86649, is a tie. Station 81937 has no joined row and receives no output credit. The five matches provide an observed alternative for five of the 26 frozen single-frame failures. Keep the frozen counts unchanged. Adding the correction changes frame eligibility, and the five cases share one correction.

The Lean kernel checks 11 station identifiers, six positional calculations and primary quartets, and the four unequal named alternatives from supplied bit slices. Python verifies the frame and container hashes, joins, selections and decoder agreement. The [receipt verification](precedence.md) passed against the retained CA. The lock predates local recovery. GHCNh outcomes and related GDAS records were already available. This is a successful prediction of missing bulletin structure with known outputs. It cannot establish when the historical bulletin first became available, which version NOAA ingested or where an error occurred.

## Four Rules for Bulletin Corrections

The primary paired population contains 1,186 station-minutes grouped into 104 distinct original/correction pairs. Another 3,548 keys did not have two frames and 278 failed the header pairing test. Of 4,744 fields, the original publication rows contain 4,450 numeric Source 412 values, 279 wholly blank fields and 15 unflagged Source 413 FM15 values. We require exact equality for the numeric fields and exact missingness for blanks. We leave the 15 independently identified alternate-source values unconstrained. If those values must also be reproduced by the 412 predictions, only 99 pairs fit.

| Only compatible rule | Pairs |
|---|---:|
| Original alone | 5 |
| Correction alone | 6 |
| Original first, fill blanks from correction | 3 |
| Correction first, fill blanks from original | 21 |
| Multiple compatible rules | 69 |

Every pair has at least one compatible rule. Only 35 have a unique rule. The Lean proof shows that any subset of these four rules covering the sample must contain all four. This is conditional on the supplied profiles and field labels. It does not imply four branches in production software. Permitting the same freedom with the named primary fits nine pairs, donor primary 83, sorted station order 54 and fixed two 104.

The best constant rule (correction first with fallback) fits 89/104. Choosing the most successful earlier rule in the same family and suffix fits 83/104. The latter uses only strictly earlier observation timestamps and breaks ties in the order correction with fill, original with fill, correction, original. Ten first encounters have no prior example. The replay uses exposed outcomes and ignores actual publication lag. A lookup by family, suffix, both sizes and available delay still misses at least seven pairs. Adding the timestamp and suffix can identify individual pairs and provides no evidence of transfer.

At 05 and 07 UTC on December 19, ISAI01 SBBR CCC pairs share sizes 424 and 10, a 66-minute receipt proxy and identical positions, donor addresses, occurrences and input availability masks for all four compared stations. The first requires original first with fill. The second requires correction first with fill. The generated examples rule out any deterministic choice based solely on these supplied features. They do not constrain policies using the full unobserved roster, measurement values, other bulletins or absolute clock time.

The [timing analysis](timing.md) proves that no deterministic function of GDAS elapsed minutes alone can exceed 28/32 informative numeric pairs. A separate fitted deadline per observation timestamp covers all 32. That extra flexibility supplies no independent evidence for a real deadline.

## Published Source Selection

We verified both original tarball hashes, read 12,581 station files per edition and counted the presence of source codes across temperature, wind speed, wind direction and station pressure for November and December rows available in each release. Each row contributes once. Other codes may also be present. The counts measure publication patterns and do not establish which candidate inputs were available.

| Edition | Annual rows read | November–December rows | 412 without 413 | 413 without 412 | Both | Neither |
|---|---:|---:|---:|---:|---:|---:|
| Dec 18 | 202,167,985 | 20,552,397 | 2,449,508 | 7,047,721 | 278,442 | 10,776,726 |
| Dec 21 | 203,093,335 | 21,477,747 | 2,651,167 | 7,522,740 | 300,671 | 11,003,169 |

All 982 and 5,012 census keys joined their original release, file ordinal and physical line, with station and time checks. The joined rows matched the separately reconstructed projection byte for byte. Of the 33 fields left unavailable in the [earlier numeric comparison](precedence.md) despite a nonempty prediction, 18 are wholly blank and 15 have Source 413 values.

Among 300,671 mixed rows in the later release across 1,023 station files, 264,474 use 413 for temperature and both wind fields with 412 for pressure. That common combination by itself is not evidence of an error. At BRI0000SBME the two editions agree on all four fields and metadata at all 1,019 common timestamps. The later edition adds 72 rows. The five paired observations with alternate sources use ICAO-SBME for the first three fields and WMO-86891 for pressure.

| Dec 19 UTC | CCA positional donor | Published and donor pressure (hPa) | Named CCA pressure (hPa) |
|---|---:|---:|---:|
| 13 | 81996 | 987.7 | 1007.5 |
| 16 | 81829 | 978.6 | 1005.8 |
| 17 | 81996 | 984.6 | 1005.2 |
| 18 | 81996 | 984.5 | 1004.8 |
| 19 | 86619 | 1002.5 | 1004.3 |

The named original pressure was missing each time. These results distinguish the CCA candidates without relying on pressure plausibility. We have no evidence establishing the internal priority between competing reports, whether a discarded 412 temperature was ever produced or which copy NOAA received.

## Verification and Remaining Work

The Lean kernel checks numerical and blank compatibility for each supplied pair in both releases, five pressure comparisons, the timing bound, and mixed-width routing on supplied packed measurement slices. The mixed-width proof calculates both addresses from the supplied occurrence lists. The Python readers supply framing, widths, slice positions, descriptor interpretation, identity linkage, source labels, group membership and forecast eligibility. File hashes protect replay integrity under the original trust assumptions. No proof authenticates NOAA processing history, the completeness of the captured feed or physical station identity.

The [historical reconciliation](history-recovery.md) initially found 70 pending windows for 37 older challenges. At the December 23 21:20 UTC snapshot, the first of three December challenges had an exact raw match. The 15:00 and 17:00 cases were open. The [pooled pilot](pilot-design.md) now includes two informative header families. It remains outcome-blind, underpowered and descriptive.

## Reproduction

Run from the repository root after `uv sync --frozen --all-extras` and Lean setup. Use the pinned archives and frozen reconstruction used in [the earlier study](precedence.md). Keep generated outputs outside the repository. The archive scans read both annual releases. For historical and live pilot commands use the linked runbooks above.

```sh
set -eu
D=../titanskies-data
W=$D/sigma412/world
R=$W/falsify/review.atrYVw
S=$W/five.56kKAH
P=.venv/bin/python
T=$(mktemp -d "$W/decisions.XXXXXX")
make lean-test
for ed in 18 21; do
  "$P" -m research.station.decision_sources "$D" "$R/census" "$ed" "$T/$ed"
  "$P" -m research.station.decision_rules "$R/census" "$W/next/policy1" "$T/$ed" "$ed" "$T/rules$ed"
  "$P" -m research.station.decision_rivals "$R/census" "$T/$ed" "$ed" "$T/rivals$ed" "$S"
done
"$P" -m research.station.decision_limits "$R/census" "$T" "$T/screen"
"$P" -m research.station.decision_overlap "$D" "$T/station"
"$P" -m research.station.decision_overlap pressure "$R/census" "$S" "$T/21" "$T/pressure"
"$P" -m research.station.decision_timing "$W/next/policy1/21.json" "$T/timing"
# This supplemental proof also requires the newly recovered 2026121614.bufr.
"$P" -m research.station.decision_recovered "$W" "$R" "$W/next/locked/predictions.json" "$T" "$T/Recovered.lean"
for name in Recovered rules18/Cases rules21/Cases rivals18/Rivals rivals21/Rivals pressure/Pressure timing/Delay screen/Limits; do
  file=$(realpath "$T/$name.lean")
  (cd lean && lake env lean "$file")
done
```
