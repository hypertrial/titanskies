# Which Bulletin Supplies Each Field?

**One precedence choice per bulletin pair can reproduce every observed numeric field in the paired sample. The data rule out several simple ways to make that choice.** The fit uses knowledge of the outcomes. It does not specify a predictive algorithm. The most important negative control also failed. December station orders did not reliably reconstruct earlier Brazilian corrections.

This is an exploratory follow-up to the [frozen falsification audit](falsification-results.md). The historical outcomes were known before these tests. The 56 hourly containers, two overlapping release scans, 4,200 supported frames and prior 15,015-message exclusion inventory define the study. Results apply only to the stated populations. A correction suffix identifies a bulletin version. It does not prove when or whether the GHCNh processor received that version.

## Reconstructing Station 86971

For each missing version, use every distinct order observed at other times in ISAI01 SBBR with the same suffix. Require the projected, identifiable GDAS stations to appear as an ordered subsequence. Select the unique shortest compatible order, abstaining on ties. The selector uses no GHCNh values. The choice of method, stations and time window was retrospective. Every source template had two occurrences per subset. Only odd positions have primary predictions in this comparison.

| December 16 UTC | Missing version | Compatible orders | Chosen order length | Target position | Predicted donor and position | Exact comparable quartets |
|---|---|---:|---:|---:|---|---:|
| 13:00 | CCC | 2 | 11 | 11 | 81812 at 6 | 3/3 |
| 15:00 | CCC | 2 | 11 | 11 | 81812 at 6 | 3/3 |
| 17:00 | Unsuffixed | 1 | 425 | 373 | 86820 at 187 | 95/97 |

All three 86971 quartets agree exactly. Excluding that station gives 98/100 across other comparable station-minutes. The 225 positive-ID primary positions include 91 absent publications, 27 incomplete publications and four incomplete donor projections. The same 103 complete comparisons occur in both editions. Do not double them. At 17:00 the two exceptions, stations 86713 and 86772, match the separate CCA reconstruction using donors 86650 and 86727 respectively. This alternative was inspected after observing the discrepancies. It does not turn 95/97 into a perfect prediction.

The 13:00 and 15:00 CCC predictions each have three supporting examples of the same 11-slot order and one compatible 65-slot alternative. The alternative puts the target at position 51 and points to 86977, which is absent from those GDAS groups. At 17:00 five other observations share the compatible 425-slot order. GDAS omits 86971 from this unsuffixed group, so even the target's presence in the original is a prediction.

### How Often Does the Reconstruction Fail?

In 279 leave-one-time-out tests on retained Brazilian frames, the method recovered 167 entire orders, got 42 wrong, tied on 26, found no compatible template for 29 and lacked a projection for 15. For unsuffixed frames containing 86971 the target and donor addresses were correct on 31 unique selections, with 22 abstentions and three missing projections. For CCC frames containing 86971, 37 addresses were correct and six wrong, with six abstentions and two missing projections. These tests reuse related rosters. They are not independent validation.

We then transferred the December library to all [37 older positional violations](rosters.md). **None of 19 unique shortest orders recovered the earlier matching GDAS primary donor.** Four searches tied and 14 had no template. Two of the 19 selected orders put 86971 on a secondary slot. All 17 primary predictions pointed to a different donor, and 16 of those donors were absent from the projected group. The result concerns donor recovery. It does not establish 19 observed value mismatches. Among all 288 compatible choices only nine keys admitted the matching primary at all. For the eight two-station cases, a nine-slot order places 81703 fifth and 86971 ninth, but the shortest seven-slot order points to 81812 instead. This shows how an expanded roster could resolve an apparent impossibility and why a fitted order cannot authenticate a missing bulletin.

The [predictions](roster-prediction.md) and complete candidate file were committed by digest at 20:22:33.804 UTC on December 23, 2026, before local recovery of the missing hourly containers. FreeTSA signed the commitment digest `6b79bc25d1b06b13269eff30e0c62729ccb86315b0d315feae25f8d9e8eaa953`. OpenSSL verified the request and data against the retained provider CA. This concerns our forecast of missing archive content, **not** prepublication prediction of GHCNh. The recovery reader checks every matching payload it can frame in the six initial windows. It checks hashes and requires independent bit and ranked-key agreement for the table-33 profile. The 14:00, 16:00 and 17:00 containers were still missing at the initial analysis. No reconstructed order constitutes recovered evidence.

## When Does a Correction Take Precedence?

