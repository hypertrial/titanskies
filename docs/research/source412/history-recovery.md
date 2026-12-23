# Historical challenge recovery

The pinned inventory names 37 older positional challenges at station 86971. Their observation and following hours cover 70 distinct historical containers. These windows are a search scope, not established bulletin receipt times. The current collector scheduling function includes all 70 when started with the frozen `priority_times.csv`; the ledger alone does not establish which options were used to launch an already running collector.

The first read-only reconciliation found no ledgered historical container and no recorded historical unavailability. All 70 windows were pending; no raw frames were available to verify. This is not evidence that the bulletins are absent, that their content agrees with a forecast, or that NOAA received any particular version. The output is `history5/report-final.json` in the local research data directory. Its SHA-256 is `f33eef99d03c558bb5c90ad37cfe8ef47218aa02c10bbf5559127931fd24c7af`. Re-run to a new output file as the atomic collector ledger changes; this tool does not download, acquire the collector lock or alter the ledger.

The reconciliation checks the pinned challenge and historical-transfer inventories, the table 33 definitions, and the ledger digest and size of each completed file. It scans every ISAI01 SBBR frame with the relevant bulletin day and time, retaining every suffix, distinct payload, and copy location. Each supported frame must agree between the ecCodes ranked-key decoder and a direct packed-bit reader. It records full station order, occurrence widths, the flattened address at the target, historical donor and values, and the uniquely selected earlier roster prediction if one exists. A different suffix is retained as a competing version, not silently equated with the challenge. Missing targets, ambiguous identities, missing values, unsupported profiles, other table versions, uncollected windows and conflicting versions remain inconclusive. Malformed frames or headers that cannot be associated with the bulletin are not enumerated as challenge versions. The readers share the table interpretation and the selected frame inventory; agreement does not authenticate provenance or prove NOAA's input or processing order.

```sh
D=../titanskies-data/sigma412/world
P=.venv/bin/python
O=$(mktemp -d "$D/next/history.XXXXXX")
"$P" -m research.station.decision_history \
  "$D/falsify/opposition/challenge_windows.json" \
  "$D/next/transfer-final/transfer.json" \
  "$D/inputs" "$D/falsify" "$O/report.json"
shasum -a 256 "$O/report.json"
```

The tool refuses to overwrite an existing report. Examine the status and suffix of every recovered payload and reconcile the full set after collection; a match in one version does not resolve an unsupported or conflicting version.

## Active Collection and Reconciliation

At the December 23 audit, the running collector command included the priority CSV, dates December 1–20, maximum 480 requests and 3 GiB downloaded per UTC day. The collector retained its shared cooldown. A separate read-only watcher checks changes to historical receipts and unavailability records once per minute for up to 24 hours. It writes one numbered report per changed historical state and stops once no initial windows are pending. It makes no requests. The December recovery watcher remains separate. Only start a watcher if there is no existing one for that inventory.

```sh
D=../titanskies-data/sigma412/world
O=$(mktemp -d "$D/next/history.XXXXXX")
.venv/bin/python -m research.station.decision_history --watch \
  "$D/falsify/opposition/challenge_windows.json" "$D/next/transfer-final/transfer.json" \
  "$D/inputs" "$D/falsify" "$O/watch"
```

## First December Recovery

At 21:20 UTC on December 23, the collector successfully resumed and saved the 57th of 480 December containers. The [13 UTC prediction](decisions.md) for December 16 matched a CCC bulletin at byte offset 325392 in the following hour. Four of the six initial December windows were available. The 16 and 17 UTC containers and all 70 older windows were still pending. This snapshot does not forecast subsequent collection speed.

## Second December Recovery

At 21:28:54 UTC the same collector saved container 58, `2026121616.bufr`. At byte offset 214280 it contains ISAI01 SBBR 161500 CCC. The two decoders agreed on the 11-station order, occurrence widths, positions and primary quartet for the [locked 15 UTC challenge](roster-prediction.md). Station 86971 is 11th and the positional donor 81812 is sixth. The donor matches the published 28.2 °C, 0.6 m/s, 188° and 1008.1 hPa. The named primary is 27.0 °C, 4.3 m/s, 152° and 1012.8 hPa.

This is a second retrospective recovery in the same family. The 17 UTC challenge still lacked its observation-hour container at this snapshot. The dedicated `decision_recovered` certificate generator covers the first recovery only. Reconcile all available windows with the following command and check each distinct record in the output.

```sh
D=../titanskies-data/sigma412/world
O=$(mktemp -d "$D/next/recovery.XXXXXX")
.venv/bin/python -m research.station.falsify_recovery \
  "$D/next/locked/predictions.json" "$D/inputs" "$D/five.56kKAH" \
  "$D/falsify/review.atrYVw" "$O/windows.json"
```
