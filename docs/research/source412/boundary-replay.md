# Replay the Production-Boundary Study

Use Lean 4.35.0, Python 3.12 with the research and legacy extras, curl and OpenSSL. Run from the repository root. Read the [scientific scope](boundary.md), [prior extraction instructions](trace-replay.md) and [validation protocol](trace-validation.md). Keep generated observations outside Git. Set X to the directory containing the ten retained raw-YYYYMM parquet partitions produced by trace_raw. The historical commands assume the retained field projections and world-order cohorts.

## Historical and Formal Checks

Use a fresh output directory for each event run. The paths below select the retained evidence. The generated Lean inputs contain observations and stay local.

```sh
set -eu
D=../titanskies-data
B=$D/boundary412
T=$D/trace412
P=.venv/bin/python
R=$B/receivers/20261223T105444.649478Z
F=$B/envelopes/20261223T110402.579310Z
L=$B/envelopes/20261223T110813.352146Z
G11=$B/envelopes/20261223T111025.722299Z
make lean-test
$P -m research.station.boundary_belgium "$G11" "$B/belgium11.json" "$B/BelgiumReplay.lean"
cmp "$B/BelgiumReplay.lean" "$B/BelgiumPinned.lean"
(cd lean && lake env lean ../../titanskies-data/boundary412/BelgiumReplay.lean)
(cd lean && lake env lean ../../titanskies-data/boundary412/GatewayFocused.lean)
lean/.lake/build/bin/boundary_412 "$R/panel.txt"
lean/.lake/build/bin/boundary_412 persistence "$B/persistence/unchanged.txt"
(cd lean && lake env lean ../../titanskies-data/boundary412/BoundaryFinal.lean)
(cd lean && lake env lean ../../titanskies-data/boundary412/GatewayEvidence.lean)
(cd lean && lake env lean ../../titanskies-data/boundary412/GatewayTail.lean)
$P -m research.station.boundary_statistics "$F/verified.jsonl"
$P -m research.station.boundary_statistics "$L/ordered.jsonl"
```

The pinned national page came from the [Belgian 11 UTC message query](https://wis2node.meteo.be/oapi/collections/messages/items?metadata_id=urn%3Awmo%3Amd%3Abe-rmib%3Ahourly-synop&limit=1000&datetime=2026-12-23T11%3A00%3A00Z%2F2026-12-23T11%3A59%3A59Z&f=json). Live cache links can expire. Use the retained copies for replication. The focused commitment is in seal11, with named and positional forecasts in forecast/ebum11.

The panel integer vector gives IEM agreement, GDAS agreement, numeric publication, positional agreement, unique different donor, named dew point on those rows, bilateral IEM corroboration and bilateral GDAS plus IEM corroboration, in that order. The persistence checker returns a row count. Compare the count to the full baseline to detect truncation. No missing file or count discrepancy qualifies as success.

Regenerate on a working copy. The revisions and persistence commands write fixed output locations. A revision run may resume at a month only if previous results and inputs are unchanged. Stage data are temporary. Keep the 138-release inventory, including prefixes without any eligible measurements. Preserve first-run evidence separately before repeating a command.

```sh
: "${X:?set X to the monthly raw projection directory}"
$P -m research.station.boundary_receivers "$R" "$X/raw-202612.parquet"
$P -m research.station.boundary_events --raw "$X/raw-*.parquet" --targets "$D/world-order/targets-*.parquet" --output "$B/events-replay"
$P -m research.station.boundary_kernel "$R/panel.txt" "$B/events-replay" "$B/Replay.lean"
cmp "$B/Replay.lean" "$B/BoundaryFinal.lean"
$P -m research.station.boundary_gateway_proof "$F/verified.jsonl" "$B/Frames.lean"
cmp "$B/Frames.lean" "$B/GatewayEvidence.lean"
$P -m research.station.boundary_gateway_proof "$L/ordered.jsonl" "$B/Tail.lean"
cmp "$B/Tail.lean" "$B/GatewayTail.lean"
$P -m research.station.boundary_revisions compare
$P -m research.station.boundary_persistence
$P -m research.station.boundary_forecast retrospective "$T/notices.csv" "$T/original.psv" "$B/replay.json" --start 202612170000 --end 202612200000
```

## Bounded Live Collection

The optional subscriber uses paho-mqtt 2.1.0, installed here in a separate directory. A subscription stops at the requested time or 3,000 deliveries. Check subscription acknowledgments and retain disconnects as gaps. Use the printed batch paths for G, E and PILOT. Capture a clean interval, then fetch promptly before caches expire. The --focused option limits the broker to eight origin codes. The --land filter covers ISI, ISM and ISN and can omit other headers. The default download cap is 500 requests. Each run uses a new directory. No persistent scheduler is installed.

```sh
uv pip install --target "$B/mqtt" paho-mqtt==2.1.0
PYTHONPATH="$B/mqtt" $P -m research.station.boundary_capture 900
$P -m research.station.boundary_fetch "$G" --land
$P -m research.station.boundary_order "$E"
$P -m research.station.boundary_statistics "$E/ordered.jsonl"
$P -m research.station.boundary_fetch stations
$P research/station/trace_capture.py
$P -m research.station.boundary_forecast pilot "$PILOT" "$B/next-pilot"
$P -m research.station.boundary_commit "$B/next-pilot" "$E/ordered.jsonl" "$B/next-seal"
$P -m research.station.boundary_revisions snapshot https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/access/by-year/2026/psv/GHCNh_BEM00006455_2026.psv
```

The stations command retrieves the historical Belgian/IEM calibration panel. The separate trace_capture command freezes a rolling 24-hour Belgian pilot. Avoid counting overlapping windows twice. The revision collector accepts --count and --interval in seconds. A single station snapshot cannot establish absence elsewhere in the panel. Match complete PSV extracts to the frozen Belgian roster, keeping unmatched observations. The gateway outputs are field-level hypotheses per frame, with raw scaled entries in trace_wis.KEYS order. A publication mapping for the statistic slots and conflicting corrections must be locked before scoring those hypotheses. The Belgian scorer applies only to its fixed roster. It rejects malformed PSV panels and panels with no overlapping forecast key. Individual absent rows in a covered panel still count toward absence statistics. Verify intended station and time coverage separately before interpreting joint scores.

For the historical seals, the pre-review scorer is preserved locally as `$B/boundary_forecast-seal11.py` with SHA-256 `609b7c15322c4bca04f9dd44970a423be98d4ccbd16cca5bf08e256320ca156d`. Use that copy for the historical code digest only. The current scorer adds panel validation and has a different digest. Retain the original seals unchanged.

The commitment includes the input manifest, forecasts, ordered data, notification index, code and protocol hashes. It generates an RFC 3161 request locally. Verify any independently obtained response against the original commitment, a separately trusted CA and the original request nonce. Recompute the listed file digests before scoring. Never infer first-publication time from a local receipt alone.

```sh
openssl ts -verify -queryfile "$B/next-seal/request.tsq" -in "$RESPONSE" -CAfile "$CA"
$P -m research.station.boundary_forecast verify-timestamp "$B/next-seal/commitment.json" "$RESPONSE" "$CA"
$P -m research.station.boundary_forecast score-frozen "$B/next-pilot" "$PANEL"
```

The pilot remains exploratory until independent timing, a release cutoff, registration, coverage and blinded replication meet the protocol. Local digests only detect changes relative to a trusted copy.
