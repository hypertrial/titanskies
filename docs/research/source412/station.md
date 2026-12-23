# A positional mismatch in hourly weather data from Latvia

## Abstract

A simple rule reproduced temperature, wind speed and station pressure in all 54,690 selected Latvian rows from the December 18, 2026 GHCNh release. At one-based position 2k−1, the three measurements matched report k in the retained sequence. Sea-level pressure stayed with the named station in all 54,690 rows. The pattern supports a field-specific attribution problem. We cannot yet locate it in a particular production system.

## An example that can be checked from bytes

At 00 UTC on July 1 the GHCNh row for Daugavpils identifies WMO 26544 for each field. In the archived sequence Daugavpils was fifth and Alūksne was third.

| Source | °C | m/s | Station hPa | Sea-level hPa |
|---|---:|---:|---:|---:|
| GHCNh Daugavpils | 15.0 | 1.9 | 996.6 | 1020.5 |
| BUFR Daugavpils | 12.4 | 0.4 | 1008.7 | 1020.5 |
| BUFR Alūksne | 15.0 | 1.9 | 996.6 | 1020.2 |

The national archive reports the same respective triples as BUFR. A whole-row swap would also have changed sea-level pressure in this example. Rounding at 0.1 cannot bridge any of the three differences. The [witness generator](../../../research/station/kernel.py) embeds the selected row and two subset byte arrays in a local Lean file. The kernel checks the source labels, time, values, correspondence and differences with ordinary reduction. The bytes are inputs. File selection and descriptor offsets remain assumptions.

## Cohorts and methods

We revisited [NOAA GHCNh](https://www.ncei.noaa.gov/metadata/geoportal/rest/metadata/item/gov.noaa.ncdc%3AC01688/html) v1.1.0 and [archived GDAS surface observations](https://gdex.ucar.edu/datasets/d461000/). The [source dictionary](https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/doc/ghcnh-source-list.pdf) links 412 to NCEI decoding. It does not identify a GDAS cycle as the production input. We used FM94_1, separate source IDs per field, matching timestamps, blank flags, exactly one local reference and a ten-minute local wind. Three exact differences define selection. Repeated releases share observations.

| December edition | Fields | Eligible triples | Three differences | Unique exact alternative report | Still separated and unique within tolerance |
|---|---:|---:|---:|---:|---:|
| 18 | 49,247,689 | 9,839,035 | 708,786 | 684,069 | 632,381 |
| 21 | 49,790,511 | 9,943,129 | 716,724 | 691,528 | 639,335 |

The final column requires every local difference to exceed 0.1 in its published unit and the exact alternative to remain the only alternative ID compatible within ±0.1 on each field. This tests two rounding errors up to 0.05 each. Alternative reports may have different wind periods. This sensitivity analysis cannot settle every sensor, timing or correction policy. Candidates cover complete numeric observations with usable IDs and times in the retained NC000101 data. A unique ID can describe multiple reports or a site that changed over time.

We counted 45,075,542 NCEP subsets, including 8,347,896 missing a required ID or time component. The remaining 36,727,646 matched the independent TitanSkies projection as daily multisets of ID, time and the three values. A missing September 1 cycle limits coverage. The April 5, 9 and 13 full releases and 14 selected earlier-year files contained zero 412 fields in these three variables. We separately counted complete members of 138 partial releases, including larger July 19 and 20 slices. They contain 8,709,985 field occurrences across overlapping releases. Their incomplete coverage precludes a full vintage replay.

## Testing the positional explanation

The rule was discovered after examining Latvia. In each of 6,253 groups beginning with 26422, we retained 26 consecutive NCEP subsets, including missing values. A separate raw scan extracted 162,578 subsets. The Lean program checked ID, timestamp, temperature, wind and both pressures against the NCEP output for each. A second check used original station-file lines and the ordered triples. The pattern reproduced all 54,690 selected rows across 12 station IDs and 4,828 timestamps, and all 55,257 selected rows in the later edition. The rule describes retained report order. A GDAS message may contain several groups.

The broader 26-position check found a sharp difference between positions. Of 81,289 even slots, 57,492 had published FM94_1 Source 412 temperatures, including 57,479 with absolute value below 1 °C. None had matching-source station pressure available. Of 81,289 odd slots, 62,284 had station pressure and 62,269 matched all three predicted measurements. These counts use per-variable maxima in the broader projection and need separate validation before interpreting the even-slot values. The earlier triple screen systematically excludes those even slots.

Sea-level pressure provides a control. It matched the named report in every selected row. In only 1,283 of the 54,690 did it also match the predicted alternative. This argues against wholesale ID swaps. A simple constant offset also fails because the implied lag varies by position. The archive alone cannot distinguish a decoder expanding repeated measurements from a later indexing or merge error.

## National corroboration

We collected 511,450 values for TDRY, WNS10 and PRSS from [Latvia’s public meteorological archive](https://data.gov.lv/dati/dataset/hidrometeorologiskie-noverojumi) over March 29 through December 21, using 39 requests. We used dated national WMO mappings and compared matching clock labels. Both national triples were available for all selected Latvian rows. The same sensors or communications feeds could underlie the two archives.

| December edition | Named station matches BUFR | Named station matches GHCNh | Predicted station matches GHCNh | Both correspondences hold |
|---|---:|---:|---:|---:|
| 18 | 52,988 | 0 | 52,945 | 51,325 |
| 21 | 53,526 | 0 | 53,490 | 51,841 |

The separate SQL analysis required a unique exact alternative report anywhere in the minute. It yielded 51,287 double matches among 54,651 unique cases in the first edition. On shifting national times by ±1, ±2 or ±3 hours, zero double matches remained at each shift. The 38 additional double matches in the positional analysis come from admitting tied reports. The analyses share data. The national discrepancies left over need individual review.

## Pressure sensitivity and counterevidence

For a conditional diagnostic assume a sea-level reference at most 1080 hPa and an average pressure decrease of at least 0.06 hPa per metre to the barometer. Among 49,908 selected global cases with reported barometer height at least 1,400 m, 22,261 published values exceeded that envelope even after subtracting 0.05 hPa. One local BUFR value also exceeded it, WMO 76220 on July 29 at 00 UTC. Treating every reference as correct would be unsafe. For the April example the catalog elevation is 1,487 m and BUFR ground height is 1,469 m. Both exceed 1,400 m. Lean proves the arithmetic conditional on the assumptions. We have no validated global atmospheric envelope or complete independent sensor histories.

## Evidence boundary

The [protocol](station-protocol.md) was frozen locally. The positional rule, national comparison and numerical pressure thresholds are exploratory. We have no blinded independent replication or untouched validation cohort. Revisions, common inputs, repeated stations and bulletin dependence rule out treating the counts as independent trials. No network-wide error rate or production cause is established. Formal results concern supplied observations, the pinned profile and selected bytes. See [replay and proof limits](station-replay.md).
