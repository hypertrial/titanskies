# Replaying the Source 412 trace

The [results](trace.md) use the local data tree beside the TitanSkies checkout. The compact evidence archive contains the Belgian comparison, selected public notices, input hashes, reports, controls, all new order and humidity certificates and their source. It excludes the 2026 bulk archives and prior global certificate streams. Keep observational data local.

## Compact checks

Use Lean 4.35.0, Lake, Python 3.12 and the repository environment with the research and legacy extras. Run from the repository root with the restored evidence at `../titanskies-data/trace412`. Check the package's SHA-256 manifest before replay. The compiled programs read from the given files. The witness generator writes a Lean file in the data directory. Use a copy to preserve a sealed package.

```sh
set -eu
T=../titanskies-data/trace412
make lean-test
(cd "$T" && shasum -a 256 -c SHA256SUMS)
.venv/bin/python research/station/trace_wis.py
.venv/bin/python research/station/trace_compare.py
.venv/bin/python research/station/trace_models.py
.venv/bin/python research/station/trace_kernel.py
.venv/bin/python research/station/trace_certificates.py
.venv/bin/python research/station/trace_power.py
lean/.lake/build/bin/trace_412 --order < "$T/permutations.txt" | cmp - "$T/permutations-lean.csv"
for day in 18 21; do
  lean/.lake/build/bin/trace_412 --humidity < "$T/above-$day.txt" | cmp - "$T/above-$day.csv"
done
```

The Python and Lean triple tables must be byte-identical. The deliberately narrow Belgian checker rejects other layouts, failed integrity controls, duplicated or missing station keys, extra tagged humidity fields, humidity quality-code drift, changes to the expected counts and unreproduced measurements. It is a replay of a fixed experiment. For a new prospective capture use the pilot instead.

## Full reconstruction

First reproduce the [worldwide inputs](world-order.md) and [station audit](station-replay.md). The initial inventory counted 147,092 paths and 207,726,895,293 logical bytes across 34 collections, including copies. These are storage counts. The 12 pinned inputs, 266 GDAS archive digests and 138 partial-release digests have separate checks. The archived July extensions were checked for prefix consistency and matching counts. Repeated packaging, prior study outputs, satellite, fire, snow and unrelated local files do not add station observations.

