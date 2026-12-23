# Source 412 positional rival comparison

This frozen replay tests nine explicitly specified models, not every possible explanation of NOAA's processing. It uses all 56 original containers in `world/five.56kKAH`, their sealed `decoded-v2` caches and the existing release 18 and 21 `results/cases.csv`. The replay checks the exact file list and each SHA-256 digest against the manifest. It verifies cache receipts and decoded frame slices. Each decoded position must appear exactly once in each edition, including excluded cases. Identity checks cover every row. The replay checks baseline predictions and outcomes for scored rows only. It rejects unknown outcomes and relies on the upstream classification for recognized exclusions. The replay has 2,595 unique decoded frames. Counts are release/frame/position cases, not independent stations or independent observations; the same frame and meteorological value can occur in both releases. The source containers, release data, and complete machine-readable results remain local.

Set OUT to an existing directory and run from the repository root with a fresh output path. The command refuses to overwrite a report.

```sh
scripts/run_python.sh -m research.station.sigma_rivals ../titanskies-data/sigma412/world/five.56kKAH ../titanskies-data/sigma412/world/five.56kKAH/results/cases.csv "$OUT/rivals.json"
scripts/run_python.sh -m pytest -q tests/research/test_sigma_rivals.py
```
Input `cases.csv` SHA-256: `3e2f4aa9484d50622763903788435aa12d3114ccc6c5f3954e13a3d43b03cd1a`. Original manifest SHA-256: `1b050611198ad7d7be676445f76ef2a0c9228a4695120e5dffefdaff7260d5f9`. The checks above validate against cache filenames and receipts, not an external signature of the manifest.
## Models and eligibility

The original six models below use a tuple of temperature, wind speed and direction, in the existing replay's integer units. `flat` indexes the actual transmitted sequence of primary and, when present, statistic cells by the target subset position. `fixed2` uses target position divided by two to choose a subset and remainder to choose its first or second cell, returning unavailable when that cell does not exist. `own` chooses the target subset's primary cell. `sorted_flat` sorts subsets by numeric station ID before flattening, preserving cell order. `compact_complete` removes cells missing any of the three fields before flattening. `next_flat` uses the next transmitted flat cell as an offset control. Missing values are never filled with zero; a missing field or absent indexed cell is unavailable.

Eligibility is inherited from `sigma_compare`: only `match` and `different` cases, where the observed and flat-predicted three fields are complete and the publication, identity, time and competing-frame conditions are resolved, are scored. This selection favors a complete flat prediction and must not be interpreted as an unbiased performance sample for arbitrary models. All outcomes below partition the full cases file:

| Existing outcome | Cases |
| --- | ---: |
| absent | 103,124 |
| conflict | 3,033 |
| different | 9 |
| identity | 17,746 |
| incomplete_input | 16 |
| incomplete_output | 1,464 |
| match | 2,706 |
| **Total** | **128,098** |

## Results by model and stratum

Cells show match / different / unavailable. A match is exact on all three values; unavailable is not counted as a disagreement. Country is the publication station prefix, not necessarily bulletin origin. Header suffixes are reported as observed; this does not establish which correction NOAA selected. `mixed` includes any frame not having exactly two cells in every subset.