In the December 21 edition, among 5,012 matched publications, 3,548 keys did not have exactly two versions and 278 others failed the original-plus-correction header requirement. The remaining 1,186 keys each have an unambiguous original and a CC suffix under the same bulletin identifier and minute. We used the positional prediction in both versions. Numeric comparisons require the exact unflagged Source 412 value, in thousandths. When only one version has a value, a fill rule uses that value. A preference decides which value wins when both have one. The two versions include single-station corrections.

| Complete quartet test | Exact out of 1,002 |
|---|---:|
| Original alone | 236 |
| Correction alone | 938 |
| Named station with correction first and fallback | 66 |
| Positional original first with fallback | 948 |
| Positional correction first with fallback | 998 |
| Better of the two positional precedence choices after seeing the outcome | 1,002 |

The table includes abstentions in the denominator. Just 222 of the complete outputs had two complete positional inputs. Of these, 182 were identical, 38 favored the correction and two favored the original. Ten complete publications required a combination of versions. Of the 16 fixed per-field precedence patterns, correction first on all four fields had the most exact replays. No constant pattern or single correction-suffix cutoff was perfect. The earlier edition had 69 pairs, 61 complete quartets and 60 correction-first matches. It overlaps the later release.

### A Shared Choice Within Each Pair

Grouping by the two raw payload digests gives 104 pairs of frames. This test constrains every numeric component of every eligible station in a pair, including partial publications. Of 4,744 possible fields, 4,450 were numeric. **28 pairs required correction first, four required original first and 72 were consistent with either order.** A shared choice within each pair sufficed for all numeric comparisons. This is a fitted upper bound. Only 88 pairs also reproduced the numeric-versus-unavailable pattern of the supplied comparison vectors. In 16 pairs, a total of 33 supplied predictions had a value where the publication comparison was unavailable. Unavailable includes flags or other sources and does not necessarily mean a blank GHCNh field.

Neither whole version sufficed for 25 frame pairs. More strongly, three pairs rule out both discarding a correction entirely and letting it override every available original field. These were December 16 at 19:00 CCB and December 19 at 05:00 CCB and CCC. At 05:00 in the CCC pair, station 81703 keeps the original quartet despite conflicting correction values. Station 81729 in those same frames has an empty original prediction and all four published fields match the correction. Original first with fallback fits both. A simple decision to drop the entire correction cannot explain both using those two versions.

### Why Timing Alone Fails

There were 66 station-minutes with at least one numeric field separating the two versions. All belonged to ISAI01 SBBR. Of these, 62 favored the correction and four favored the original. Exhaustive single-threshold tests in either direction on the GDAS delay proxy did no better than 62. At station 86695 on December 19 the two examples below share the same position, donor, correction suffix, input availability patterns and GDAS delay.

| UTC | GDAS receipt | Original temperature and pressure | CCD temperature and pressure | Publication follows |
|---|---|---|---|---|
| 05:00 | 06:35 | 26.4 °C, 984.9 hPa | 25.7 °C, 947.4 hPa | Original |
| 12:00 | 13:35 | 31.3 °C, 987.2 hPa | 30.8 °C, 949.5 hPa | Correction |

Only temperature and pressure are compared here. Noon has no published wind pair. Conditional on the supplied data, even an arbitrary deterministic field-specific choice using only station and donor IDs, positions, roster sizes, suffix, GDAS elapsed minutes and input availability cannot fit both. The certificate encodes CCD as 4. Lean derives the availability masks from each decoded quartet and checks that both hours have the same masks. The original has all four fields (15). The correction has only temperature and pressure (9). A numeric zero counts as present. Clock hour, values, absolute arrival times, other versions and processing state are outside that claim. The GDAS receipt clock is not the GHCNh ingestion clock.

## Independent Checks and Limits

The [residual message search](rescan.md) and [wind certificates](wind-evidence.md) address other candidate inputs. They do not authenticate the production history. The kernel checked the following examples over the supplied evidence.

| Evidence | Examples | Scope |
|---|---:|---|
| Reconstruction and correction | 1,112 | Three projected subsequences, 103 addresses and quartet comparisons, 1,002 two-order replays, two raw-slice checks and two policy contradictions |
| Shared precedence | 107 | All 104 pairs and three conditional impossibility results |
| GDAS subsets and CCA alternatives | 471 | 403 roster records, 66 correction receipt records and two alternative addresses and values |
| Historical transfer | 288 | Every compatible roster for the 37 challenges, including the longer orders |
| Residual identity | 1,150 | Distinct sets of valid identity components |
| Wind | 720 | Supplied target, donor, code-9 and wind slices with collision counts |

