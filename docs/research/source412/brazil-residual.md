# Brazilian Station 86971 and the 614 Unexplained Hours

At 506 of the 614 hours that [the two fixed donors](exceptions.md) could not explain, the published Source 412 values matched exactly one other GDAS observation on temperature, wind speed, wind direction and station pressure. The search covered all origins in the retained projections. All 506 matches belonged to ISAI01 SBBR and involved **39 distinct stations**. This is strong evidence for a changing source of measurements. It does not establish how NOAA selected a bulletin or processed its fields.

## Which Cases Fit Station Order?

The December 21 release had 3,643 published station-time keys at 86971. The original comparison required a complete publication and a single complete GDAS quartet for 86971, 81812 and 86820. Of 934 qualifying keys, 263 matched one of those two alternative stations and 57 matched 86971. We retained all 614 others, including the failures of the expanded search.

| Available fields matching another station | Hours | Same reconstructed group | Same group and predicted position |
|---|---:|---:|---:|
| All four | 506 | 235 | 198 |
| Temperature, speed and pressure, with direction unavailable | 106 | 105 | 105 |
| Temperature in both cases, pressure in one, both winds unavailable | 2 | 2 | 2 |

Group by cycle, observation time, sequence and correction suffix within ISAI01 SBBR. Across the 934 qualifying hours, 11 cycle, time and sequence combinations contained multiple suffixes. Separating them changed the reconstructed position of 86971 at 05 UTC on November 27 from 31 to 10. Its matching station was in a different group either way. All aggregate counts and 722 Lean examples remained unchanged. Order by the retained record number, preserving slots with missing IDs. If every subset contributes two occurrences, the primary at one-based donor position j falls at target position 2j − 1. Of the 235 complete same-group matches, **37 violate that rule**. In the other 271 complete matches the target and donor appear in different groups with different correction suffixes. A GDAS group need not reproduce the original transmitted roster. No cross-group case counts as a verified positional match.

Station 81648 supplied 102 of the three-field matches and 81729 supplied four. For the final two cases we searched only the predicted same-group position, so those positions are true by construction. Station 81937 matched temperature and pressure on October 29 at 02 UTC and temperature alone on December 16 at 22 UTC. Both winds were missing at this candidate. Station 86820 matched both published winds at both hours and the December pressure. These are exploratory component comparisons.

## Wind Direction and Time Controls

For each of the 108 incomplete matches, find the latest strictly earlier complete match in the 934-hour panel where the donor had no correction suffix and the target had one. Use the selected station's **current** direction. This reproduced 101 of 108 published directions. The choice of this rule was retrospective. It requires earlier published outcomes and is not a blinded forecast.

| GDAS offset in hours | Exact quartets / covered hours | Selected station direction matches / available |
|---:|---:|---:|
| −24 | 0/614 | 2/107 |
| −1 | 0/614 | 1/108 |
| 0 | 506/614 | 101/108 |
| +1 | 0/614 | 4/108 |
| +24 | 0/614 | 1/107 |

Keep the publication fixed. Search all ISAI01 SBBR stations for quartets and keep the selected station fixed for direction. The controls reuse observations and the cohort was selected at zero offset. These counts do not estimate a false-positive probability or an archive-wide error rate.

## Replay and Proof Boundary

Use the [trace projections](trace-replay.md) in X with both release partitions and raw-202603 through raw-202612 parquet files. Use fresh local output directories. Install the research and legacy extras, and put Lake for Lean 4.35.0 on PATH.

```sh
set -eu
P=.venv/bin/python
W=../titanskies-data/sigma412/world
make lean-test
$P -m research.station.sigma_brazil "$X" "$W/brazil-replay"
$P -m research.station.sigma_residual "$X" "$W/brazil-replay/panel.csv" "$W/residual-replay"
```

The [replay](../../../research/station/sigma_residual.py) checks a digest of the sorted complete panel rows, writes evidence.csv and Residual.lean, runs Lean, then records input hashes and counts in summary.json. The two weak cases have kind 2 even when only temperature is available. The [Lean checker](../../../lean/WorldSigma.lean) accepted 614 comparisons of supplied values, checking unit conversions, missing components, and disagreement with the named station. It also checked 108 timestamp inequalities and direction comparisons, including seven disagreements. The kernel checks these 722 examples against supplied integers. It does not authenticate inputs, prove decoding, group construction, search completeness, the most recent donor selection or a causal explanation. Generated observations and proofs stay outside Git.