| Stratum | Group | Flat | Fixed two | Own | Sorted flat | Compact complete | Next flat |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| all | all | 2706 / 9 / 0 | 2645 / 28 / 42 | 655 / 1847 / 213 | 962 / 1492 / 261 | 1462 / 997 / 256 | 0 / 1163 / 1552 |
| release | 18 | 502 / 3 / 0 | 491 / 7 / 7 | 126 / 335 / 44 | 175 / 284 / 46 | 271 / 186 / 48 | 0 / 209 / 296 |
| release | 21 | 2204 / 6 / 0 | 2154 / 21 / 35 | 529 / 1512 / 169 | 787 / 1208 / 215 | 1191 / 811 / 208 | 0 / 954 / 1256 |
| country | AO | 38 / 0 / 0 | 38 / 0 / 0 | 13 / 24 / 1 | 0 / 31 / 7 | 13 / 20 / 5 | 0 / 0 / 38 |
| country | BE | 206 / 0 / 0 | 206 / 0 / 0 | 38 / 168 / 0 | 206 / 0 / 0 | 38 / 168 / 0 | 0 / 0 / 206 |
| country | BR | 520 / 9 / 0 | 520 / 9 / 0 | 6 / 423 / 100 | 0 / 322 / 207 | 6 / 368 / 155 | 0 / 0 / 529 |
| country | CI | 28 / 0 / 0 | 28 / 0 / 0 | 0 / 21 / 7 | 2 / 22 / 4 | 0 / 27 / 1 | 0 / 0 / 28 |
| country | EN | 452 / 0 / 0 | 452 / 0 / 0 | 92 / 270 / 90 | 452 / 0 / 0 | 92 / 265 / 95 | 0 / 0 / 452 |
| country | FG | 16 / 0 / 0 | 16 / 0 / 0 | 16 / 0 / 0 | 0 / 16 / 0 | 16 / 0 / 0 | 0 / 0 / 16 |
| country | FP | 102 / 0 / 0 | 102 / 0 / 0 | 45 / 57 / 0 | 41 / 61 / 0 | 58 / 44 / 0 | 0 / 39 / 63 |
| country | FR | 584 / 0 / 0 | 584 / 0 / 0 | 308 / 261 / 15 | 186 / 377 / 21 | 530 / 54 / 0 | 0 / 442 / 142 |
| country | LG | 550 / 0 / 0 | 550 / 0 / 0 | 22 / 528 / 0 | 44 / 506 / 0 | 550 / 0 / 0 | 0 / 550 / 0 |
| country | NC | 210 / 0 / 0 | 149 / 19 / 42 | 115 / 95 / 0 | 31 / 157 / 22 | 159 / 51 / 0 | 0 / 132 / 78 |
| widths | mixed | 140 / 0 / 0 | 79 / 19 / 42 | 79 / 61 / 0 | 16 / 98 / 26 | 95 / 45 / 0 | 0 / 78 / 62 |
| widths | uniform2 | 2566 / 9 / 0 | 2566 / 9 / 0 | 576 / 1786 / 213 | 946 / 1394 / 235 | 1367 / 952 / 256 | 0 / 1085 / 1490 |
| correction | CCA | 226 / 0 / 0 | 226 / 0 / 0 | 46 / 155 / 25 | 226 / 0 / 0 | 46 / 162 / 18 | 0 / 0 / 226 |
| correction | CCC | 11 / 2 / 0 | 11 / 2 / 0 | 0 / 3 / 10 | 0 / 2 / 11 | 0 / 8 / 5 | 0 / 0 / 13 |
| correction | RRA | 352 / 0 / 0 | 348 / 3 / 1 | 131 / 200 / 21 | 59 / 271 / 22 | 306 / 46 / 0 | 0 / 324 / 28 |
| correction | RRB | 214 / 0 / 0 | 208 / 2 / 4 | 123 / 91 / 0 | 93 / 121 / 0 | 195 / 19 / 0 | 0 / 171 / 43 |
| correction | RRC | 4 / 0 / 0 | 4 / 0 / 0 | 4 / 0 / 0 | 3 / 1 / 0 | 4 / 0 / 0 | 0 / 4 / 0 |
| correction | none | 1899 / 7 / 0 | 1848 / 21 / 37 | 351 / 1398 / 157 | 581 / 1097 / 228 | 911 / 762 / 233 | 0 / 664 / 1242 |

## Paired distinguishability

The next table counts cases where a rival's *complete prediction* equals or differs from the flat prediction, or is unavailable. Equal predictions cannot distinguish these models even when both match. Because the eligibility filter requires a complete flat prediction, it cannot establish how either model behaves when flat itself is incomplete.

| Rival | Same prediction | Different prediction | Rival unavailable | Flat match / rival different | Flat match / rival unavailable | Both match | Both different | Flat different / rival unavailable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| fixed2 | 2654 | 19 | 42 | 19 | 42 | 2645 | 9 | 0 |
| own | 655 | 1847 | 213 | 1845 | 206 | 655 | 2 | 7 |
| sorted_flat | 962 | 1492 | 261 | 1488 | 256 | 962 | 4 | 5 |
| compact_complete | 1462 | 997 | 256 | 994 | 250 | 1462 | 3 | 6 |
| next_flat | 0 | 1163 | 1552 | 1163 | 1543 | 0 | 0 | 9 |

None of the five rivals matched an observation when flat differed in this eligible set. Every pairwise table sums to 2,715. On uniform-two frames, flat and fixed-two are definitionally identical, including all nine flat differences; on 140 mixed-width cases the two models produce 79 shared matches, 19 flat matches with a fixed-two disagreement, and 42 flat matches with fixed-two unavailable. Missingness is a material source of unavailability, not proof of a competing mismatch.

