# Technical Note for NOAA — GHCNh Source 412

**For technical review. Unsent draft.** We seek to determine how repeated BUFR occurrences and corrected bulletins map to station fields in GHCNh FM94_1. The published outputs can be reproduced under several observational models. The responsible processing stage remains unverified.

## Diagnostic examples

- **ISAI01 SBBR 190700, December 19, 2026.** Station 86712 at subset 9 matches the primary quartet of 86607 at subset 5. The corresponding GDAS positions are 7 and 3. The two archives yield different positional conclusions. Retain all missing and anonymous slots when testing.
- **Same bulletin, station 86695.** Subset 203 contains no primary quartet. The release values are 23.5 °C, 0 m/s, 60° and 947.8 hPa. Temperature and pressure agree with a CCD record for 86695. The wind pair agrees with subset 102, station 81831, in the unsuffixed original. Please examine field precedence when a correction lacks wind.
- **ISMG01 NWBB 160000, December 16, 2026.** For widths 1, 1, 2, 2, 1 the fourth occurrence is the secondary wind of subset 3. The published pair for 91586 matches this occurrence from 91592. This distinguishes occurrence indexing from a uniform two-field assumption.

## Evidence needed to locate the stage

The most useful records would be received message digests, original station order, correction suffixes, ingest times, descriptor version, pre-merge decoded station fields and the publication selection history. A comparison of the same transmission at adjacent processing stages could distinguish input variation from decoding, version selection or publication effects. The [study and proof limits](five.md) describe all screening conditions and unresolved cases.
