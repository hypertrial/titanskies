# When the station order changes, which weather readings move?

**Retrospective report, 23 December 2026.** The strongest evidence is a repeatable, field-specific mismatch in GHCNh v1.1.0 records labelled Source 412, FM94_1. The published values often move with a station's position in a group. Other measurements on the very same row stay with the named station. We have no authenticated record of the precise input received by any particular processor. The evidence cannot identify the responsible system, line of code, or true physical conditions.

[Replay and proof scope](trace-replay.md) · [Local protocol](trace-protocol.md) · [Validation design](trace-validation.md) · [Draft request to NCEI](station-noaa.md)

## A case that can be checked from bytes

At Dourbes, Belgium (WMO 06455), at 18 UTC on 17 December 2026, the two public reports and the December 21 GHCNh release give the following readings. The station file is `GHCNh_BEM00006455_2026.psv`.

| Source | °C | Speed (m/s) | Station pressure (hPa) | Direction | Dew point (°C) | Sea-level pressure (hPa) | RH (%) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Belgian WIS2, 06455 | 8.45 | 3.5 | 980.9 | 154° | 7.92 | 1,009.3 | 97 |
| Belgian WIS2, 06438 | 6.25 | 2.0 | 1,009.3 | 108° | 5.56 | 1,010.0 | 95 |
| GHCNh under 06455 | 6.25 | 2.0 | 1,009.3 | 108° | 7.92 | 1,009.3 | 112 |

The 112% value carries measurement code D and quality code 3. Using the published 6.25 °C with the named station's dew point gives 112% after rounding. Neither input message reports that humidity. Pressure alone could be misleading here because the alternative station pressure equals the named sea-level pressure. Temperature, speed and direction make this a stronger comparison.

The Lean kernel checked both 399-byte messages under a fixed profile, the relevant bytes in the original published line, the roster positions and numerical controls. The station assignment and physical interpretation still depend on external evidence. The two WIS2 messages were disseminated individually. Their order in a NOAA input feed is unknown.

## Reconstructing the entire Belgian group

