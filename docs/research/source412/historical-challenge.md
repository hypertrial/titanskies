# Brazilian residuals and recovered station order

The frozen 614 residual cases comprise 198 same-position, 37 apparent positional violations, 108 incomplete comparisons and 271 cross-group matches. The categories describe the GDAS reconstruction. They do not establish the station order in the transmitted bulletin.

The [75-file study](further-falsification.md) covers 16 October and 59 December files with 371 distinct ISAI01 SBBR frames. Each frame was decoded by ecCodes and a direct bit reader. We retained every fieldwise GDAS candidate, recording the raw station, correction suffix, observation time and signed time gap. A second comparison uses each raw frame containing the target at the correct time, without requiring the GDAS suffix. This distinction matters when GDAS omits a station or a version. The 73-file exploratory analysis found eight apparent violations with matching raw routes. It is superseded here.

| GDAS classification | Cases | Target present at the observation time | At least one exact positional quartet |
|---|---:|---:|---:|
| Same position | 198 | 4 | 4 |
| Apparent violation | 37 | 10 | 9 |
| Cross-group | 271 | 1 | 1 |
| Incomplete | 108 | 0 | 0 |

In eight apparent violations, the GDAS target and donor occupied positions 2 and 1. The raw CCC frame put them at 3 and 2. On October 8 at 19 UTC, the GDAS positions were 8 and 5, while raw CCB had 9 and 5. All nine raw pairs satisfy the positional rule. In the cross-group case on October 14 at 17 UTC, CCC puts target 86971 fifth and station 81901 third. The same quartet also occurs at 81901 in CCD, which lacks 86971. The values alone cannot distinguish which version supplied the publication.

Lean checked the two station bit slices, donor quartet and positional relation for all 14 exact primary routes. The other 599 cases lack a retained target at the right observation time. The one covered case without an exact match in this snapshot is especially instructive.

## A new file changes the result

The next file, October 14 at 19 UTC, was collected after the snapshot. The 18 UTC original had target 86971 at position 362 with a missing addressed quartet. In the recovered CCC, the target is fifth. Station 81915 is third and supplies 35.3 °C, 2.1 m/s, 226° and 966.1 hPa. All four equal the published values. The named station primary differs on every field. Lean checked this additional example. **Ten of the 37 apparent violations now have a matching positional explanation.** The other 27 lack target coverage in the frozen sample. No conclusion follows about all 37 or NOAA's production inputs.

Holding the 2,857 complete observations fixed, that one additional file changes five cases from impossible with the retained versions to an exact whole-version match. Two previously had conflicting numeric values, two had missing candidate fields and one had both. The residual count falls from 249 to 244. Of those, 133 have numeric conflicts alone, 107 have missing candidates alone and four have both. This is a sensitivity test of version coverage. The original 75-file estimates remain frozen.

## Reproduction

Follow the [replay instructions](further-falsification.md#replay) for the pinned snapshot and supplement. The historical program verifies the archive summary against an independent digest. It emits every alternative, timing gap and route, including nonmatches. Original byte acquisition, framing, descriptor meanings, offsets, GHCNh provenance and the completeness of either input feed remain outside the proof.
