# Bettong 3 Comparisons

Use the [private study guide](../../../research/source412/STUDY.md) for new investigations.
These retrospective checks compare retained Source 412 extracts. They cannot
establish complete acquisition, exhaustive candidate coverage, production cause
or independent attestation. Keep the existing [replay procedures](replay.md)
and the project's pinned Bettong environment unchanged.

Run from the TitanSkies root with `PY` set to the absolute path of a separate
Python 3.12 interpreter with the locked Bettong 3.0.0 wheel and PyArrow. Verify the wheel against a trusted digest first. Keep inputs and
outputs outside the checkout. The synthetic test needs no private data.

```sh
"$PY" -B -m unittest research.source412.test_bettong_witness
"$PY" -B -m research.source412.bettong_witness ../titanskies-data/station-audit
```

The second command requires the pinned July station file, packet.csv and
packet.tsv. Both parsers check the original tokens against the declared
conversions before comparing the two candidate reports. The three-field match
uses temperature, wind speed and station pressure. Sea-level pressure is a
separate control. Differences are published minus report in tenths of °C,
m/s and hPa. This frame alone cannot establish uniqueness across the archive.

## Other Private Diagnostics

Run each script with `"$PY" -I -B research/source412/SCRIPT.py` followed by
the arguments below. Use a private directory with a restrictive umask and new
output paths. Check the exit status before consuming stdout. Retain the source
pins and independently authenticate results before reuse.

| Script | Positional arguments and scope |
| --- | --- |
| bettong_triples | Source directory containing both triples-check projections, then a new JSONL path. Counts occurrences in the supplied pressure buckets. |
| bettong_order | Directory containing MANIFEST, weather files and weather.parquet, then the pinned reference.parquet cohort. Capture ordered JSONL from stdout. |
| bettong_daily | Directory containing selected.jsonl, days.parquet and reference.parquet, paper tables directory, ordered JSONL path and its independently trusted SHA-256. |
| bettong_editions | Directory with the two July prefix samples and their CSV projections, then a new receipt directory. Save the manifest printed to stdout. Coverage is one station. |
| bettong_latvia | New JSON output path. Pin the adjacent bettong_inventory.py helper too. Requires the sibling titanskies-data and publications trees. |
| bettong_osaka | No arguments. Uses retained paper tables for conditional substitution and forecast comparisons. |

Agreement between two formats from one decoder leaves that decoder as a
shared dependency. Separate raw reconstruction and independent review remain
necessary. No command here promotes a finding or changes the published record.

## Rechecking source identity and occurrences

Use `research/source412/bettong_inventory.py` to reconcile the historical ledger with retained inputs.
Validate subsequent provider receipts with `bettong_provider.py`, passing any retry logs as positional
arguments. Only a transport timeout without a completed digest can be retried. Preserve all original
attempts. A successful current retrieval cannot establish a historical transfer date or mirror.
Keep the unavailable September 1 18 UTC GDAS cycle explicit.

The December 18 census in `bettong_census.cpp` streams the concatenated station tables and emits the
three measured fields. Compare every output byte and count to the pinned projection. Older editions
with multiline remarks require their own reader. The bounded `bettong_bufr.py` traces selected July
subsets to the pinned bulletin using a separately implemented interpreter with a shared DX dictionary.
The broader NCEPLIBS check compares each daily occurrence to its original projection. These checks
have shared dependencies and distinct scopes.

For Table 2, `report_witness.inputs(folder)` returns a canonical declaration, pinned sources and two
reviewed programs for the installed `bettong.reports` API. Retain the declaration hash independently.
Use a fresh private store and ledger. Freeze, commit, require a separate verifier to recheck the candidate,
then export and replay in a disconnected environment against the checked head and bundle digest.
The three leading columns must match together. Sea-level pressure is a control. The witness alone
cannot identify a unique alternative in a larger population.

For Table 1, use raw source order within each dated projection to identify an observation. A database
row number without an explicit order can change when a partition spills. Preserve occurrences even
when several rows have the same station and values. Reconcile all source ordinals, include incomplete
candidates, exclude the target station and search each target at −1440, 0 and +1440 UTC minutes.
A blocked projection must never be repaired by assigning an occurrence from its measurements.

### Reproducing the coverage audit

Keep three counts separate when rebuilding the study. A station file can have
physical lines inside a quoted remark. The census counts logical records. A
single record can contain several Source 412 fields. The search target is one
record with three fields meeting the published rules.

1. Authenticate the dated archive, station-member order, table headers and
   the independent field projection before using station-file and record
   ordinals. Check all 53 source columns. Quoted station names, doubled
   quotes, escaped quotation marks in remarks, embedded delimiters and
   multiline remarks are present in historical material. Check the original
   record count separately from the line count.
2. Count each focused record once. First classify missing fields, then
   field eligibility, distinct native identities, flags and wind period.
   For eligible triples, count zero, one, two or three disagreements.
   Keep the underlying field reasons separately. Compare the selected
   multiset in both directions, including exact values and coordinates.
