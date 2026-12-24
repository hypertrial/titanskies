# Natural Roster and Width Challenges

This retrospective test compares adjacent hourly messages from the frozen December inventory with the same bulletin identifier, origin and correction suffix. It uses every uniquely identified pair that meets the rules below; publication outcomes do not choose the pairs or donors. The inventory is partial, so the results do not identify NOAA's processing code or the complete set of versions NOAA received.

For each target present in both messages, the positional prediction uses the target's current subset index to select the corresponding flattened occurrence in the current message. The counterfactual takes the donor station and occurrence selected by the **preceding** message and reads that same station and occurrence from the **current** message. The named control reads the current target's primary occurrence. This comparison changes the routing while holding current values fixed. If the prior donor or occurrence is absent, it is excluded rather than imputed.

The pairs must have exactly one retained frame per family, suffix and hour, unique nonzero station IDs, a single observation minute matching the bulletin header, and one or two occurrences per subset. Duplicate versions and invalid pairs are excluded. Mixed-time frames cannot be assigned a pair and are counted separately. Scoring requires a single retained target frame in the census and complete temperature, speed and direction values from Source 412, FM94_1, the matching WMO ID, with blank flags. Values use integer thousandths, including negative values. All three predictions must be complete. Source 413 and incomplete or flagged cells are excluded, not treated as zeros. The quartet's pressure is retained in the case records but is not part of the score.

The pinned raw frame inventory supplies headers; the pinned replay must agree on every frame hash and row, while the pinned census and original-edition join establish the observation and source fields. Replay is an independent decoder of the same selected inventory, not an independent transmission inventory. A frame outside that inventory or excluded as mixed-time may supply an alternative. The use of a single retained frame per target does not prove a unique NOAA receipt.

| Retained adjacent pair disposition | Count |
|---|---:|
| Same-family and suffix hourly groups | 1,491 |
| Ambiguous frame versions | 162 |
| Invalid identity or width | 192 |
| Eligible pairs, roster changed | 554 |
| Eligible pairs, roster unchanged | 583 |

Across eligible pairs, 6,365 common targets are considered. The sequential exclusions are no publication 5,306; multiple or different retained target frames 483; nonnumeric or non-412 published triples 234; absent prior donor occurrence 8; incomplete candidate prediction 28. This leaves 306 comparable target triples. Roster changes mean any insertion, deletion or reordering. Width change means a width difference for at least one common station. No eligible adjacent pair has a common-station width change; consequently this sample supplies **no width-change test**.

| Comparison | Cases | Current positional match | Prior donor match | Named match |
|---|---:|---:|---:|---:|
| Changed roster and changed donor/occurrence | 102 | 102 | 0 | 37 |
| Changed roster, same donor/occurrence | 25 | 25 | 25 | 24 |
| Unchanged roster and widths | 179 | 179 | 179 | 48 |

The first row contains 65 cases where only the current positional prediction matches and 37 where it ties the named control. The prior-donor counterfactual differs from the publication in all 102. The unchanged-address rows are controls, not independent confirmations: prior and current predictions are identical by construction. Repeated stations, hours, and messages are correlated; the counts are descriptive, not a significance test or an error-rate estimate. These comparisons do not distinguish a positional production defect from other explanations involving selection, versions, or source provenance.

The generated Lean file contains 306 examples checking the supplied prior and current width-prefix address arithmetic and all three supplied prediction-versus-observation comparisons using `decide +kernel`. It does not authenticate the input, decode the BUFR bytes, bind the asserted numeric vectors to bytes, prove roster completeness, or establish which message NOAA used. Python enforces the pinned input hashes, replay agreement, joins and source filtering; the kernel checks are conditional on those supplied facts.

Run from the repository root with a fresh output directory under the local data tree:

```sh
.venv/bin/python -m research.station.challenge_order \
  ../titanskies-data/sigma412/world/falsify/review.atrYVw \
  ../titanskies-data/sigma412/world/falsify/review.atrYVw/census \
  ../titanskies-data/sigma412/world/next/decisions/21/joined.json \
  ../titanskies-data/sigma412/world/next/falsification2/natural-run
(cd lean && lake env lean "$(realpath ../../titanskies-data/sigma412/world/next/falsification2/natural-run/Natural.lean)")
.venv/bin/python -m pytest -q tests/research/test_falsify_challenge_order.py
```