## Locatable counterexamples

The following identifiers for the original six models give release, frame SHA-256, one-based subset position, publication country and transmitted header. They locate cases in the local CSV and decoded frame; examples are not independent replications.

| Comparison | Outcome (flat / rival) | Release | Frame SHA-256 | Position | Country | Header |
| --- | --- | --- | --- | ---: | --- | --- |
| flat | different | 18 | `ea655fbe5b0fe96e14c45e9b5eba90f571f66fe0daa0b9dde85d6ec222a614bb` | 373 | BR | `ISAI01 SBBR 161300` |
| flat_vs_compact_complete | different/unavailable | 18 | `ea655fbe5b0fe96e14c45e9b5eba90f571f66fe0daa0b9dde85d6ec222a614bb` | 373 | BR | `ISAI01 SBBR 161300` |
| flat_vs_compact_complete | match/different | 18 | `ad30a2dddddf1b81f29753abee84405185f28e9b51fea75368b3f4adbe8ef137` | 5 | NC | `ISMG01 NWBB 160000` |
| flat_vs_compact_complete | match/unavailable | 18 | `b0d8dc478f8b014864ad6d4cadb5d4b30a0f0dd83772d9d943cb5896968b3d9e` | 7 | EN | `ISMD10 EEMH 160000` |
| flat_vs_fixed2 | match/different | 18 | `ad30a2dddddf1b81f29753abee84405185f28e9b51fea75368b3f4adbe8ef137` | 3 | NC | `ISMG01 NWBB 160000` |
| flat_vs_fixed2 | match/unavailable | 18 | `ad30a2dddddf1b81f29753abee84405185f28e9b51fea75368b3f4adbe8ef137` | 2 | NC | `ISMG01 NWBB 160000` |
| flat_vs_next_flat | different/unavailable | 18 | `ea655fbe5b0fe96e14c45e9b5eba90f571f66fe0daa0b9dde85d6ec222a614bb` | 373 | BR | `ISAI01 SBBR 161300` |
| flat_vs_next_flat | match/different | 18 | `ad30a2dddddf1b81f29753abee84405185f28e9b51fea75368b3f4adbe8ef137` | 1 | NC | `ISMG01 NWBB 160000` |
| flat_vs_next_flat | match/unavailable | 18 | `ad30a2dddddf1b81f29753abee84405185f28e9b51fea75368b3f4adbe8ef137` | 3 | NC | `ISMG01 NWBB 160000` |
| flat_vs_own | different/unavailable | 18 | `ea655fbe5b0fe96e14c45e9b5eba90f571f66fe0daa0b9dde85d6ec222a614bb` | 373 | BR | `ISAI01 SBBR 161300` |
| flat_vs_own | match/different | 18 | `ad30a2dddddf1b81f29753abee84405185f28e9b51fea75368b3f4adbe8ef137` | 5 | NC | `ISMG01 NWBB 160000` |
| flat_vs_own | match/unavailable | 18 | `4b2a9c4d49173e705d8d9c5b2a29eabbb51ff22d270db48c16cd5cf4283201ed` | 3 | FR | `ISMN33 LFPW 160000 RRA` |
| flat_vs_sorted_flat | different/unavailable | 18 | `d460d80e2017d2a8b5da8e2ac910fc4c91e0e0296fd454a10cea6772b345a144` | 11 | BR | `ISAI01 SBBR 161700 CCC` |
| flat_vs_sorted_flat | match/different | 18 | `ad30a2dddddf1b81f29753abee84405185f28e9b51fea75368b3f4adbe8ef137` | 1 | NC | `ISMG01 NWBB 160000` |
| flat_vs_sorted_flat | match/unavailable | 18 | `ad30a2dddddf1b81f29753abee84405185f28e9b51fea75368b3f4adbe8ef137` | 5 | NC | `ISMG01 NWBB 160000` |

## Symmetric observation and common-support analysis

A second analysis scores all 4,195 cases with established, unambiguous observation and identity: the 2,715 original complete cases, 16 `incomplete_input` cases and 1,464 `incomplete_output` cases. No model's completeness selects a row for another model. A tuple is observation-missing when any observed field is missing; otherwise it is prediction-missing if that model lacks any predicted field. Field-level analysis separately scores every observed field, including fields from incomplete-output rows. The following three alternatives are also included: `compact_field` independently removes missing values from each field's flattened array before indexing (its components may come from different cells); `primary_only` indexes only primary cells; `previous_flat` uses the preceding flattened cell as an offset control. In this positional formulation `primary_only` and `own` are identical; they are not independent models.

