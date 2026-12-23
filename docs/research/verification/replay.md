# Reproduce the two audits

Use the repository root, Python 3.12 with the locked research and development extras, the pinned Lean toolchain, DuckDB CLI, a C compiler and a POSIX shell with pipe failure detection. The archive is local. Code alone does not include the observations. These commands do not publish anything.

## Fire

The extraction command prints a policy directory and scan count. Use the printed directory as ROOT. Use fresh output directories for different cohorts. Avoid simultaneous writers. A complete day has a JSONL batch and checksum. On resume the extractor verifies both the batch and the raw source hashes. The replay records daily batch hashes in summary.json. After regenerating batches or using an older summary without these hashes, rerun research.fire_exact before research.fire_evidence. A failed extraction must be fixed before running the checker.

```sh
make lean-test
D=../titanskies-data/verified
set -- .cache/fire/fresh/may-*/backfill.jsonl ../titanskies-data/goes19/week-*/backfill.jsonl
.venv/bin/python -m research.fire_inputs "$D/goes" "$@" --workers 4
# Set ROOT to the directory printed above.
.venv/bin/python -m research.fire_exact "$ROOT" "$@"
.venv/bin/python -m research.fire_evidence "$ROOT" "$@" --blind "$D/blind"
```

Receipts use a sibling files directory. Keep both May directories and all thirteen weekly directories. Earlier partial downloads overlap these slots. The inventory rejects duplicate slots. For the independent daily-boundary sample, run `tests/research/blind_fire_probe.py` with the project interpreter before comparing results. Save preexisting sealed results elsewhere before repeating a probe.

Run the following on a fresh acquisition tree only. The first command performs public network reads. Omit it for archived confirmation data. The baseline uses the original v2 decoder and Z3 path. Download receipts alone contain no comparator.

```sh
.venv/bin/python -m research.fire_confirm
.venv/bin/python -m research.fire_baseline
C="$D/confirmation"
.venv/bin/python -m research.fire_inputs "$C" "$C/v2.jsonl"
# Set CONF to the new policy directory printed above.
.venv/bin/python -m research.fire_exact "$CONF" "$C/v2.jsonl"
.venv/bin/python -m research.fire_evidence "$CONF" "$C/v2.jsonl" --confirmation
```

The exact checker consumes inclusive scaled integer bounds in this order — minimum, maximum, sum, then one pair per pixel. Missing extrema use the outer attainable bounds. An absent mean uses the full sum range. The FIRE1 input carries the common scaling implicitly, so numerical values in those lines cannot be interpreted as physical units in isolation. Keep original files and receipt hashes. A timeout, malformed record or failed command invalidates that run. Recheck the binary hash before combining results.

## Rain

The station release must have SHA-256 `5d638bac51b4745fca1341edec0cad770ec8a0a3c05613a120d89780a6c464a6`. The output of scan.c must match the pinned field export, including duplicate occurrences, in source order. The SQL compares all eleven projected columns as a multiset.

```sh
set -o pipefail
D=../titanskies-data/verified
R=../titanskies-data/rainfall-verification-v1
A=../titanskies-data/observations-20261221/stations/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz
mkdir -p "$D"
shasum -a 256 "$A"
cc -O3 research_notes/source-412/fields/scan.c -o "$D/scan"
cc -O3 research_notes/source-412/fields/coverage.c -o "$D/coverage"
tar -xOzf "$A" | "$D/scan" | cmp - "$R/fields/source.psv"
tar -xOzf "$A" | "$D/coverage"
(cd "$R" && duckdb -bail -csv < ../../titanskies/research_notes/source-412/fields/reconcile.sql)
.venv/bin/python -m research.field_audit "$R" "$D/rain-checked"
.venv/bin/python research_notes/source-412/verify.py "$R/analysis/extended.csv"
(cd .. && titanskies/.venv/bin/python titanskies/tests/research/blind_rain_probe.py)
(cd ../titanskies-data/noaa-final/packet/monthly && python3 -B verify.py)
```

The two rainfall probes use shared archived measurements. The threshold comparison accepts the retained completeness flag. The other-variable probe counts source codes on the same station record. Co-occurrence alone cannot establish an assignment error. See the [original methods](../../../research_notes/source-412/APPENDIX.md) for collection limits and decoder assumptions.

For the separate confirmation census use the December 21 edition, never the December 18 baseline. The dates-only mode checks dates across the release and parses source codes only for December 21.

```sh
tar -xOzf "$D/ghcnh-20261221.tar.gz" | "$D/coverage" --dates-only
```

For the preserved statistical controls, run the archived analysis/stats.py, controls/rotate.py and history/confirm.py in an isolated copy of the rainfall release with its relative data links preserved. Compare thresholds, blocks, bounds, windows, strata, omit, rotated and witnesses CSV files byte for byte with the pinned tables. Original release files should stay unchanged.
