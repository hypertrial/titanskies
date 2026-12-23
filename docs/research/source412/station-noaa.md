# Technical note for NCEI review

**Draft for review. No submission has been made.**

Please investigate a field-specific pattern in GHCNh v1.1.0, 2026 station files, December 18 and 21 editions. The records carry source code 412 and report type FM94_1. We seek clarification about which source messages, processing order, correction rules and decoder versions produced these records.

For GHCNh_LGM00026544_2026.psv on July 1 at 00 UTC, the Daugavpils values are 15.0 °C, 1.9 m/s and 996.6 hPa. The retained GDAS surface archive for the 00 cycle gives this triple for Alūksne, WMO 26346. Daugavpils, WMO 26544, reports 12.4 °C, 0.4 m/s and 1008.7 hPa. The published sea-level pressure of 1020.5 hPa agrees with Daugavpils. The two national observations support the respective station triples.

In the retained 26-report group starting at WMO 26422, Daugavpils is fifth and Alūksne third. Across 54,690 selected Latvian rows from the December 18 edition, one-based position 2k−1 matched report k for the three fields. This is a post hoc pattern. Published sea-level pressure followed the named station. Even positions often lack station pressure and show a distinct temperature distribution.

Please check whether repeated or optional elements expand arrays at a different rate from station metadata, whether group boundaries and missing entries are retained, and whether source reports or later corrections differ from GDAS. This hypothesis remains unconfirmed. We have no production trace. The [research report](station.md) gives denominators, controls and evidence limits. The [replay guide](station-replay.md) identifies checks and dependencies.
