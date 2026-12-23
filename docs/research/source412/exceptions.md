# Exceptions in the December Source 412 comparison

This diagnostic examines the 118 unresolved identified station-minutes and the three shifted-primary misses in the December 21 release described in [the worldwide study](world-sigma.md). It reads the retained `cases.csv` from that study; it does not re-decode BUFR, re-read the release, establish which version NOAA received, or infer the cause of an exception. These records remain unresolved or misses under the original criteria.

| Original status | Station-minutes | Candidate rows | Areas | Predicted wind missing | Published wind missing |
|---|---:|---:|---|---|---|
| Conflicting predictions | 77 | 85 | Brazil | Both components in all 85 | Neither in 71; direction in 8; speed in 3; both in 3 |
| Identity | 20 | 20 | Angola 19; Brazil 1 | Both in all 20 | Neither in 1; direction in 1; speed in 2; both in 16 |
| Incomplete input | 4 | 4 | Brazil | Both in all 4 | Neither in all 4 |
| Incomplete output | 17 | 17 | France 11; Brazil 6 | Neither in 7; speed in 4; both in 6 | Direction in 4; speed in 11; both in 2 |

Rows represent candidate frame occurrences, not independent station-minutes; eight conflicting keys have multiple candidate rows. Each of the 126 candidate rows lacks at least one of the four values needed for a complete predicted-versus-published wind pair. In the incomplete-output group, 11 rows have equal direction values where both are present; their missing speeds prevent a pair comparison. Equality of a single component does not establish a match.

The 19 Angola identity keys involve station 66104 (18 minutes) or 66390 (one minute), each repeated in its frame. The Brazilian identity key has station 86705 and a missing donor ID (zero). The original comparison rejects repeated IDs anywhere in the frame even when timestamps differ. This is a conservative identity rule, not evidence that these records are necessarily erroneous.

All three shifted-primary misses concern Brazilian WMO station 86971 on December 16 at 13:00, 15:00 and 17:00 UTC. In each frame the predicted and published temperature/wind triples differ; the original comparison also found no equal primary or eligible code-9 statistic triple elsewhere in that frame. The named station's own primary triple is incomplete in the first two, and differs from the published triple in the third. The first two predictions come from station 86820, and the third from station 81812 in a corrected bulletin. These observations do not identify the publication's actual source or prove an indexing implementation.

## Reproduction

Run the original comparison and use its retained output as described in [the worldwide replay](world-sigma.md). For the results examined here, `cases.csv` has SHA-256 `2b17634c689659e3fcf84449e15248a402a9fe8d850a9dc34530ce4c4eee1da7`. The command below creates a new local JSON file containing every exception candidate, missing component, frame identity counts and each primary miss. It refuses to overwrite an existing output. Keep this derived observation data outside the repository.

```sh
.venv/bin/python -m research.station.sigma_exceptions \
  ../titanskies-data/sigma412/world/december-results/cases.csv \
  ../titanskies-data/sigma412/world/exception-diagnostic.json
.venv/bin/python -m pytest -q tests/research/test_sigma_exceptions.py
```

Counts inherit all decoding, release matching, flag, and version-selection limitations of the source comparison. Frame-level ID counts are derived from the case rows, including rows without a publication, and do not by themselves resolve repeated-ID ambiguity. The result is a retrospective description of these inputs, not an archive-wide rate.

## Brazil and Competing Bulletin Versions

The original three misses remain misses. A separate search in the retained GDAS ISAI01 SBBR observations found an exact alternative on **all four fields** at each of those timestamps. Temperature, speed, direction and station pressure agree simultaneously. The candidate stations are the two donors predicted for 86971 by the observed original and corrected rosters. Both rosters occur together at 18 UTC on December 16. The retained hourly containers do not supply both versions at the three disputed hours.

| December 16 UTC | Donor predicted by sampled frame | Exact GDAS match | GDAS bulletin suffix | Named station matches |
|---|---:|---:|---|---|
| 13:00 | 86820 | 81812 | CCC | No |
| 15:00 | 86820 | 81812 | CCC | No |
| 17:00 | 81812 | 86820 | No suffix | No |

This suggests a version-selection explanation. GDAS is a processed representation. A simultaneous four-field match does not establish that the alternative bulletin had the hypothesized order or that NOAA received or selected it. Test for both versions in adjacent arrival hours as coverage grows.

### Sensitivity Across the Retained Months

Run `.venv/bin/python -m research.station.sigma_brazil "$X" "$DEST"` with the [trace projections](trace-replay.md), both part directories and a new destination. Check the generated Brazil.lean from the lean directory with `lake env lean` and the absolute file path. Each publication time enters once per edition. Require a single complete GDAS quartet for each of the three stations after collapsing identical numeric repeats. Multiple distinct candidate vectors remain unresolved.

| Edition | Published keys | Incomplete output | Missing or conflicting candidate | Incomplete candidate | 81812 | 86820 | Named 86971 | None of three |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| December 18 | 3,612 | 1,028 | 7 | 1,670 | 177 | 65 | 56 | 609 |
| December 21 | 3,643 | 1,030 | 7 | 1,672 | 192 | 71 | 57 | 614 |

The kernel verified 263 distinct publication-time and value combinations matching one candidate donor while excluding the other and the named station. It checks integer conversions and exclusivity among the three supplied quartets. The two donors were chosen retrospectively. They account for only 263 of 934 complete comparisons in the later edition. Changes in bulletin composition, candidate availability or processing may matter. The two-station rule cannot explain the entire series.

The [expanded Brazilian comparison](brazil-residual.md) examines all 614 remaining hours, including competing bulletin groups, incomplete directions and shifted-time controls.
