# Are Small Source 412 Temperatures Standard Deviations?

The Latvian UMRR observations in NOAA GHCNh are consistent with an indexing error that interleaves primary observations and statistics. The historical comparison strongly challenges the interpretation as local air temperature. A [subsequent archive search](overlap.md) recovered same-hour originals and verified direct numerical matches. The producer's calculation, the input NOAA received and the stage responsible remain open.

## Worldwide Screen

We counted 38,352,539 Source 412 temperature occurrences. The December 18 and 21, 2026 releases contribute 17,587,891 and 17,785,324 respectively. The 138 retained partial release extracts contribute 2,979,324. These overlap. The partial extracts contain no qualifying UMRR even rows. Counts include other report types and unmatched records in separate categories. The analysis is conditional on a published temperature. It cannot measure losses of entire reports.

Use the [historical order reconstruction](world-order.md) as a proxy for bulletin order. Group NCEP reports by archive date, observation minute, origin, bulletin and sequence, preserving empty weather slots in cycle and subset order. Require distinct IDs and positions, a unique station-time reference and a unique unflagged numeric FM94_1 temperature with a WMO ID. Even and odd refer to one-based positions. A deliberately narrow diagnostic selects 0 ≤ T < 1 °C and absolute named primary temperature ≥ 5 °C. These retrospective thresholds do not define errors.

| Release | Eligible even | Diagnostic | Of which Latvian UMRR | Other origins |
|---|---:|---:|---:|---:|
| December 18 | 4,806,520 | 48,258 | 48,214 | 44 |
| December 21 | 4,856,092 | 48,399 | 48,354 | 45 |
| Partial extracts | 682,865 | 1 | 0 | 1 |

Chile's SCSC ISAI05 accounts for 31 of the other 44 in the first release. A small value alone cannot identify its cause. The historical NCEP primary projection lacks the secondary statistic needed for equality testing.

## Latvia

The hypothesized interleaving places primary k at position 2k−1 and statistic k at 2k. Include every eligible even row, regardless of magnitude or wind and pressure availability. Of 62,288 odd rows in the first release, 1,056 were in [0,1) °C. The two releases share observations.

| Even rows | December 18 | December 21 |
|---|---:|---:|
| Total | 57,492 | 58,092 |
| In [0,1) °C | 57,479 | 58,079 |
| Negative | 0 | 0 |
| Unique national TDRY available | 57,035 | 57,635 |
| Published equals national | 4 | 4 |
| National agrees with named NCEP primary and disagrees with publication | 56,741 | 57,340 |
| Off tenth-degree grid with all 26 primaries present on grid | 44,939 | 45,521 |
| Previous odd row matches a different station's primary temperature, speed and pressure | 52,635 | 53,185 |
| Previous match plus national corroboration of both temperatures and named disagreement | 51,896 | 52,445 |

Use the [station study](station.md) national crosswalk, exact minute and temperature in thousandths. Shared upstream observations limit independence. The previous-row comparison excludes the first pair where the first primary is its own. All even rows lack same-key Source 412 station pressure. A copy from any of the 26 corresponding archived primary temperatures is mathematically excluded for the complete off-grid cases. Rounding upstream, other transformations and alternative inputs remain possible.

## Does the Donor Predict the Pattern?

Exploratory analysis on December 18 only. Use changes from the same hour one day earlier in both published value and proxy. Require complete data for the named station and all 13 possible donors on the same comparisons. Compare the predicted assignment to every nonzero cyclic shift. Recompute Pearson correlations dropping every contrast touching each ISO week in turn, including lagged inputs.

| Response and hourly proxy | Pairs | Predicted | Named | Best other rotation | Omit one week range |
|---|---:|---:|---:|---:|---:|
| Temperature, absolute one-hour temperature change | 44,174 | .335 | .104 | .101 | .327–.341 |
| Wind speed, speed level | 47,044 | .616 | .347 | .360 | .605–.621 |
| Wind direction, absolute circular one-hour change with wind | 45,339 | .142 | .050 | .041 | .137–.149 |

