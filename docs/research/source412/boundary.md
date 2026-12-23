# Which Observations Cross the Source 412 Processing Boundary?

**23 December 2026 · Retrospective study and live pilot.** A positional transformation reproduces a subset of GHCNh v1.1.0 FM94_1 fields tagged 412. We can now observe repeated measurements and their order in public transmissions. We still lack the exact inputs received by NCEI, a record linking them to a build and intermediate station assignments. A later join on expanded records remains observationally equivalent to a decoder indexing error.

## A Direct Test of the Belgian Order

A second, overlapping subscription captured [ISND10 EBUM 231100](https://wis2.dwd.de/gts/ebum/A_ISND10EBUM231100_C_EDZW_20261223111000_99807078) at the DWD gateway on December 23. This is a 4,611-byte transmission with a 21-byte envelope and a single 13-subset BUFR message. The transmitted sequence was 06414, 06418, 06434, 06438, 06439, 06447, 06455, 06459, 06464, 06472, 06477, 06484, 06494. It matches the earlier reconstructed order exactly, including the forecast slot for 06459.

The national WIS2 query returned 20 notices. The 13 EBUM messages were 399 bytes each. The Lean kernel checked all 13 station IDs, primary and secondary triples under the pinned Belgian profile, and equality of **36,322 payload bits**. Each station contributes 2,794 bits. The individual six-bit padding is removed and the collective has six final padding bits. Headers and trailers are separate. Python supplies the literal bytes and big-endian integers. The [witness generator](../../../research/station/boundary_belgium.py) also checks the eight occurrence arrays per station with ecCodes. This confirms the hypothesized ordering in one real broadcast. It cannot retroactively establish the ordering in the earlier hours.

For Dourbes (06455), the new unscored positional forecast takes Stabroek (06438) at position four, while keeping Dourbes dew point at 5.36 °C.

| Hypothesis for 23 December 11 UTC | °C | m/s | Station hPa | Direction |
|---|---:|---:|---:|---:|
| Named primary | 6.30 | 4.1 | 993.6 | 212° |
| Positional prefix | 7.05 | 6.2 | 1,019.2 | 203° |

The focused subscription delivered 81 notices and 13 distinct downloaded payloads, three already in the broader capture. Six multi-station frames supplied 652 kernel-checked predictions, including repeated frames across captures. Keep this batch separate from the totals below. Its 13 Belgian slots were frozen in a separate local commitment.

## Four Evidence Paths

We used the complete 13-station Belgian roster for 17–19 December. All 936 station-hours were retained. We mapped the [Belgian catalogue](https://wis2node.meteo.be/oapi/collections/stations/items?f=json&limit=1000) to the [Iowa Environmental Mesonet catalogue](https://mesonet.agron.iastate.edu/geojson/network/WMO_BUFR_SRF.geojson) using the traditional ID, a Belgian national alias and a unique coordinate match within 0.001° per axis. The metadata establish a plausible crosswalk at retrieval. Historical continuity and sensor provenance remain assumptions.

| Check | Result |
|---|---:|
| IEM matches national temperature, speed, direction and dew point on their reporting grids | 936/936 |
| GDAS matches the national vector including station pressure and its missing state, where available | 910/910 |
| No matching GDAS observation | 26 |
| Published temperature, wind speed, station pressure and direction all present | 448/936 |
| Four published values match the positional forecast, when all present | 448/448 |
| Four values uniquely match another station while dew point matches the named station | 384/448 |
| IEM corroborates both station vectors on the four fields it provides in these cases | 384/384 |
| GDAS corroborates both station vectors, including pressure or its absence | 372/384 |

IEM provides no station pressure in this extract. Fahrenheit and knots are converted with strict half-grid intervals, excluding boundary ties. We compared direction exactly. These paths can all descend from the same observation. They provide no independent measurement of physical weather. For [Dourbes](trace.md), an additional public NOAA snapshot retrieved on December 23 still carries 6.25 °C, 2.0 m/s, 1,009.3 hPa, 108°, 7.92 °C dew point and flagged 112% humidity. IEM gives Dourbes 47.21 °F (8.45 °C), and Stabroek 43.25 °F (6.25 °C).

## Ordered Transmissions

We subscribed to the [DWD GTS gateway through a WIS2 broker](https://training.wis2box.wis.wmo.int/practical-sessions/connecting-to-wis2-over-mqtt/). The 15-minute collection beginning at 10:52 UTC produced 2,154 notifications from multiple caches. We processed 1,047 in the first batch and 1,107 in the second. We used the DWD HTTPS copies only, binding the topic, bulletin header, byte count and SHA-512 to the notification. Every retransmission retains its own notification. Identical payloads count once per download batch. The digest checks agreement with the notification, without authenticating a NOAA receipt.

Of 177 distinct downloaded bulletins, 168 decoded, four lacked a block number, two lacked a year and three used unsupported profiles. All decoded frames were uncompressed. Station order and all eight occurrence streams agreed between ecCodes whole-message reading and isolated-subset decoding. These paths share ecCodes. The 36 multi-station frames comprised 533 station occurrences and 4,264 predictions, including nulls. Different versions can repeat station-times.

| Layout | Frames | Subsets | T, wind speed, station pressure, direction and RH | Sea pressure and dew point | Rain |
|---|---:|---:|---:|---:|---:|
| Single weather entry | 19 | 456 | 1 each | 1 each | 2 |
| Repeated weather entries | 17 | 77 | 2 each | 1 each | 5 |

In all 77 repeated-entry subsets, first-order statistics code 9 immediately precedes pressure, direction, speed, temperature and relative humidity. [WMO table 0-08-023](https://ci.codes.wmo.int/bufr4/codeflag/0-08-023) defines 9 as the sample standard deviation estimate. The second temperature is a dispersion statistic. Treating it as an absolute air temperature would be a semantic error. We retain the raw occurrences, including nulls. The pilot makes no assumption about how the publication would convert a misplaced statistic.

For example, the transmitted ISNN41 LFPW frame at 11 UTC ordered stations 07010, 07040, 07002. A flattened prefix would give 07002 the primary readings of 07040 (9.40 °C, 7.3 m/s, 1,017.7 hPa) instead of its own (10.50 °C, 10.0 m/s, 1,012.2 hPa). This is an unscored prediction. It is not evidence that NOAA used this transmission. The earlier Belgian ordering was reconstructed retrospectively.

## Tests Against Alternatives

The retrospective Belgian positional model matched the four fields jointly in 880/936 slots including absence, versus 64/936 for the always-primary named model. There were 432 joint absences and 56 predicted numeric groups absent from the publication. Source selection can generate absences. Do not equate absence with a successful numerical prediction. The fitted humidity rule reproduced 448/448 published values, compared with 74/448 for a raw positional copy.

In GDAS we selected consecutive hours with one roster per origin, bulletin family and time, at least three distinct stations, odd old and new target positions above one and a changed candidate. The target may move. Other bulletins were searched for the previous candidate at the current hour, including small and split groups. We excluded ambiguous pairs, ties, incomplete candidate and named readings, and prior-hour failures. A previous donor absent from the current reports leaves only the named and new donor readings to compare. This stricter unique-roster rule differs from the [earlier permutation experiment](trace.md).

| Transition | Candidates per edition | Dec 18 matches / scored | Dec 21 matches / scored |
|---|---:|---:|---:|
| Insertion, possibly with reordering | 12,741 | 3/3 | 3/3 |
| Withdrawal, possibly with reordering | 20,936 | 9/9 | 9/9 |
| Mixed membership change | 15,276 | 70/79 | 75/84 |
| Same membership reordered | 29,651 | 0/0 | 0/0 |

Only 91 and 96 of 78,604 candidates qualified. Two mixed-membership matches per edition lacked a current reading for the previous donor. Restricting that row to three-way comparisons gives 68/77 and 73/82 respectively. Two readings tracked the previous donor and seven matched neither candidate nor the named value in each edition. In 17 successes per edition we found the previous donor in a different bulletin. That does not prove a split. The retained successes cluster in three origins. These exploratory counts cannot estimate global accuracy. The releases overlap, prior agreement is selected, and only the [prospective protocol](trace-validation.md) can authorize confirmatory inference.

Across the December 18 and 21 projections for temperature, speed and station pressure, 49,247,687 station-time-variable keys overlapped. There were 542,824 additions, two removals, 166 changed full records, 114 changed value multisets and no changed measurement/quality flag multisets. All 331,407 baseline positional matches retained the same source ID and triple. We joined on station and observation time across archive months. Across adjacent pairs of 138 partial prefixes, 39,882 of 4,053,662 overlapping keys changed values. Missing prefix coverage is censored. Revision direction alone does not establish correction.

## What Lean Establishes

[Boundary412](../../../lean/Boundary412.lean) proves uniqueness of thermal and speed grid matches, the quotient and remainder rule for arbitrary positive widths, and conditional exclusion and persistence results. The kernel evaluated literal integer witnesses for 936 Belgian comparisons, 187 selected release-specific event comparisons and 4,264 field predictions. The compiled checker additionally checked the complete Belgian roster, uniqueness and counts, and 331,407 individual persistence certificates. Extraction, ecCodes, tables, parsing, SQL selection, completeness, time and station linkage, external digests and compiler execution remain trusted where applicable. These results establish mathematical claims about supplied records. No proof identifies a production component.

[Replay instructions](boundary-replay.md)

## Pilot Status

The rolling national pilot for 22 December 11 UTC through 23 December 10 UTC contains 312 forecasts. It shares 23 hours with the previous capture. The local timestamp request binds the national pilot and the first gateway batch. The remaining 992 predictions were checked separately. No independent timestamp, blinded holdout, authenticated processing receipt or new publication score is claimed. The 30-week minimum and the station, family and power thresholds remain open.