3. Reconcile every underlying weather subset to either its exclusion mask
   or one ordered projected occurrence. A report lacking a measurement
   remains in the frame. Verify every source row is consumed exactly once.
   Keep the missing September 1 cycle explicit. An empty shifted minute
   is a coverage observation and cannot rule out an unseen report.
4. Compare the issue dates separately. The May 2 projection uses FM12 for
   the three focused fields. Applying the December FM94_1 filter would
   incorrectly discard the May cohort. In cross-edition comparisons, keep
   duplicate payloads and compare the reports using station, native ID,
   timestamp, field values and flags. Ordinals identify source positions
   within one edition only.

The development API for a reviewed projection requires independently
authorized identities, an externally pinned review and a fresh recount.
Coverage version 2 requires counts for mutually exclusive reasons at the
same level as the projected occurrences. A matching receipt authenticates
what was reviewed. A complete raw replay must still repeat the extraction
and controls from authenticated original objects.

### Reconcile the December 18 projections

Run the following checks separately in private directories. Use absolute
paths, DuckDB 2.0.1 and Python 3.12. Obtain the expected SHA-256 values
from independent records before starting. Retain the output only on success.

```sh
python research/source412/bettong_target_audit.py "$CENSUS" "$WEATHER_PARQUET" "$TARGETS" "$SCRATCH"
python research/source412/bettong_candidate_audit.py "$LOCATIONS" "$LOCATIONS_SHA256" "$WEATHER_DIR" "$LEFT" "$RIGHT" "$CANDIDATES_SHA256"
```

The target audit pins the historical census, weather table and selected
targets. It checks all ten months, including physical record identity across
months and the complete distribution in the historical triples CSV. Allow
2.1 GB for the DuckDB buffer limit and 1.7 GB of temporary space plus runtime
and filesystem overhead. The candidate audit uses the ordered daily weather
files and the independently pinned location receipt. It compares both
projections, including repeated reports and missing measurements. Neither
check reopens the original BUFR archives. Keep independent raw decoding
and authenticated source checks as separate prerequisites for production.

### Link the December 18 checks before searching

The private retrospective adapter `research/source412/bettong_weather_bridge.py`
takes the complete archive replay receipt, weather Parquet and daily weather
directory. Each filename selects a daily stream. The next physical Parquet
row must reproduce the next line of that stream, including its text fields,
pairs, numeric sentinels and terminator. All 266 streams must end exactly.
This requires enough open descriptors for the daily files, receipt and Parquet.

`research/source412/bettong_evidence.py` links the archive, census, locations,
weather and both projection audits. Its frozen historical mode requires
the exact December 18 receipts. The operator must obtain the manifest digest
independently, including the verified bridge digest. Use `bound_search` with
the projection directory, a fresh private destination, receipt paths, operator
session and that digest. Keep the confirmed outer ledger head separate from
the projection candidate head. A projection recount alone cannot establish
raw acquisition or authorize promotion. Preserve failed attempts separately.

### Private raw-source transfer

Use `bettong_sources.sources(data, forecasts, ledger)` to map the 492 provider
objects in the frozen retrieval CSV to their digest names. Pass both return
values to the installed `bettong.source_transfer.export_sources` with an
independently verified manifest hash, a new destination in a private directory,
an absolute monotonic deadline and a reservation callback backed by an
enforced storage limit. Retain the reservation through reconciliation of the
actual allocation. Keep all failed stages. A retry verifies an existing
destination in full. Planning the mapping checks metadata only.

For disconnected decoding, give `bettong_archive_replay.py` the private
digest directory as its archives argument and supply both `--portable-ledger`
and `--manifest-pin`. Do not supply alternate roots. The process needs the
installed Bettong package, the pinned inventory, the archive reference, the
locations table, the weather comparison files and the decoder runtime. Allow
enough descriptors for all 492 sources, the manifest and normal process I/O.
Deny writers throughout verification. Every raw object is checked before and
after decoding. Each of the 266 archive names must agree with the digest
in the separately pinned inventory. This stage verifies weather occurrences
and coordinates. It cannot certify the other studies or promote a result.

The coordinate decoder source is `research/source412/bettong_locations.f90`.
Build it against the NCEPLIBS-bufr 4-byte library and its matching Fortran
module directory. The decoder emits original message, subset and identity
mask before excluding any report. The earlier weather-only decoder omits
these coordinates. On macOS, stage the linked runtime libraries privately,
resolve runtime paths relative to the loader, sign the resulting executables
and verify their hashes against `bettong_archive_day.py`. A changed runtime
requires a new reviewed binding and fresh qualification. Do not replace
binaries inside a frozen candidate.

### Reconstruct the December 18 station census

Build `bettong_census.cpp` as a C++17 executable. The `--members` mode records
each table's ordinal, original byte length and station identifier, including
embedded remark newlines and original line endings. Preserve literal case,
hyphens and underscores. Verify the executable, source and extractor against
the pins in `bettong_census_replay.py` before using this frozen route.

The independently generated member index starts with the archive directory.
Each subsequent line records its one-based archive ordinal, exact provider
filename, entry type, byte length, header SHA-256 and final newline marker,
separated by tabs. The frozen archive contains no header-only station file.
A replay must match the full index in order and reproduce both the complete
census digest and the source-field log. The decoder compares the station text
on every row. It cannot establish that two station identifiers describe the
same physical site.

