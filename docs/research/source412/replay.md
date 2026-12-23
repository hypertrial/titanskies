# Verification and offline replay

From the repository root, use Python 3.12 with the locked development and research dependencies, a C compiler, DuckDB CLI, Bash, shasum and the pinned Lean toolchain. The run uses local data only. Allow space for both uncompressed station projections, the bulletin index, certificates and database spill files. The original workspace started with about 75 GiB free. Use one writer.

The sibling titanskies-data tree must contain the inputs listed in [inputs.sha256](../../../research/source412/inputs.sha256), the original rainfall-verification-v1 directory including pilot-b/reader.py, and radius/raw with 266 daily archives and matching NCEPLIBS text files. Preserve symlink targets. September 1 lacks the 18 UTC cycle. The study covers the reports that are present. A public checkout alone cannot regenerate private local evidence.

Run from a fresh working copy of the data tree. Keep prior evidence elsewhere. The script replaces derived files in ../titanskies-data/source412-v2. It never writes to the original observations.

```sh
bash research/source412/replay.sh
(cd ../titanskies-data/source412-v2 && shasum -a 256 -c MANIFEST)
```

The [runner](../../../research/source412/replay.sh) checks input digests and baseline reconciliation, extracts both station editions and builds raw bulletin projections. It compares all 36,727,646 rainfall projections to the prior NCEPLIBS digests. A separate interpreted reader checks the first 32 valid records from the 00 UTC cycle on each date (8,512 total). That selected sample shares the dictionary and does not establish accuracy for every bulletin.

Each day and monthly comparison has a checksum checkpoint. The scanner restarts by edition. SQL summaries rebuild from their inputs. Stop after any failure. A stale report can remain after an interrupted run. Only use a manifest created at the end of a successful run. Compare keyed results across runs because Parquet order and executable hashes can vary. The historical table labels refer to the December 18 baseline even after additional comparisons.

## Proof boundary

[Source412.lean](../../../lean/Source412.lean) proves integer unit identities, pair parsing in both directions, membership, preservation of repeated candidates, bounds and outcome rules. It proves completeness relative to supplied pairs. Tags 1, 3 and 24 denote hours. Tags −1, −2 and −3 denote raw temperature, speed and pressure. Each text line contains tag, published integer thousandths, proposed outcome and zero or more tag/value pairs. Negative raw values are unavailable in these encodings. Codes 0, 1, 2 and 3 mean no eligible value, uniform agreement, uniform disagreement and conflicting values. Unsupported inputs have a null verdict in Parquet.

The field checker accepted 755,574 rain and 31,197,380 weather certificate lines. Identical numerical inputs share a certificate within a month. The keyed monthly files retain the input list, report count, flags and comparison for each field. Certificate counts therefore differ from observation counts. Rain comparisons include 9,585,170 fields and other variables include 43,377,940, counting empty candidate lists. The remaining fields have explicit exclusions.

[Source412Triples.lean](../../../lean/Source412Triples.lean) proves membership in a filtered list, preservation of duplicates, absence and unique identification in the supplied search space. The executable rechecked all 708,786 selected same-time queries against lists grouped by timestamp and pressure. Each line contains an expected ID (−1 for absent, −2 for multiple), a query and candidate records. Each record contains a numeric station ID and three integer values. Pressure equality is necessary for an exact match. Retain the keyed triples-check.parquet alongside its text projection.

Trusted components include archive completeness, report identities, raw decoding, dictionary semantics, file and timestamp joins, interval interpretation, SQL bucket construction, certificate serialization and the runtime. Neither proof authenticates a station, proves the provider's source assignment or certifies the SQL summaries. The formalization covers finite supplied candidates. Tests include exhaustive short lists, duplicates, malformed inputs and report conflicts. Additional sensitivity analyses and original exclusions remain empirical.

The archived releases were previously examined. Programs sealed selected outputs before comparing them. This is a reproducibility check with shared source data. Independent human blinding and prospective confirmation remain open.
