# Does Latvia’s indexing rule travel?

In the December 18, 2026 GHCNh release the rule reproduced 276,717 of 654,096 selected disagreements outside Latvia (42.3%). It worked at 470 published station IDs across 13 of the other 56 countries and areas with selected rows. It is an excellent predictor for Mexico and Estonia and a poor general explanation for Brazil. The results describe selected records, not the prevalence of errors in weather data.

## Test

We froze the [replication rule](world-protocol.md) before the country comparison. We used the [same selection](station.md) as the Latvian investigation. Each published row has clean Source 412 FM94_1 temperature, wind speed and station pressure with a single matching station and minute in the retained NC000101 data. All three values must differ from that local report. Wind at the local reference must be a ten-minute observation.

Group reports by daily GDAS archive, observation minute, origin, bulletin header and sequence. Preserve archive order among reports with usable station and time keys, including missing measurements. At one-based position 2k−1 greater than one, compare with position k. Require a different native station ID and exact agreement on all three values in integer thousandths of published units. The first and even positions, missing measurements and wrong predictions all stay in the denominator. Attribute countries by the published station file. A bulletin origin may serve multiple countries. A group can cross raw message boundaries.

## All areas with at least one match

| Published area | Exact predictions | Selected rows | Percent |
|---|---:|---:|---:|
| Latvia, discovery sample | 54,690 | 54,690 | 100 |
| Estonia | 37,666 | 37,670 | 99.989 |
| Mexico | 92,436 | 92,453 | 99.982 |
| France | 1,110 | 1,123 | 98.842 |
| French Polynesia | 6,023 | 6,300 | 95.603 |
| Belgium | 22,588 | 24,624 | 91.732 |
| French Guiana | 1,161 | 1,291 | 89.930 |
| Angola | 14,715 | 19,621 | 74.996 |
| New Caledonia | 8,840 | 14,435 | 61.240 |
| Chile | 21,734 | 36,239 | 59.974 |
| Argentina | 119 | 306 | 38.889 |
| Antarctica | 1,484 | 4,121 | 36.011 |
| Brazil | 68,794 | 400,518 | 17.176 |
| India | 47 | 1,849 | 2.542 |

The other 43 areas had zero exact hits, including the UK (11,388 selected), Australia (803) and New Zealand (673). Small samples cannot rule out a mechanism. One Antarctic station accounts for all Antarctic hits. Results for territories follow GHCNh codes.

## Attempts to falsify the result

- **Mexico.** All 60 selected station IDs had hits. Of 17 failures, 16 occurred on June 24 at 01 UTC. All 16 matched the predicted wind and pressure but missed temperature. The August 8 failure missed all three. No exceptions were removed.
- **Estonia.** All four failures were on December 15. Each predicted record lacked at least one measurement. Eight station IDs contributed matches.
- **Brazil.** The rule failed in 331,724 cases. In 328,665 of these a different search still found one unique exact alternative report. The main open question is which ordering or other transformation predicts those matches. The failures include 173,336 even positions and 125,602 incorrect predictions with numeric values.
- **Alternative boundaries.** Restarting at each cycle and each change of the four bulletin/time fields while retaining unkeyed slots gave 281,050 hits outside Latvia. Both methods selected the same matching record in 271,375 cases. The alternative count rose from 2,916 to 7,930 in Brazil’s ISAI19 group. These boundaries are proxies for historical processing order.
- **Ties and precision.** Of 276,717 hits, 66 had multiple exact candidate reports. All predicted winds had ten-minute intervals. Requiring an exact singleton, local differences greater than 0.1 in each unit and one alternative ID within ±0.1 retained 254,542. Also requiring the same raw report under both groupings retained 249,416.
- **Neighboring indices.** On the same denominators and with the same parity restriction, the positions just before and after k yielded 9,578 and 4,424 hits outside Latvia. The immediate predecessor yielded 48,960. It beat the rule in New Caledonia (9,981 versus 8,840). These alternatives overlap, especially at position three.
- **Other outcomes.** The rule matched 29 of 8,768,735 complete agreements outside Latvia. These records have different station and bulletin composition. The count is descriptive and cannot estimate a random-match probability.

## Coverage and releases

The December 21 edition reproduced 280,323 of 661,467 selected rows outside Latvia (42.38%). All overlapping outside-Latvia cases retained their verdict. The 7,371 added cases contributed 3,606 hits, including 1,119 of 1,119 in Mexico and 439 of 443 in Estonia. Edition overlap and prior exposure preclude a blinded validation claim.

We accounted separately for 49,247,689 and 49,790,511 fields in the two full December snapshots and 8,709,985 fields in 138 incomplete snapshots. Only the July 19 and 20 prefixes contributed triple disagreements (60,007 of 238,152 and 61,643 of 250,608 hits). Their station mix differs. February records predate the retained GDAS period. The three early April full releases and 14 selected earlier-year files had no relevant fields. We never pooled releases to estimate prevalence.

## Verification and limitations

Across 266 daily archives the extraction checked 45,075,542 subsets against the NCEP decoder in order for the three weather values. On 36,727,646 keyed reports it also checked the station and time. The primary comparison excludes unkeyed observations. The September 1 18 UTC cycle is missing. Both decoders use the archived profile.

[WorldOrder.lean](../../../lean/WorldOrder.lean) proves an if-and-only-if characterization of the executable prediction for any group length and uniqueness of the implied index. The checker rejects duplicate release, file and row keys within a monthly stream. It validates ordering, local ID, three disagreements, and each predicted or rejected match against the supplied group. It rechecked 1,914,270 release-specific verdicts, including Latvia and overlapping snapshots. Lean totals reconciled with SQL by country and release.

The [witness generator](../../../research/station/world_kernel.py) embeds eight original station lines and sixteen subset byte arrays. Lean kernel reduction checked the selected fields, dates, source labels and exact comparisons in five hits and three misses from six countries. The sample deliberately includes counterexamples. These theorems use the pinned subset layout. Extraction, table definitions, the supplied group boundaries, completeness, identity of physical sites, national assignments and compiled runtime remain trusted. No NOAA production trace or independent national replication outside Latvia was available in this test. The result establishes correspondence in these archives. It cannot identify a responsible processor.

## Reproduction

Run `bash research/station/world_replay.sh` from the repository after [station replay](station-replay.md). The run uses the retained sibling data tree, including the per-day NCEP output and historical prefixes. The output folder is titanskies-data/world-order. Use country-results.csv for named tables, sensitivity.csv for tie and rounding controls, revision.csv for changes and exceptions.csv for Mexico and Estonia. Blank filter counts indicate unavailable sensitivity checks. Monthly flow files account for fields. Full raw files and intermediate tables stay local.

For a compact check, build `lake build world_order station_audit` from lean. Pass each nonempty evidence/global-*.txt separately to `.lake/build/bin/world_order`. Compare its output with the corresponding lean-*.csv. The March certificate is empty because no eligible triple discrepancies were present in that archive month. Run `lake env lean /absolute/path/to/WorldWitness.lean` for the kernel checks. Check the bundle against SHA256SUMS before replay.
