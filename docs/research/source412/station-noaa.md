# Technical note for NCEI review

**Draft for review. No submission has been made.**

Please investigate a field-specific pattern in GHCNh v1.1.0, 2026 station files, December 18 and 21 editions. The records carry source code 412 and report type FM94_1. We seek clarification about which source messages, processing order, correction rules and decoder versions produced these records.

For GHCNh_LGM00026544_2026.psv on July 1 at 00 UTC, the Daugavpils values are 15.0 °C, 1.9 m/s and 996.6 hPa. The retained GDAS surface archive for the 00 cycle gives this triple for Alūksne, WMO 26346. Daugavpils, WMO 26544, reports 12.4 °C, 0.4 m/s and 1008.7 hPa. The published sea-level pressure of 1020.5 hPa agrees with Daugavpils. The two national observations support the respective station triples.

In the retained 26-report group starting at WMO 26422, Daugavpils is fifth and Alūksne third. Across 54,690 selected Latvian rows from the December 18 edition, one-based position 2k−1 matched report k for the three fields. This is a post hoc pattern. Published sea-level pressure followed the named station. Even positions often lack station pressure and show a distinct temperature distribution.

Please check whether repeated or optional elements expand arrays at a different rate from station metadata, whether group boundaries and missing entries are retained, and whether source reports or later corrections differ from GDAS. This hypothesis remains unconfirmed. We have no production trace. The [research report](station.md) gives denominators, controls and evidence limits. The [replay guide](station-replay.md) identifies checks and dependencies.

## Additional request for original inputs and processing records

Please preserve and, where possible, supply the received BUFR bulletin and WMO envelope, routing and receipt records, correction identifiers, table versions, station lists in processing order, release build IDs and intermediate records for these cases.

- **Belgium, 17 December 2026 at 18 UTC.** For WMO 06455 and 06438, EBUM ISMD05, please compare the station assignments of temperature, wind, pressure, dew point and derived humidity. The published Dourbes row contains 6.25 °C, 7.92 °C dew point and 112% humidity with D and 3. The Belgian public messages carry 8.45 °C for 06455 and 6.25 °C for 06438. Please include the role of 06447 and the missing or alternate reports for 06459.
- **French Guiana, 4 April 2026, 10 and 11 UTC.** Please supply both ordered SOCA ISNE20 groups including 81408, 81405 and 81415, and any row expansion before or after decoding.
- **Controls.** Please include the Belgian hour at 03 UTC on December 17, the Mexican failures on June 24 at 01 UTC and the Estonian December 15 cases. Can a source selection, period convention, correction or suppression account for these exceptions?
- **Rainfall.** For EBUM ISND10 at 23 UTC on December 17, what duration does the nominal field for 06439 represent? Please compare the five duration entries for 06414, including the 24-hour amount of 1.5 mm.

If original records cannot be shared, a controlled replay with payload hashes, ordered occurrence counts, null positions, selected source IDs, derived-variable inputs and before/after extracts would help resolve the alternatives. Please identify the earliest stage at which the values are associated with the published station. Our [comparison](trace.md) does not establish that the public messages are identical to the received payloads.