The predicted station ranks first for all three. These are correlated, selected observations. The ranges measure sensitivity, not confidence. Hourly proxies cannot reconstruct ten-minute dispersion. Other variability measures could behave similarly.

## Direct Raw Evidence and a Falsifiable Test

Two public WIS2 caches yielded 308 objects, 106 distinct BUFR frames after byte deduplication and 56 distinct hours during December 20–23. Preserve retransmissions and corrections. In all 2,756 subsets the second occurrence block follows a −10 minute period and [WMO 0-08-023 code 9](https://codes.wmo.int/bufr4/codeflag/_0-08-023), the N−1 standard deviation estimate. The block contains pressure, wind direction, wind speed, air temperature and relative humidity, then the missing statistics code. The label alone cannot certify the arithmetic performed on the original sensor samples.

For example, at 01 UTC December 20, station 26422 has primary 4.1 °C, 3.6 m/s, 164°. The second block encodes **273.17 K**, 0.6 m/s, 4°. Subtracting the ordinary absolute-temperature offset predicts **0.02 °C**, 0.6 m/s, 4° at position two, station 26229. Its own primary is 3.6 °C, 3.3 m/s, 151°. A genuine spread is unchanged by translating the temperature scale. The subtraction is a proposed publication operation. An upstream offset convention or encoding defect also needs investigation.

The latest station snapshots end December 19. Of 728 frozen predictions, 672 are beyond file coverage and 56 lack a file for 26421. **Zero scored.** All predictions agree across captured versions and differ from every available same-hour primary triple. Of these, 661 identify one statistic station within the captured roster and 67 match multiple stations. Report collisions even if the numerical prediction succeeds. Compare exact station, UTC, report, source, flags and all three values. Retain missing, duplicates and competing results. The local forecast SHA-256 is `9161bbc2ca894b67fcde25938b1d184b1a5f8b64e0b76765e646059a5ac34854`. There is no independent timestamp. Future matches would establish numerical reproduction conditional on these messages, without identifying a particular software component.

## Verification and Replay

[Lean](../../../lean/Sigma412.lean) proves translation invariance of centered sums of squares, parity arithmetic, the candidate temperature interval and grid exclusion. The compiled checker reads the fixed December 2026 version-16 template 307096 using explicit offsets and validates roster, time, code and window. Its output agrees byte-for-byte with ecCodes. The historical checker validates supplied integer rows and counts predicates. These executions depend on the compiler, extraction, table interpretation, fixed layout, archive integrity, joins and completeness. Neither the parser nor NOAA's algorithm has an end-to-end proof.

Use the [trace projections](trace-replay.md) in X including part18, part21, partpartial and raw monthly parquet. Preserve the local sigma412 directory. Use a fresh directory S for a new run. Cache listings expire. Replay the original by copying its six XML listings, objects.csv and corresponding binary objects into S and skipping acquisition. Keep the original frozen script with the manifest. The later scoring revision adds collision lists and leaves predictions unchanged.

```sh
set -eu
D=../titanskies-data
P=.venv/bin/python
L=lean/.lake/build/bin/sigma_412
make lean-test
$P -m research.station.sigma_census "$X" "$S/global"
$P -m research.station.sigma_history "$D" "$X" "$S"
for ed in 18 21; do "$L" history "$S/history-$ed.txt"; done
$P -m research.station.sigma_specificity "$S" "$X"
$P -m research.station.sigma_cache "$S"
$P -m research.station.sigma_raw "$S" "$S/raw"
"$L" raw "$S/raw/frames.bin" > "$S/raw/lean.txt"
cmp "$S/raw/lean.txt" "$S/raw/ec.txt"
$P -m research.station.sigma_predictions freeze "$S"
$P -m research.station.sigma_predictions snapshots "$S/noaa"
$P -m research.station.sigma_predictions score "$S" "$S/noaa"
```

For a subsequent release retain the frozen directory and run only the last two commands with a fresh snapshot directory. The decoder deliberately rejects other dates outside December 2026 or changed layouts.
