# Historical wind statistics in Source 412

## Finding

In a retrospective sample of ten hourly [Iowa State IS containers](https://mtarchive.geol.iastate.edu/), **220 distinct station-minutes at 69 stations** in the December 21 GHCNh release have an exact match to the predicted donor's code-9 wind speed and direction. There were no disagreements among those comparable pairs. All 169 December 18 matches also appear in the later sample. These releases overlap.

| GHCNh area | Wind pairs | Stations | Full temperature and wind triples | Multiple statistic donors for wind |
|---|---:|---:|---:|---:|
| France | 111 | 41 | 0 | 1 |
| Latvia | 60 | 12 | 60 | 29 |
| New Caledonia | 34 | 11 | 0 | 2 |
| French Polynesia | 12 | 4 | 0 | 0 |
| French Guiana | 3 | 1 | 0 | 0 |

No observed complete primary pair in the corresponding frame equalled the predicted pair. Of the 220 cases, 218 had a complete primary pair at the named station and all 218 differed. Two lacked a complete named comparison. Matches span 136 distinct BUFR frames and 36 heading and origin combinations. In 32 cases another statistic pair in the same frame also matched. For the 160 matches outside Latvia there was no qualifying temperature in the aligned Source 412 record. This study establishes no corresponding temperature substitution there.

Of 338 distinct station-minutes with an identified publication key and a candidate secondary code-9 block in the later edition, 118 were unresolved. These comprise 77 competing predictions, 20 identity problems, four incomplete inputs and 17 incomplete outputs. Additional slots without identified publications are outside this denominator. The sample covers eight distinct UTC hours on December 16, 18 and 19. It cannot provide an archive-wide rate.

## A case that tests the mechanism

In [ISMG01 NWBB, December 16 at 00 UTC](https://mtarchive.geol.iastate.edu/2026/12/16/bufr/IS/IS_2026121600.bufr) the station order is 91574, 91570, 91592, 91586, 91577. The numbers of wind occurrences are 1, 1, 2, 2, 1. The fourth flattened occurrence is therefore the **second wind of station 91592**. The first-order statistic is [WMO code 9](https://codes.wmo.int/bufr4/codeflag/_0-08-023), the sample standard deviation estimate. The published record NCI0000NWWU for station 91586 gives exactly **1.9 m/s and 12°**. Its own primary gives 6.2 m/s and 130°. Eighteen New Caledonian matches are in mixed-width rosters. A fixed odd/even calculation misses this distinction.

The finding relates to numerical correspondence under an indexing rule. It does not show the source code, the exact message received by NOAA, the site of the first erroneous transformation or the correctness of the original sensor calculation.

## Scope and controls

The [earlier worldwide study](world-order.md) identified 14 areas with evidence of a primary-position pattern. We scanned every origin in the selected IS files, including those outside the earlier screen. The ten [frozen inputs](world-sigma.sha256) include the six from the [Latvia investigation](overlap.md) plus four December 16 hours covering other observation cycles. Of 7,845 framed occurrences, 7,483 were byte-distinct. The inventory includes 3,273 single-subset occurrences, 3,679 lacking descriptor 008023, 313 without an instantiated statistics block, seven unsupported frames and 573 decoded multi-subset occurrences representing 456 distinct frames. A further 147 items had no BUFR marker. Reading each frame by declared length recovered a 749-subset KNES frame previously split at an embedded delimiter. It lacks descriptor 008023 and adds no statistic comparisons. This screen targets repeated fields across subsets and does not test single-station processing.

The separate primary comparison found 360 exact shifted primary temperature and wind triples in the later release and three misses in Brazil. These primary matches include Angola, Belgium, Brazil, Chile and Estonia, where a secondary-statistic wind substitution has yet to be verified here. Mexico's MXBA was absent from the sample. Argentina, Antarctica and India had no definitive secondary matches either. See [all area counts](world-sigma.csv). Zero counts are inconclusive. The primary comparison has different variables and selection criteria from the earlier GDAS study.

## Checks and boundaries

The decoder uses ecCodes to retain the actual order and multiplicity of each subset. It requires the first-order block to surround pressure, direction, speed, temperature and relative humidity with a missing reset. Missing station identities retain their slots. For a roster with widths w, the predicted station at position i receives occurrence i of the concatenated stream. Primary and second occurrences are classified separately. A numeric statistic requires code 9. Conflicting candidate versions, unresolved station IDs, failures of time alignment and missing components remain outside exact comparisons. We match by WMO ID and minute, require a common published file and row, clean flags and FM94_1, and retain collisions. Counts collapse repeat frames by edition, station and minute. Country follows the GHCNh station file.

[Lean](../../../lean/WorldSigma.lean) checks the prefix count and wind pair for each matching supplied roster, and checks primary or statistic triples for matching uniform two-occurrence rosters. The kernel accepted 1,465 examples across both releases, including 389 wind checks. Examples overlap. An additional ecCodes pass isolated all 220 donor subsets and rechecked label, station and wind values. This uses the same decoding library. BUFR metadata semantics, decoding, release projections, joins, exclusions and totals remain trusted. The [specialized Latvian checks](overlap.md) go further by verifying selected byte slices.

The [independent bit replay](independent.md) and [exception investigation](exceptions.md) extend this result to twelve containers without changing the original match counts.

## Bounded replay

Use the [retained release projections](trace-replay.md) in X, with part18 and part21, and a fresh W directory under the sibling data drive. Both editions must have a populated parquet partition for every month in the decoded observation timestamps, including adjacent months. Missing partitions stop the comparison. A populated partition alone cannot establish full release coverage. The collector accepts inclusive UTC dates, limits requests and bytes per UTC day, enforces a 3 GiB disk reserve, and stores the ledger under inputs. Spacing starts at 300 seconds and drops by up to 60 seconds after every two validated transfers, with a 290-second minimum above the [published 120 seconds](https://mtarchive.geol.iastate.edu/robots.txt). Each completed transfer also starts a 120-second minimum delay. A 429 doubles spacing up to 1,800 seconds and raises the persistent minimum to 30 seconds above the rejected interval, capped at 900 seconds. An HTTP 429 without a partial file triggers up to three retries with persisted exponential cooldown and any longer server delay. HTTP 403 stops the batch and records a denial separately from missing files. Both 403 and 429 preserve server cooldowns even with a partial file. Restart once for interrupted byte accounting before resuming. A malformed Retry-After triggers a 24-hour cooldown. With a priority CSV, `--history-from YYYYMMDD` defers only earlier supplemental windows. Other failed transfers stop the batch. The replay holds the collector lock through verification. Install the [pinned tables](independent.md) to include the independent bit replay. Inspect the ledger and logs before restarting. The replay waits on the collector lock and processes the files present, so compare the number recovered with the expected number of slots. Keep generated data outside Git.

```sh
set -eu
W=../titanskies-data/sigma412/world
P=.venv/bin/python
make lean-test
$P -m research.station.sigma_collect "$W/inputs" --start 20261201 --end 20261220 --max-files 480 --max-bytes 3221225472
bash research/station/sigma_finish.sh "$W" "$X" "$W/replay" 20261201 20261220
```

For the [falsification audit](falsification-results.md), append `--priority "$O/opposition/priority_times.csv"` to the December collector command, using the opposition output directory from that audit. Use the same input directory on restart. Never start a second collector. The queue first visits the six Brazilian exceptions and 37 historical challenges, including the following hour for possible corrections. It then resumes the remaining December hours.

Out-of-range files live under `inputs/historical/` and share the request budget and cooldown. A historical HTTP 404 or 410 leaves a gap in the ledger. A restart skips that gap for the rest of the UTC day. A later restart can retry it and clears the gap after verification. The December replay excludes that subdirectory. A completed December replay says nothing about historical coverage.

During collection, run `$P -m research.station.sigma_progress "$W" 20261201 20261220` in another terminal once the ledger exists. This local process verifies and decodes each ledger-confirmed file into a separate cache. Stop it if collection is abandoned. Earlier retained files enter the ledger as the collector reaches them. The dated final command checks the exact set, sizes and hashes before and after the full replay under lock. Only the full comparison resolves conflicts across files.

For the ten-file replay use only the files in the manifest, verify their hashes, create an empty inputs/.sigma-collect.lock in the fresh directory and run the final command without its two dates. The replay uses decoded-v2 and verifies a SHA-256 receipt for each completed JSONL before reuse. An unsealed cache must agree with a fresh decode. Preserve a mismatched cache and replay in a fresh directory. Use a fresh cache when changing decoder semantics. The full April 1–December 20 window contains 6,336 hourly slots. With no interruptions the archive's published delay alone implies about 8.8 days. Actual elapsed time depends on throttling. Availability of the early months remains uncertain.
