# Replay and verification boundaries

Run from the TitanSkies repository root. The [earlier replay](replay.md) supplies the frozen Source 412 projections, C compiler, DuckDB, Python environment, Lean and archived inputs. The NCEP build also needs the retained macOS Fortran environment and NCEPLIBS-bufr library. The fixture requires the legacy dependency extra for Python ecCodes. It rejects differences in the April station IDs, time, measurements and wind interval, then checks the Lean subset projection against the pinned values. All large outputs stay under the sibling titanskies-data/station-audit directory. Use an isolated output directory for each run. Allow disk space for intermediate sorts. Avoid concurrent DuckDB spill directories.

- Run `make lean-test` to compile the checkers and exercise synthetic failures.
- Run `bash research/station/replay.sh` to repeat the stages with the sibling archives. Keep the 39 national snapshots. Missing responses trigger a public API request and may no longer cover the same period.
- Run `bash research/station/verify.sh` to recheck the full retained certificate set. The compact evidence bundle omits those large files. Its Witness.lean file can be checked separately after building station_audit. From lean run `lake env lean /absolute/path/to/Witness.lean`.
- Check summary.csv against monthly outcomes, validation.csv for decoder drift, packet.log for the raw sample, order.log for both releases, agency.csv for clock shifts and replication.log for national checks using the positional rule. history.csv is a separate accounting of earlier files and partial releases. Generated records may overlap across editions.

## What was checked

[StationAudit](../../../lean/StationAudit.lean) proves that a three-bucket pressure search preserves the entire matching list on a tenth-unit grid. It proves separation of bounded rounding intervals and a conditional layer-sum inequality. Its executable reads every complete report in each supplied target minute. It repeats 1,425,510 release-specific queries and checks the published classifications without SQL pressure filtering. The two editions overlap. Missing unkeyed reports cannot enter this search.

[StationOrder](../../../lean/StationOrder.lean) proves that acceptance implies a valid odd one-based position and an exact match to the indexed triple. The executable checks three source tags and integer-scaled decimals from the original PSV line. Python chooses lines, forms groups and checks the station occupying each position. The local kernel witness includes the extracted bytes, exact column cells, a decimal comparison on this one positive, one-decimal example and the two decoded reports. It requires no network data. The general-purpose decoder, full CSV grammar and provenance are outside that theorem.

The raw Lean reader covers selected fields of the uncompressed NCEP NC000101 subset profile. Its width and descriptor assumptions come from the retained dictionary. ecCodes could not directly unpack the local descriptors 063000 and 063255. The April adapter preserves payload bits and replaces skipped descriptors with equivalent widths. This is a limited cross-check. It cannot provide a fully independent third interpretation of the original template.

The trusted inputs include acquisition, archive completeness, decompression, source tables, time semantics, historical identity, calibration, Python and SQL extraction, counts and certificate serialization. Compiled replay relies on Lean code generation and runtime. Kernel checks apply to the stated theorems. A successful replay does not establish a proof from compressed archives to every reported aggregate.

## What would strengthen the result

Obtain the original dissemination messages, dated WIGOS and instrument histories, release-specific transformation rules and production trace. Decode untouched bulletins under a frozen rule with an independently blinded team. Check the even-position values against repeated descriptor groups and test all supported templates. Resolve the 3,365 first-edition cases without simultaneous national corroboration. Establish a physically justified pressure envelope using independent atmospheric data. A failed gate leaves that claim open.