For a retained input, call `bettong_census_replay.replay(archive, reader,
index, deadline=deadline)` with canonical absolute paths. For a verified
transfer use `replay_portable(directory, ledger, trusted, reader, index,
deadline=deadline)`. Both compute the census digest as the data streams
through the reader. Neither needs a second stored copy of the census.

The private `bettong_table1.investigate` diagnostic joins these checks to
fresh weather decoding, source positions, candidate and eligibility audits,
then the installed population search or a separate verifier recount. Run
each role in its own supervised process. Pass the independently established
manifest digest and the remaining absolute deadline. Keep the operator and
verification outputs separate. This path compares one fresh raw decoding
against historical projections. Independent raw readers, production
attestation, promotion and disconnected release verification remain separate
requirements.

### Replaying the local Table 1 comparison

Launch a fresh interpreter with the pinned installed package, read-only
operator directory, verifier ledger and retained inputs. Deny network access.
Use the same monotonic deadline from the first reader, including role handoffs.
Pass a new private output directory to `bettong_table1.investigate`. Supply
the original operator, the independently trusted manifest digest and both
keyword arguments below.

```python
verification = (verifier, operator_run, candidate_head, lifecycle_head)
replay = (verification_file, trusted_verifier_head)
```

Obtain the three heads from the participants' independent receipts. A digest
read only from the file being checked cannot authenticate it. The adapter
repeats source checks and selection audits, then asks the installed package to
recompute the population search and compare the verifier event. Require the
returned `replayed_verification_head` to match the trusted head, successful
supervisor completion, unchanged inputs and empty scratch. The original
verifier ledger remains read-only. This diagnostic reports `portable=False`
and `qualified=False` because replay still needs the retained local sources.

### Challenging the readers

Compile `bettong_station_second.c` as C11 with POSIX.1-2008 interfaces.
Independently pin the executable, C source and `bettong_station_stream.py`
as `reader`, `source` and `feeder`. Each entry records `bytes` and `sha256`.
Pass this mapping as `assets` to `bettong_census_replay.second_census` with
the same station archive, ordered member index and absolute deadline. The
separate archive traversal checks the header and member boundaries while
feeding the C reader. Discard streamed results on any failure, including a
late failure at archive EOF.

For an authenticated weather cycle, `bettong_weather_second.rows` yields each
original message offset and a line containing the message ordinal, subset
number, exclusion mask and weather payload. Consume the entire iterator
alongside the first decoder, checking both streams end together. The second
interpreter reads bits directly using a shared pinned descriptor dictionary.
It supports the frozen uncompressed NC000101 template. Unsupported profiles
or ambiguous field selection require investigation. Keep missing reports,
incomplete measurements and excluded identities separate.

To compare both weather decoders, add `--second-table /absolute/path/to/table.txt`
to the archive replay command. Use the reviewed DX dictionary. The worker reopens
each archive and checks the second cycle payload against the first before decoding.
Check `second_table_sha256` on the overall receipt and every day. Both reads use
Python's tar implementation. A passing comparison establishes neither independent
acquisition nor full production attestation. Without this option only the first
decoder runs.

### Binding both readers to Table 1

Use `dual=DualReaders(reader, assets, table)` in every call to
`bettong_table1.investigate` for the operator, independent verifier and local
replay. Pin both station programs, the feeder, the table, both weather decoders,
the interpreter and dependencies outside the working directory. Supply the
same externally approved manifest digest to all three roles. Recompute that
digest for a new investigation before decisions. The new
`source412.raw-comparison/2` binds the historical comparison, the second
station census and the dual weather receipt. It excludes only the varying
weather worker count and elapsed time from the weather digest. A legacy
version 1 receipt cannot authorize this mode.

For reviewed replay also pass `review=Review(reviewer, review, digest, evidence)`
with the authenticated review/2 bytes, independent review digest and evidence
mapping. Keep the existing verifier ledger read-only. Check both the raw receipt
and the returned `reviewed` projection receipt. Its `raw_recomputed` field
describes the Bettong projection check alone. The adapter runs the raw checks
separately. Keep the original receipts and use a new directory after any failure.
The comparison still uses retrospective target selection and retained local
inputs. It does not authorize promotion, disconnected replay or publication.

For a supervised dual-reader diagnostic, `overlap=True` starts the two
station passes in sequence alongside the weather pool. The default stays
serial. Select `workers` from 1 through 6 after reserving the combined
process and scratch budgets. Use the same absolute deadline for both branches.
The supervisor must independently enforce hard termination and reap the
station subprocess groups and nested weather workers. Cooperative cancellation
alone cannot enforce those limits. Measure the combined `readers_wall` once.
The individual branch durations overlap. Both branches must succeed before
the remaining audits or search can start.

An optional `Inputs.census_gzip` carries a trusted `CensusGzip(size, sha256)`
for a compressed census. Pin the encoded file separately and provide it as
`Inputs.census`. The uncompressed content must still match the historical
digest and length. Reserve for DuckDB spill, memory and validation passes.