We grouped [Belgian WIS2 messages](https://wis2node.meteo.be/oapi/collections/messages/items?metadata_id=urn%3Awmo%3Amd%3Abe-rmib%3Ahourly-synop&limit=1000&f=json) by EBUM header and timestamp, then sorted by WMO number. We did this after seeing the first example. The comparison includes every one of 13 stations in 72 hours on December 17–19, including those with no published triple. One station, 06459, has no file under the expected ID or matching source ID in those three days. We retained its slot. We found 816 station lines for the remaining IDs.

The messages contain multiple entries for some measurements. Imagine listing each station's primary and secondary temperature in turn, retaining missing entries, then taking only the first 13 entries. Position one gets station one's primary temperature, position two gets its missing secondary temperature, position three gets station two's primary temperature, and so on. The first seven stations supply all the primary values that this rule can reach. The same operation with one entry per station preserves identity.

| Field or group | Published numeric | Exact predictions among numeric | Both absent | Predicted numeric but absent |
|---|---:|---:|---:|---:|
| Temperature, speed and station pressure jointly | 448 | 448 | 432 | 56 |
| Wind direction | 448 | 448 | 432 | 56 |
| Dew point, named station | 768 | 768 | 0 | 168 |
| Sea-level pressure, named station | 768 | 768 | 0 | 168 |
| Relative humidity, two-entry copy | 448 | 74 | 432 | 56 |
| Nominal precipitation, five entries | 228 | 228 | 540 | 168 |

All 448 triples uniquely identify a primary triple within their reconstructed group. **384 matched another station and 64 matched the named station.** For 313, all three numeric components differed from the named report. No extra tagged numeric triple appeared. Presence and value jointly agreed in 880/936 slots. Entire groups agreed in 64/72 hours. Seven predictions were missing in each of eight hours, December 17 at 03 UTC and December 19 at 01–03 and 20–23 UTC. Other reports, including FM12, can occupy a station line. Absence means no matching Source 412 FM94_1 field.

Across the 64 hours with at least one published triple, six of 5,187 affine indexing models fit the entire group. All reduce to the same half-rate progression. Their widths are 2, 4, 6, 8, 10 and 12 with steps 1 through 6 respectively and offset zero. This finite search assumes one primary followed by missing cells, no reset, and a fixed roster. The observed two-entry layout explains why the smallest model works. A later join on an expanded row number could produce identical outputs. The experiment cannot distinguish those implementations.

Rain provides a distinct check. The five periods occur in the order 1, 3, 6, 12 and 24 hours. Among the 228 amounts, 104 were positive, 133 matched the named one-hour value and 126 matched a two-entry model. The five-entry rule matched all 228. It picked a 24-hour amount from another station in 64 cases. All 64 were positive and differed from the named one-hour value. At 23 UTC on December 17, station 06439 carried 1.5 mm, matching 06414's 24-hour amount while 06439's one-hour amount was zero. This is evidence of numerical correspondence. The intended duration of the nominal publication field and handling of missing entries still need confirmation.

## Does changing the order change the match?

We found 288,078 one-hour comparisons with a single retained group per origin, bulletin family and time at each endpoint. Of these, 249,682 were stable, 4,924 reordered the same membership, 14,979 grew, 16,829 shrank and 1,664 replaced members at fixed size. Size changes can combine multiple operations.

A separate, more informative test paired groups with the same distinct station membership within each origin and bulletin family, allowing other groups with different membership at the same time. It required an unchanged odd target position and a changed predicted station. We compared the new candidate, the previous candidate **at the current hour**, and the named station. This avoids assuming that the weather stayed constant. We selected positions from inputs before joining outcomes. The design is retrospective.

| December 18 edition | Target transitions |
|---|---:|
| All order changes meeting the structural rule | 4,188 |
| Missing at least one required input measurement | 2,100 |
| No eligible publication pair among the remainder | 1,514 |
| Comparable at both hours | 574 |
| Matched the positional rule at both hours | 423 |
| Matched first hour, then named station | 21 |
| Matched first hour, then previous candidate | 0 |
| Matched first hour, then another outcome | 8 |
| Failed the first hour | 122 |

For example, at 10 UTC on April 4, French Guiana's group was 81408, 81405, 81415. At 11 UTC it was 81405, 81408, 81415. Station 81415 remained third. Its published triple changed from the second station's 10 UTC values to the new second station's 11 UTC values. At 11 UTC the new second station reported 25.20 °C, 1.1 m/s and 1,010.4 hPa. The previous second station reported 25.10 °C, 0.6 m/s and 1,010.9 hPa. Those alternatives were distinguishable.

Including first-hour failures, **447/574** current readings matched the new candidate, 75 the named station, five the previous candidate and 47 none of the three. Results varied sharply. The new candidate matched 194/195 for NTAA, 234/308 for NWBB and 19/22 for SOCA. All 49 comparisons in the other three bulletin families matched the named station. The later edition had 426/577 two-hour successes. The releases overlap.

A separate analysis of selected discrepancies used a unique exact alternative, one candidate identity within the original rounding tolerance and separation from local values. In 303,124 December 18 matches, 429 of 481 published/native station pairs had more than one candidate over time. Of 16,189 one-hour candidate changes, 352 were pure permutations, 587 insertions, 680 withdrawals and 14,570 mixed changes. This selected sample illustrates failures of fixed substitution. It cannot estimate success probabilities.

## Which fields follow the rule worldwide?

Each cell below counts a field in the December 18 release with a single numeric local comparison. The last column also requires a different station at the predicted position. A single-field match may be coincidental.

| Variable | Different from local | Also matched the two-entry prediction |
|---|---:|---:|
| Temperature | 1,031,791 | 401,621 |
| Wind speed | 1,166,671 | 367,969 |
| Wind direction | 1,158,841 | 369,837 |
| Station pressure | 948,628 | 417,617 |
| Sea-level pressure | 32,620 | 140 |
| Dew point | 74,815 | 30 |

The [original worldwide test](world-order.md) still fails on most selected Brazilian rows and all selected UK rows. Belgium offers a clue about grouping. Some public EBUM messages place 06447 with ISMD05 when GDAS carries it under ISMD01. Restoring that station to the corresponding group raised the triple match count from 22,588 to 24,401 of 24,624. It recovered 1,838 and lost 25. Merging all candidate headers reduced the count to 21,356. A fixed roster yielded 24,264. There were 223 residual failures in each December edition after the targeted change. This is exploratory model fitting.

## Humidity is a separate calculation

The raw humidity copy rule fails. Of four exploratory constant pairs, the best Belgian fit was the nearest whole percentage to

```text
100 × exp(17.67 × Td / (243.5 + Td) − 17.67 × T / (243.5 + T))
```

Here T and Td are published Celsius temperature and dew point. This reproduced 448/448, including 20 above 100%. The other pairs (17.625, 243.04), (17.27, 237.3) and (17.62, 243.12) reproduced 443, 438 and 438. No production formula is assumed.

Among 331,407 December 18 positional triple matches, 324,934 had aligned numeric humidity and dew point. The formula reproduced 324,925. In the same 324,925 the published dew point matched the named GDAS report. All **41,061** humidity values above 100% in this group carried D and quality code 3. The compiled Lean checker reproduced every one with integer bounds. For **40,794** the dew point lay above the published temperature and at or below the named temperature. In the other 267 the named reference already had dew point above temperature. In the December 21 edition the corresponding counts were 41,929 and 41,655.

An extreme example is AOM00066142 on November 5 at 09 UTC. The published −30.4 °C matched the triple at 66261, while the named temperature was 18.9 °C and its dew point 18.25 °C. Combining −30.4 and 18.25 reproduces the flagged **4,264%**. The extreme input temperature itself warrants review. These are stored, flagged values. We have no evidence they passed a particular user's quality filters.

## National comparisons and downstream statistics

We unpacked 22,265 of 22,273 public WIS2 notices collected from Belgium, Chile, India and Uruguay. Eight Indian messages used unsupported profiles. In the December 21 release's selected disagreements for December 17–19, all 305 available named Belgian triples, 211 Chilean triples and 34 Antarctic triples agreed with GDAS. None matched the conflicting publication. Both named and candidate correspondences held in 287 Belgian and 52 Chilean cases. These feeds may share sensors and upstream processing. Other areas lacked sufficient matched notices.

We revisited all 3,365 Latvian cases lacking simultaneous national corroboration. In 3,360 cases only wind differed on one or both sides. In 3,361 the larger absolute wind discrepancy was 0.1 m/s. Five cases involved temperature and one of those also involved pressure. We preserved all residuals. The four Estonian failures have missing predicted inputs. Sixteen of Mexico's 17 failures differ only in temperature and cluster in one hour. No extra tolerance was applied.

Three dated LCD files reproduced 14,578 of 14,991 selected published triples at the assumed standard-time offsets. There were 411 absent rows and two other failures. Among 4,204 complete UTC station-days worldwide containing at least one positional match, 3,723 reproduced all three archived SSOD means within strict half-tenth intervals. In a separate download for the three stations 257 of 282 days agreed. NOAA documents the [SSOD product](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly/synoptic-summary-of-the-day).

Substituting the named GDAS values only at matching hours changed the temperature mean by at least 1 °C in 1,333 of the 3,723 reproduced days. The largest absolute change was 10.079 °C at BRM00086736 on May 11. The evidence includes per-variable lower and upper sums over every subset of these substitutions. This sensitivity analysis assumes two choices per flagged hour. It does not establish a corrected temperature, exact production lineage, or operational harm.

The preserved Faro example again summed 14 overlapping 12-hour amounts to 864.6 mm. Daily amounts reproduced the monthly totals and maxima for Osaka (1,328.0 and 329.0 mm), Ji’an (236.8 and 66.7 mm) and San Pedro (340.8 and 112.0 mm). Each total ranks first among available same-month values, with 34, 66 and four records respectively. Ji’an had just 25 nonnegative daily values. The annual and third-party chains remain unresolved.

## What would change the conclusion?

A different input version, roster, correction or unit convention could explain individual cases. A verified receipt linked to an upstream message already containing the published assignment would move the investigation upstream. A correct received message followed by a conflicting decoded or merged record would instead locate a narrower boundary. [NCEP describes duplicate handling and quality control](https://www.emc.ncep.noaa.gov/emc/pages/infrastructure/obs-data-processing.php) on the comparison path. [GHCNh combines multiple sources](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly). Neither source establishes which exact bytes fed these station rows.

This work rejects a universal positional rule and a single permanent station substitution as complete explanations under the tested grouping. Field-specific expansion remains a strong reproducible explanation for a subset. Prospective validation, independent blinded replication, human review and processing-boundary evidence remain open.
