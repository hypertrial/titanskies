# Where the Source 412 Indexing Rule Fails

**Verdict.** A station’s position in the original multi-station bulletin alone cannot predict every published measurement. At Brazilian station 86695, always applying a later CCD correction also fails. The indexing rule remains a strong predictor within the tested profiles. We cannot identify NOAA’s receipt history or assign the behavior to a particular processing stage.

## A Pair of Consecutive Hours

Station 86695 occupies position 203 in both ISAI01 SBBR bulletins. Each preceding subset contributes two occurrences. The 203rd occurrence is the primary reading of station 81831 at position 102. Station 86695 has missing primary fields. Each following hourly archive contains a single-station CCD for 86695 with temperature and pressure but no wind.

| December 19 UTC | Original positional temperature and pressure | CCD temperature and pressure | Published temperature and pressure | Published wind |
|---|---|---|---|---|
| 04:00 | 26.4 °C, 985.1 hPa | 27.6 °C, 947.5 hPa | 27.6 °C, 947.5 hPa | 0.6 m/s, 41° |
| 05:00 | 26.4 °C, 984.9 hPa | 25.7 °C, 947.4 hPa | 26.4 °C, 984.9 hPa | 0.5 m/s, 48° |

Both wind pairs match 81831. The 04:00 quartet requires a mixture under these two candidate versions. The 05:00 quartet agrees with the original positional result alone. The 07:00 and 10:00 quartets also fit a mixture, using CCD and CCE respectively. This is retrospective evidence. Arrival time, eligibility and other versions could explain the different outcomes.

An independent reader checked the raw messages and the original December 21 station file. The four fields have the expected WMO identifier, FM94_1, source 412 and blank measurement and quality flags. The zero-based offsets of the 04:00 original and CCD are 1,207,015 and 1,329,315 in the 04 and 05 UTC containers. For 05:00 they are 1,232,380 and 4,881,571 in the 05 and 06 UTC containers.

## The Other Brazilian Exceptions

At station 86971 the December 16 observations at 13:00, 15:00 and 17:00 report 27.5, 28.2 and 31.3 °C. The corresponding selected multi-station frames predict 29.3, 29.9 and 30.7 °C. The earlier edition repeats these three discrepancies. No complete occurrence anywhere in each of the six Brazilian cases’ retained target-containing frames matches its published quartet.

In the reconstructed GDAS records the first two 86971 quartets match 81812 in CCC. The third matches 86820 in the unsuffixed group. The matched versions differ from the selected archived frames. The search found no matching quartet at ±1 or ±24 hours in that family. The GDAS results identify plausible candidates. They do not authenticate the original transmission order.

The 37 older positional challenges at 86971 remain separate. The [historical study](rosters.md) also reports 271 cross-group and 108 incomplete cases. The new priority list records every challenge’s time, cycle, sequence, correction and roster size. The eight two-station cases come first among the historical challenges. The observation hour and following hour are initial retrieval windows, not known receipt times. They add 70 distinct hours outside December. Historical files go in a separate subdirectory with the same archive lock, cooldown, request and byte ledger.

## Neutral Population and Competing Models

We followed the [retrospective protocol](falsification.md). Both original archives passed their pinned SHA-256 checks. We scanned 202,167,985 and 203,093,335 rows in 12,581 station files per edition. These are overlapping releases. We kept four-field Source 412 records for November and December and joined at the 83 distinct observation minutes represented by supported frames. Native WMO IDs identify the published target for this test. They do not independently establish physical site continuity.

The independent decoder and a bit reader agreed on all 65,768 subsets in 4,200 supported frames, including 1,561 singletons. Both use the ecCodes 2.48.0 table definitions across 11 versions. One reads ranked keys and the other expands descriptors and reads bits directly. The second reader consumes the first reader’s frame inventory. This checks decoding within the supplied inventory.

The earlier 128,098 release, frame and position rows reproduce exactly for target, predicted and observed values and outcome class. Among 3,033 previously excluded conflict rows, 178 individual predictions differ and 1,049 agree. The others have incomplete observations or unavailable predictions. Counting incompatible versions separately would inflate the number of discrepancies. In the new analysis a repeated target ID in any candidate frame makes the whole target ambiguous. An anonymous donor never removes the target from the population.

| Outcome | December 18 edition | December 21 edition |
|---|---:|---:|
| Distinct nonanonymous input station-minutes | 40,999 | 40,999 |
| Ambiguous target | 331 | 331 |
| No matching publication among remaining targets | 39,686 | 35,656 |
| Matched publication | 982 | 5,012 |
| Incomplete published temperature and wind triple | 374 | 1,608 |
| Incomplete or conflicting positional prediction on complete outputs | 56 | 1,084 |
| Exact consensus positional triple | 549 | 2,317 |
| Different consensus positional triple | 3 | 3 |

Consensus means all supported versions agree on each predicted component. The December 21 edition also has 103,959 qualifying publication keys without a matching nonanonymous input key. This reflects partial archive coverage. Neither unmatched keys nor incomplete comparisons count as model failures.

On the December 21 edition the named primary and positional rule made different complete predictions on 1,402 complete published triples. The positional rule won 1,401 comparisons, the named rule won zero and neither matched once. Against fixed pairs, all 28 distinguishing complete comparisons favored transmitted widths. These conditional comparisons do not estimate population error rates. The hypothetical correction rule gave 2,515 matches, seven differences and 882 unavailable predictions on complete triples. Its coverage differs from consensus.