These 3,848 examples overlap. They are neither independent observations nor 3,848 newly discovered errors. Lean evaluates the GDAS length-prefixed subsets from two pinned daily archives using the NC000101 layout, including the delayed replication controlling wind and bulletin offsets, station, observation time, sequence, header, suffix, receipt time and four fields. The layout is specialized to the retained DX dictionary. Time differences here use dates within the same month. Archive selection, BUFR message framing, extraction of those subsets, dictionary authenticity, physical station mapping, the GHCNh reader, template selection, cohort completeness, cross-file joins and report counts are trusted outside the kernel. GDAS is a separate processed archive. The missing original IS bulletins cannot be replaced by proofs about GDAS.

## Reproduction on the Retained Snapshot

Use the [frozen reconstruction](falsification-results.md) with its pinned Python, ecCodes and Lean versions. Set `R` to the expanded replay directory holding raw.jsonl, replay.jsonl, the exported tables, summary.json, opposition and census. Set `F` to the directory containing the pinned PSV projections and their JSON receipts. Use new output paths. The certificate generator parses the same bytes it checks against the pinned JSON and bit replay digests. The recovery reader likewise verifies the locked prediction bytes before parsing them. The locked predictions digest is `fc6c40b29c7c7cb211f70e4e422d9af0a9a3107af0df5d187ff4a50a501072ea`.

```sh
set -eu
D=../titanskies-data
W=$D/sigma412/world
S=$W/five.56kKAH
F=$W/falsify
R=$F/review.atrYVw
P=.venv/bin/python
O=$(mktemp -d "$W/reproduce.XXXXXX")
"$P" -m research.station.falsify_reconstruct "$S" "$R" "$F" "$O/locked"
"$P" -m research.station.falsify_policy "$S" "$R" "$O/policy"
"$P" -m research.station.falsify_proof "$S" "$R" "$O/locked" "$O/policy" "$O/Proof.lean"
"$P" -m research.station.falsify_shared "$O/policy" "$O/shared"
"$P" -m research.station.falsify_gdas "$D/radius/raw" "$S" "$R" "$O/locked" "$O/policy" "$O/gdas"
"$P" -m research.station.falsify_transfer "$S" "$R" "$O/transfer"
"$P" -m research.station.falsify_wind "$S" "$R/raw.jsonl" "$R/replay.jsonl" "$R/census" "$O/Wind.lean"
"$P" -m research.station.falsify_rescan "$S" "$R/raw.jsonl" "$R/census" "$O/rescan"
"$P" -m research.station.falsify_scope "$S" "$O/rescan/messages.jsonl" "$R/census" "$O/scope"
"$P" -m research.station.falsify_recovery "$O/locked/predictions.json" "$W/inputs" "$S" "$R" "$O/windows.json"
make lean-test
for file in Proof Wind shared/Shared gdas/GdasCases transfer/Transfer scope/Scope; do
  path=$(realpath "$O/$file.lean")
  (cd lean && lake env lean "$path")
done
```

The one-shot recovery command can also take `--watch` before the other arguments with a fresh directory as the last argument. It checks the collector ledger once per minute for at most 24 hours. Every changed ledger yields a separate status file. It never requests data. Completion of the six windows does not imply the three expected bulletins were present. Review any missing, unsupported or conflicting versions before drawing conclusions.

To verify the retained commitment, run the following from the repository root. Before relying on the timestamp for publication, verify the CA through an independent trust channel.

```sh
K=$W/next/locked
CA=$D/boundary412/envelopes/20261223T194826.281478Z/ca.pem
shasum -a 256 -c "$K/commitment.sha256"
openssl ts -verify -queryfile "$K/request.tsq" -in "$K/receipt.tsr" -CAfile "$CA"
openssl ts -verify -data "$K/commitment.sha256" -in "$K/receipt.tsr" -CAfile "$CA"
```

## Can the New Forecasts Distinguish the Models?

Two additional live captures on December 23, 2026 yielded **seven Brazilian station-minutes where the positional prediction differs from the named primary**. All seven come from one 20:00 UTC ISAI01 SBBR CCB bulletin. The two delivered copies are byte-identical through the BUFR terminator. Only the longer copy has a trailing CR CR LF. The SHA-256 through the terminator, including the header, is `4b86f737a8286e6c572b73a38ed0a953e229be3e53fef7a550d0bc89bde0ce84`. Count this as one test of the mechanism. We did not open GHCNh outcomes for these forecasts.

| Capture | Notices | Distinct verified byte strings | Station-minutes | Eligible four-field predictions | Differences from named primary | Differences from donor primary |
|---|---:|---:|---:|---:|---:|---:|
| First | 447 | 75 | 62 | 61 | 0 | 0 |
| Second | 1,002 | 169 | 22 | 14 | 7 | 4 |
| Combined | 1,449 | 244 | 82 | 73 | 7 | 4 |