| Retained input | Treatment |
|---|---|
| December 18, 2026 full GHCNh | 202,167,985 rows, 201,576,799 non-remark Source 412 fields, 106,559,802 single numeric screens |
| December 21, 2026 full GHCNh | 203,093,335 rows, 203,823,053 such fields, 107,685,670 single numeric screens |
| 138 prefixes | 34,152,976 overlapping fields in 135 nonempty projections, 16,341,320 single numeric screens. Keep release IDs. |
| Three April editions and 14 selected earlier files | Previous full-column logs show zero Source 412 fields. April archive hashes were checked. |
| [GDEX d461000](https://gdex.ucar.edu/datasets/d461000/) | 1,063 cycles, 45,075,542 NC000101 subsets. September 1 at 18 UTC is missing. |
| National records and other products | Latvia's archived notices and crosswalks, public WIS2 notices, LCD, SSOD and retained monthly files. Related sources may share observations. |
| Prior NOAA packets, impact, weather and rainfall studies | Original sources, case tables and prior checks. Do not pool duplicated bundles. |

Use an empty, absolute, private scratch path with at least 64 GiB free on a separate local volume. The complete scan uses a large transient PSV. Successful conversion discards only the new temporary copy. Keep raw inputs and archive results unchanged. A daily compressed projection has a digest for resuming. Use a new scratch path when changing inputs or code. A partial failure requires rerunning the affected stage, then all dependent stages. The month screens reject join expansion or total drift. Month partitions are local caches, not independent evidence.

```sh
set -eu
export X="$(mktemp -d /tmp/titanskies-trace.XXXXXXXX)"
T=../titanskies-data/trace412
.venv/bin/python research/station/trace_inventory.py
bash research/station/trace_fields.sh
for stage in raw prefix; do .venv/bin/python "research/station/trace_$stage.py"; done
.venv/bin/python research/station/trace_global.py 18 21 partial
for stage in order humidity contrasts reorder national residuals impact lines; do
  .venv/bin/python "research/station/trace_$stage.py"
done
.venv/bin/python research/station/trace_summary.py
```

The full recipe assumes the compact national `notices.csv` and external files are restored first. Repeat the compact checks after extracting original lines. Use the same versioned prior tree. Commands use cc, tar, DuckDB CLI, Python DuckDB 2.0.1, ecCodes 2.48.0 and NumPy. The historical compiled NCEP reference comes from the earlier replay. Source file changes use opt-in C switches, preserving default output.

## Evidence map

- `files.csv` and `collections.csv` give the pre-run inventory. `inputs.sha256` records the core pin set. Per-month `screen-*` tables preserve country, variable, report, flags present or absent, comparison status, equality and parity. `totals-*` reconcile them. Counts are occurrences, including revisions. The single-number screen accepts only one distinct numeric comparator. It cannot certify coded weather descriptors, unit conventions or duration semantics. Of 37,242 three-hour fields, 37,063 had no numeric three-hour comparator and 179 no matching reference. Of 4,962 fifteen-minute fields, 1,995 were unsupported and 2,967 lacked a reference.
- `national.csv`, `feeds.csv`, `notices.csv`, `wis-errors.csv` and the retained external pages preserve source overlap and failures. The source pages include their query links and server timestamps. The [WIS2 discovery catalog](https://wis2-gdc.weather.gc.ca/collections/wis2-discovery-metadata/items?limit=1000&f=json) led to the [Belgian](https://wis2node.meteo.be/oapi/collections/messages/items), [Chilean](https://wischile.meteochile.gob.cl/oapi/collections/messages/items), [Indian](https://wis2box.imd.gov.in/oapi/collections/messages/items) and [Uruguayan](https://w2b.inumet.gub.uy/oapi/collections/messages/items) messages. We checked payload lengths, SHA-512 notice digests, framing, supported descriptors and station/time keys. We did not independently verify every historical site mapping. Attempts for Brazil, Mexico, France and New Zealand did not yield comparable new national payloads in this run.
- `ebum.bin` concatenates 2,002 uncompressed single-subset 301150/307096 reports. `original.psv` retains raw lines, flags and other sources. `panel.csv` covers 7,488 field slots, with periods, source hashes and rivals. `models.csv` distinguishes correct values, mismatches and both directions of absence. `trace.csv` and `independent.csv` contain hour offset from December 17 UTC, station, predicted station, row presence, named triple, prediction and published triple, each in integer thousandths. After hour 71 the outcomes are deliberately unscored.
- `belgium.csv` and `belgium-exceptions.csv` concern the selected historical GDAS disagreements. `events.csv` counts single-group transitions. `contrasts.parquet` describes switches in the strict selected subset. `reorder-*` retains all input-defined permutation contrasts. `permutations.txt` carries both rosters, the new, prior, old-station-current and named triples, both publications and a claimed verdict. Numeric triples use hundredths of kelvin, tenths of m/s and tenths of hPa. The order checker validates the roster relation, distinct candidates, classification and key uniqueness. SQL supplies the time links and extracted numbers.
- `humidity-*` and `mixed-*` contain the broad floating-point screen and separate named-dew-point check. `above-*.txt` supplies edition, file, line, station, candidate, published and named temperature, published and named dew point, humidity and two flags. All five measurements use thousandths. The checker recomputes rounding and separates cases with and without a local dew point excess.
- `impact.csv` gives 24-hour sums and hypothetical deltas in thousandths. Divide a sum by 24,000 for the daily mean in published units. The lower bound adds only negative individual deltas and the upper only positive deltas. A single substitution policy may not attain all extremes simultaneously. `daily.csv` and `lcd.csv` use the newly saved NOAA files. Assumed standard time offsets are UTC+1 for Belgium and UTC+2 for Estonia and Latvia.

## Formal boundary

[Trace412.lean](../../../lean/Trace412.lean) proves that flattening ordered pairs selects the primary or secondary occurrence by quotient and parity for every list and index, including out-of-range indices. It proves the normalized stride conditional on two uniquely identified primary positions, incompatibility of distinct exact candidates, the two-hour classification equivalence and arithmetic bounds. The kernel witness embeds two Belgian reports and an original row. It checks fixed bit fields and literal column bytes. The separately compiled programs check all supplied Belgian cases, 1,151 release-specific permutation certificates and 82,990 high-humidity certificates. The earlier compiled checker independently replays 1,914,270 release-specific verdicts.

For humidity the program divides the exponent by four, encloses the order-12 exponential polynomial with remainder at most 3/13! on the unit interval, raises positive endpoints to the fourth power and requires strict separation from both half-integers. This uses exact integer arithmetic. The analytic remainder estimate and choice of formula are external assumptions. The checker rejects out-of-domain or uncertain rounding. The kernel does not prove the entire parsing program correct, the extraction complete or NOAA's algorithm equivalent to the model.

Acquisition, clocks, archival coverage, decompression, WMO tables, coordinate history, source tagging, SQL joins, certificate generation and the compiled runtime remain trusted. The two Belgian decoding paths share profile assumptions. GDAS uses a different representation. No third fully independent decoder of every template, exhaustive treatment of correction chains, or blinded team replication has been established.

## Packaging and a new capture

Run `.venv/bin/python research/station/trace_bundle.py` after the results are complete. It verifies the contents before installing a new archive and rechecks an existing archive on retry. It produces a versioned ZIP and a separate digest in the sibling data directory. Extract to a new directory. For a standalone compact replay use the included TitanSkies directory and an existing research Python environment. Replace `make lean-test` with `(cd lean && lake build trace_412)` and `.venv/bin/python` with the environment's absolute Python path. The full tests and historical replay require the original checkout and earlier data.

The optional `.venv/bin/python research/station/trace_capture.py` makes a single bounded HTTPS request to the Belgian WIS2 service for the previous 24 complete UTC hours. It preserves the response and local time separately and calls the input-only forecast generator. This is a research client of the public [Belgian WIS2 service](https://wis2node.meteo.be/oapi/). Consult the provider's metadata and distribution conditions before sharing. Only exact 13-member groups qualify for the pilot. Unsupported or incomplete pages fail. The capture records all 24 expected UTC hours and lists missing hours, incomplete rosters and competing headers as gaps. Notice times must carry a UTC offset and resolve to an exact minute. Earlier pilot manifests predate the missing-hour check. The forecast lists the copy-model predictions including its failed raw humidity hypothesis and the station-preserving comparator. The old `pilot.csv` is an exploratory projection from the retrospective workflow. Only the separate `pilot-inputs` directories represent runs without outcome reads. Neither is confirmatory.
