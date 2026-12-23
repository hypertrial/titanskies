# Testing the Source 412 Indexing Hypothesis

See the [independent falsification audit](falsification-results.md) for the later single-station correction tests and limits of exact replay.

## Main result

The choice of roster can reverse a mathematical conclusion. In five Brazilian bulletins, all **368** matched station-minutes that appeared impossible in the GDAS projection fit the original IS bulletin order. Those five bulletins have fewer slots in the projection. No evidence here identifies the exact input received by NOAA or the processing stage responsible.

At 07 UTC on December 19, 2026, station 86712 was ninth in the ISAI01 SBBR roster. Station 86607 was fifth. Its primary quartet was 22.0 °C, 0.6 m/s, 350° and 980.0 hPa. All four values match the publication. Two occurrences per subset place that primary at slot 9. On the shorter GDAS roster, the same IDs appear at positions 7 and 3. Even two occurrences per preceding subset can only place the third primary as late as slot 5.

## Evidence and limits

The snapshot includes 56 of 480 requested December hours. Its SHA-256 manifest digest is `1b050611198ad7d7be676445f76ef2a0c9228a4695120e5dffefdaff7260d5f9`. All retained releases and snapshots are exploratory. We have no certified untouched retrospective group. Count the two editions separately. Do not combine counts from rolling snapshots.

1. [Model comparison](rivals.md). Across both releases, the transmitted occurrence order reproduced 2,706 of 2,715 complete temperature and wind comparisons. Nine disagreements represent six distinct Brazilian station-minutes. Of 140 complete mixed-width comparisons, flattening matched 140. The fixed-two alternative matched 79, differed on 19 and lacked 42 predictions. The symmetric analysis also retains 1,480 cases with incomplete inputs or outputs. Models still conditioning on the same roster cannot establish how competing transmissions were selected.
2. [Brazilian reconstruction](rosters.md). All 614 residual cases at station 86971 remain accounted for. The 37 same-group positional challenges split into 18 one place early and 19 one place late. Under one or two occurrences per preceding subset, the 18 are individually feasible and the 19 impossible at their supplied positions. Eight have two-slot rosters. For those, even reordering and mixed widths cannot explain a cross-station primary. No original target-containing frame was recovered for these 37 cases. The 368 roster comparisons are a separate cohort.
3. [Machine-checked evidence](certify.md). In the December 21 release, all 720 comparable secondary wind pairs matched across 78 stations and 25 distinct UTC timestamps. There were 628 unresolved candidate keys. Another 169 matches in the earlier release overlap. Across 889 edition rows, 880 named primary pairs differed and nine were incomplete. Lean checked supplied slices, positional constraints, five roster embeddings and 368 pairs of positions. Python supplies the decoding plan, roster data, release linkage and search population. No end-to-end proof of archival authenticity or production code follows.
4. [Climate sensitivity](effects.md). We recomputed daily and monthly sample statistics under named-primary substitutions. Missing hours and product lineage prevent a general claim about official records.
5. [Forecast pilot](prospective.md). Both sealed forecasts replay. The 7,413 slots cover one week. Independent timing, outcome custody, validation and adequate power remain outstanding. The [validation protocol](trace-validation.md) requires expanded coverage before confirmation.

## International stress test

The GDAS scan used 45,075,542 retained rows. Within each release, we screened four FM94_1 fields with five-digit WMO identifiers. We excluded 916 field rows per release with invalid or non-minute timestamps, including hour 24. A key is one numeric WMO identifier and UTC minute. Publication duplicates, incomplete fields, missing targets and nonunique matches remain in the output. Exact matches require a unique supplied GDAS record with all four values at the same time. The order groups are cycle, minute, origin, bulletin, sequence and correction suffix. Missing IDs occupy slots.

| Supplied position test | December 18 | December 21 |
|---|---:|---:|
| All screened keys | 16,676,718 | 16,853,293 |
| Same-group other station, uniform-two address | 382,226 | 387,092 |
| Same group, possible only with mixed widths among the two models | 36,172 | 36,627 |
| Same group, outside the one-or-two bound | 352,143 | 354,856 |
| Other group | 35,701 | 36,066 |

The table shows selected categories. The stored monthly partitions retain every key. Of 428,393 same-group other-station quartet matches for ISAI01 SBBR in the later release, 335,677 were outside the bound. In contrast, 91,514 such matches in ISIB01 MXBA and 42,829 in ISND11 UMRR all fit uniform-two positions. These are counts conditional on matches. They cannot measure the prevalence of defects.

Of 7,881 December ISAI01 SBBR keys outside the bound, 7,513 lacked comparison overlap. The remaining 368 match the raw donor quartet and address across five unsuffixed bulletins. GDAS rosters of 356–382 slots embed in original rosters of 424–425 slots. We normalize GDAS −1 and decoded 0 as anonymous slots, with no identity inference. A subsequence proves order compatibility. It cannot explain why the sequences differ. Five shared frames are not 368 independent trials.

## Split fields at 86695

At 04, 07 and 10 UTC on December 19, unsuffixed rosters place 86695 at 203 and 81831 at 102. Both wind components match 81831. Temperature and pressure match 86695 in GDAS corrections CCD, CCD and CCE with missing wind. The unsuffixed named quartet is empty. This is compatible with field-specific selection across versions. We lack a verified receipt history.

Selecting the same two IDs retrospectively across the later release yielded 2,356 publication minutes. There were 526 incomplete outputs, 37 unsupported named inputs, 1,757 temperature or pressure disagreements and one unresolved donor. Of 35 comparable wind pairs, 17 matched and 18 differed. On the 33 with all four time controls available, 15 matched at zero lag and none at offsets of ±1 or ±24 hours. Retrospective selection and serial dependence preclude a confirmatory significance claim. A fixed donor does not explain every case.

## Reproduction

Use a fresh destination O, snapshot S with the frozen containers and pinned tables, X with the GDAS and release parquet files, and the [original replay](world-sigma.md). Use the undated snapshot replay for this partial window. Run the linked studies separately. Verify all local manifests before use.

```sh
set -eu
P=.venv/bin/python
make lean-test
(cd "$S/inputs" && shasum -a 256 -c ../manifest.sha256)
$P -m research.station.sigma_positions "$X" "$O/positions"
$P -m research.station.sigma_alignment "$S" "$O/positions" "$X" "$O/bridge.csv"
$P -m research.station.sigma_challenges "$ROSTERS/cases.jsonl" "$O/challenges.lean"
$P -m research.station.sigma_mixture "$X" "$O/mix"
for file in "$O/bridge.lean" "$O/challenges.lean" "$O/mix/"*.lean; do
  absolute=$(realpath "$file")
  (cd lean && lake env lean "$absolute")
done
```

Reconcile anew after each expansion. Treat projections, timing, metadata, alternate correction histories and unsupported BUFR profiles as explicit sources of uncertainty. A single independently verified counterexample can refute a universal rule under its established assumptions.