The remaining 1,205 notifications were outside the allowed DWD scope. The captures shared no payload hashes. Two station-minutes repeated with identical forecasts. Deduplication left 644 field slots. Five station-minutes overlapped decoded singleton versions and four had incomplete or conflicting forecasts. The three models agreed on the remaining 66 of 73 eligible quartets. The counts measure forecast disagreement before any publication comparison. They do not measure prediction accuracy.

- At 86631, 86751 and 86774 the positional forecast agrees with the donor primary and differs from the named primary.
- At 81730, 86632, 86650 and 86731 all three disagree. The positional forecast predicts four missing fields. Both alternatives predict numeric quartets. A missing row, blank source metadata or a source other than 412 leaves the comparison unresolved. None counts as a successful missingness prediction.

Six additional Lean checks cover the two comparisons in each capture and the pooled set. For any shared Boolean scoring function of station, minute and four predicted fields, the number of differing scores cannot exceed the number of differing forecasts. The proof permits any eventual outcomes. Python supplies the vectors, grouping and eligibility. **With the denominator fixed at 73 and all outcomes resolved**, the largest possible advantages are 7/73 (9.59 percentage points) and 4/73 (5.48 points). This pilot cannot demonstrate the prespecified ten-point improvement on that denominator. An analysis restricted to fewer resolved keys has a different denominator. These are deterministic bounds, not estimates of power.

The signed commitment digests were verified against the request and the manifest using the retained FreeTSA CA. Times are UTC on December 23, 2026.

| Capture | Timestamp | SHA-256 of commitment.json |
|---|---|---|
| 2030 | 20:31:42.009 | `711e455ad9c23accfead65cf0662b70d98ddb6712494bdaf54bd2bdb5b86db79` |
| 2046 | 20:47:45.526 | `669ac7b0b375fa78b11def67d097071646ac16b0c0197fb2a76fe35b74c499c0` |

Both captures fall in one week. The [validation gates](validation-gates.md) remain open, including independent custody, a verified prepublication cutoff, independent replication, sufficient families and weeks, and 90% power against both rivals. The timestamp authenticates a commitment under the retained trust assumptions. It cannot establish the release cutoff. Future sampling needs more independent bulletin families with repeated occurrences and genuine disagreements. Keep the entire eligible denominator, including ties.

### Reproduce the Input-Only Bounds

Use a fresh output directory and the retained pilot folders. Run the following from the repository root before accessing outcomes. The pooled check below is specific to these captures. It rejects conflicting duplicate slots.

```sh
set -eu
B=../titanskies-data/boundary412
O=$(mktemp -d)
P=.venv/bin/python
CA=$B/envelopes/20261223T194826.281478Z/ca.pem
for n in 2030 2046; do
  K=$B/validation-fresh-$n
  case $n in
    2030) pin=711e455ad9c23accfead65cf0662b70d98ddb6712494bdaf54bd2bdb5b86db79 ;;
    2046) pin=669ac7b0b375fa78b11def67d097071646ac16b0c0197fb2a76fe35b74c499c0 ;;
  esac
  openssl ts -verify -queryfile "$K/request.tsq" -in "$K/receipt.tsr" -CAfile "$CA"
  openssl ts -verify -data "$K/commitment.json" -in "$K/receipt.tsr" -CAfile "$CA"
  "$P" -m research.station.falsify_feasibility "$K" "$pin" "$O/pilot$n.json" "$O/Pilot$n.lean"
done
"$P" - "$O" "$B" <<'PY'
import json, sys
from pathlib import Path
from research.station.falsify_feasibility import contrast, certificate
from research.station.falsify_proof import checked
o, b = map(Path, sys.argv[1:])
rows = {}
for n in ("2030", "2046"):
    folder = b / f"validation-fresh-{n}"
    pin = json.loads((o / f"pilot{n}.json").read_bytes())["manifest"]
    m = checked(folder / "commitment.json", pin)
    for r in checked(folder / "forecast.json", m["forecast_sha256"])["rows"]:
        key = r["stamp"], r["sid"], r["variable"]
        if rows.setdefault(key, r) != r:
            raise ValueError("conflicting duplicate slot")
counts, vectors = contrast(rows.values())
print(counts, len(rows))
certificate(vectors, counts, o / "Both.lean")
PY
for file in Pilot2030 Pilot2046 Both; do
  path=$(realpath "$O/$file.lean")
  (cd lean && lake env lean "$path")
done
```