Seven keys disagreed with every available positional triple in the supported set, with no incomplete candidate. Three were 86971. For all four others, a separate search found an exact named-station quartet in ISMI10 SCSC outside the original profile selection. These were 85432 on December 16 at 18:00 and 89056 on December 16 at 00:00 and December 19 at 00:00 and 12:00. An independent reader checked all four. This is evidence that restricting bulletin families can manufacture apparent contradictions.

The exploratory extension decoded 20,025 additional distinct messages and found 27 exact named quartets. The remaining 15,015 distinct messages were compressed (7,882), had unsupported multiplicity (636), missing time (3,825) or unsupported identity multiplicity (2,672). Across both passes, 2,137 repeated payloads and 626 envelopes without BUFR were counted separately. Unobserved and unsupported alternatives remain possible.

## Independent Wind Result

Of 1,348 later-edition candidate station-minutes, 23 had ambiguous target identity, 89 had incomplete published pairs and 516 lacked a complete predicted pair. All 720 comparable pairs matched the predicted secondary wind of another station, including the direction. None matched any primary pair in the same frame. The broader search found no additional matching named primary among supported alternatives. For 96 pairs the same statistic occurred at multiple positions, so the numbers alone cannot uniquely identify a donor. The 169 earlier-edition matches overlap.

The [WMO first-order statistics table](https://codes.wmo.int/bufr4/codeflag/_0-08-023) labels code 9 as the sample standard deviation estimate. The audit verifies the encoded label and values. It cannot recompute the statistics without the underlying sample series. In 1,000 deterministic within-frame shuffles of the 720 comparable pairs, 424–489 matched, averaging 452.439. Of 448 frames, 360 had only one eligible pair and could not change. This is a descriptive control, not a significance test.

## Proof Boundary and Prospective Evidence

The Lean kernel checks 889 edition-specific wind examples, six temperature contradictions, three mixed quartets, exclusion of the enumerated single-version candidates and the two-hour policy contradiction. The proofs use supplied slices, offsets, station addresses, widths and published values. The general theorems establish that permutation cannot restore a missing member and that a matching overlay distinct from both versions cannot be a choice of one version. Complete byte traversal, table semantics, input selection and archive authentication remain outside Lean.

On December 23, a fresh five-minute capture delivered 49 notices and eight distinct verified payloads. Five frames yielded 116 forecast slots, 30 conflicting. A single RFC 3161 query committed to the local manifest with SHA-256 digest `dca5c5e9b666c5a52a698e95e2dc37acc058a90329ff20e964c4372a4c33e320`. [FreeTSA](https://www.freetsa.org/freetsa.html) signed it at 19:48:54.621 UTC. OpenSSL verified the response against the query and manifest using the provider’s root obtained over HTTPS. Only the digest and protocol metadata were submitted. The forecasts have no verified first-publication cutoff, independent outcome custody, adequate power or outcome score. They carry no confirmatory credit. Independent human review is outstanding.

## Reproduction

Run from the TitanSkies root on the retained local data. Use the original container snapshot, ecCodes 2.48.0, Python 3.12 and Lean 4.35.0. The output must be fresh. The scanners verify the frozen container manifest and exact file list. The bit reader records disagreements and returns a failing exit status if any frame fails to reproduce. The certificate, alternate search and controls require the pinned expanded census report and verify edition files against it. Results from the multi-station-only run cannot substitute for the expanded census. See [collection instructions](world-sigma.md) for the optional priority queue. This audit pins input and derived digests to the frozen sample. A new backfill snapshot needs its own manifest, coverage checks and independently reviewed pins.

```sh
set -eu
D=../titanskies-data
S=$D/sigma412/world/five.56kKAH
O=$(mktemp -d "$D/sigma412/world/replication.XXXXXX")
P=.venv/bin/python
C=.venv/lib/python3.12/site-packages/eccodeslib/bin/codes_export_resource
for ed in 18 21; do
  "$P" -m research.station.falsify_release "$D" "$O" "$ed"
done
"$P" -m research.station.falsify_bufr "$S" "$O/raw.jsonl" --include-singletons
for version in 15 16 28 30 32 33 34 36 37 38 39; do
  for name in element.table sequence.def; do
    "$C" -d "bufr/tables/0/wmo/$version/$name" "$O/$version-$name"
  done
done
"$P" -m research.station.falsify_bits "$S" "$O/raw.jsonl" "$O"
"$P" -m research.station.falsify "$O" "$O/raw.jsonl" "$S/results/cases.csv" "$O/census"
"$P" -m research.station.falsify_rival "$S" "$O/opposition"
"$P" -m research.station.falsify_alternates "$S" "$O/raw.jsonl" "$O/census" "$O/other"
"$P" -m research.station.falsify_controls "$O/raw.jsonl" "$O/census" "$S/results/cases.csv" "$O/controls.json"
"$P" -m research.station.falsify_cert "$S" "$O/raw.jsonl" "$O/replay.jsonl" "$O/census" "$O/Final.lean"
L=$(realpath "$O/Final.lean")
(cd lean && lake build Source412Evidence && lake env lean "$L")
"$P" -m pytest -q tests/research/test_falsify*.py tests/research/test_sigma_backfill.py
```

For the retained prospective package, check the local commitment from the same working directory. Recheck the root certificate through an independent trust channel before relying on the timestamp for publication.

```sh
E=../titanskies-data/boundary412/envelopes/20261223T194826.281478Z
shasum -a 256 -c "$E/commitment.sha256"
openssl ts -verify -queryfile "$E/request.tsq" -in "$E/receipt.tsr" -CAfile "$E/ca.pem"
openssl ts -verify -data "$E/commitment.sha256" -in "$E/receipt.tsr" -CAfile "$E/ca.pem"
```