Each cell is match / different / prediction missing / observation missing. Each tuple and each field partitions all 4,195 cases. Per-country, release, correction and width breakdowns, and full pairwise contingency tables, are in the local `snapshot/rivals.json`.

| Model | Tuple | Temperature | Wind speed | Wind direction |
| --- | ---: | ---: | ---: | ---: |
| flat | 2706 / 9 / 16 / 1464 | 2810 / 12 / 38 / 1335 | 3385 / 7 / 23 / 780 | 3444 / 6 / 16 / 729 |
| fixed2 | 2645 / 28 / 58 / 1464 | 2749 / 31 / 80 / 1335 | 3295 / 60 / 60 / 780 | 3354 / 58 / 54 / 729 |
| own | 655 / 1850 / 226 / 1464 | 695 / 2040 / 125 / 1335 | 695 / 2513 / 207 / 780 | 734 / 2523 / 209 / 729 |
| sorted_flat | 962 / 1499 / 270 / 1464 | 1040 / 1639 / 181 / 1335 | 1255 / 1897 / 263 / 780 | 1287 / 1919 / 260 / 729 |
| compact_complete | 1462 / 1010 / 259 / 1464 | 1470 / 1104 / 286 / 1335 | 1931 / 1207 / 277 / 780 | 2001 / 1202 / 263 / 729 |
| compact_field | 1462 / 1045 / 224 / 1464 | 1529 / 1192 / 139 / 1335 | 2224 / 961 / 230 / 780 | 2295 / 949 / 222 / 729 |
| primary_only | 655 / 1850 / 226 / 1464 | 695 / 2040 / 125 / 1335 | 695 / 2513 / 207 / 780 | 734 / 2523 / 209 / 729 |
| next_flat | 0 / 1171 / 1560 / 1464 | 0 / 1226 / 1634 / 1335 | 6 / 2053 / 1356 / 780 | 4 / 2152 / 1310 / 729 |
| previous_flat | 0 / 870 / 1861 / 1464 | 0 / 903 / 1957 / 1335 | 4 / 1590 / 1821 / 780 | 4 / 1669 / 1793 / 729 |

The common-support table restricts each pair to rows with a complete observation and complete predictions from both flat and the named rival. Columns are mutually exclusive joint outcomes; same matched value cannot support a distinction, while both-different cases may also have identical predictions. It is not a shared denominator across different rivals.

| Rival | Common-support cases | Both match | Flat match / rival different | Flat different / rival match | Both different |
| --- | ---: | ---: | ---: | ---: | ---: |
| fixed2 | 2673 | 2645 | 19 | 0 | 9 |
| own | 2502 | 655 | 1845 | 0 | 2 |
| sorted_flat | 2454 | 962 | 1488 | 0 | 4 |
| compact_complete | 2459 | 1462 | 994 | 0 | 3 |
| compact_field | 2494 | 1462 | 1029 | 0 | 3 |
| primary_only | 2502 | 655 | 1845 | 0 | 2 |
| next_flat | 1163 | 0 | 1163 | 0 | 0 |
| previous_flat | 862 | 0 | 862 | 0 | 0 |

Among the 16 complete observations with an incomplete flat tuple, several alternatives produce complete predictions but none matches the entire observed tuple. This is a result for these rows, not evidence that missingness cannot be handled differently. The symmetric field-level totals also include partial observations, so their denominators differ from tuple common support. Cases remain correlated across frames and releases, and this analysis does not establish a causal production implementation.

## Interpretation and limits

The controls and rivals are deliberately simple positional alternatives, not an exhaustive search over implementations. Exact agreement is observational evidence, not proof of the NOAA implementation, causal mechanism, or original production code. `cases.csv` is derived from the same decoder and published-release extraction as the existing replay; the frame integrity checks do not independently validate ecCodes interpretation, station linkage, quality flags, or the releases. Excluded and conflicting cases could change a broader conclusion. No temporal correction precedence is inferred from suffixes, and this analysis does not reconstruct a complete bulletin history or infer a correction policy. Releases and cases are clustered and duplicated, so these counts are not confidence intervals or independent trials. The nine complete flat disagreements remain counterexamples to a universal model and should not be silently removed.
