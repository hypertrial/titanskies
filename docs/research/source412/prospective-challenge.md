# Source 412 Prospective Challenge Protocol

This input-only challenge is a descriptive pilot, not a registered confirmatory study. It was written after earlier GHCNh outcomes were examined. The retained captures may be replayed as a pre-outcome comparison only for station-minutes whose outcomes remain unexamined; their prospective status and earliest public availability require independent evidence. Do not select forecasts or captures according to outcome. A local digest of this document is a lock identifier, not proof of when the lock existed. Confirmatory use additionally requires every [validation gate](validation-gates.md), a separately sealed complete protocol and cohort, an independently verified timestamp before the conservative first-publication cutoff, and independent custody. This implementation cannot grant admission.

## Fixed Comparison

Pool all independently pinned eligible captures in collection order using `decision_pilot`. The population is every distinct native station and UTC observation minute represented by its forecast slots, including singleton overlaps, incomplete quartets and cross-capture conflicts. Repeated slots count once. Preserve all captures, failures, exclusions and competing versions; no subgroup or disagreement filtering. A singleton overlap or incompatible repeated slot abstains for the whole station-minute. Use the existing four-component joint forecast (temperature, speed, station pressure and direction, in integer thousandths with explicit missingness). Compare flattened positional prediction separately to named primary and donor primary. Equality of forecast quartets is a tie, not evidence of donor identity.

After an independently audited single unlock, descriptive scoring must use the first independently archived complete eligible release and its fixed source, identity, flag and missingness rules in [validation gates](validation-gates.md). Missing, duplicate, flagged, ambiguous or nonmatching records are unresolved, not correct. Count extras separately. Report the full population and joint accuracy, component results, ties, disagreement subset and unresolved cases. Report worst-case bounds instead of silently excluding unresolved outcomes. Revisions are separately identified descriptive analyses. Neither accuracy nor numerical agreement identifies NOAA's processing stage.

## Blinded Feasibility Audit

For paired forecastable station-minutes, a common exact scoring rule can produce different scores only when the two forecast quartets differ. Therefore disagreement count divided by this fixed paired denominator is an upper bound on the absolute paired advantage, regardless of outcomes. For the entire enumerated population, treat every abstaining or incomplete key as potentially distinguishable, giving a conservative upper count of paired disagreements plus unresolved keys. This latter bound does not account for inputs outside the enumerated cohort; unsupported frames and retrieval failures can leave the true population unknown. A bound below 10 percentage points rules out reaching that effect on that exact denominator, not in another cohort. A bound at or above 10 points does not establish feasibility or power. Forecast differences, nominal families and nominal weeks do not establish independent trials.

This audit is not a power simulation. Confirmatory planning requires a separately sealed joint-endpoint simulation for both comparisons with realistic ties, missing publications, feed outages, serial dependence and crossed station/family/week clustering, with at least 90% estimated power and uncertainty reported. No outcome-based tuning. Minimum 30 independent stations, families and weeks must be established through ancestry and dependence review. Prespecify blinded checks at 30, 52, 78 and 104 weeks, maximum duration, single unlock, simultaneous 95% intervals and Holm 0.05, as required by the validation gates. This pilot does not resolve those conditions or independently verify delivery provenance, timestamp receipts, cutoffs, custody or exposure; it always reports admission false.

## Replay

Run from the repository root with each independently retained capture triple, including every newly collected capture. Use a fresh output directory outside Git. The pin must be independently recorded; a pin merely read from an untrusted report is not independent authentication. No outcome path is accepted.

```sh
B=../titanskies-data/boundary412
O=../titanskies-data/sigma412/world/next/falsification2/pilot-replay
.venv/bin/python -m research.station.challenge_pilot \
  --capture "$B/validation-fresh-2030" 711e455ad9c23accfead65cf0662b70d98ddb6712494bdaf54bd2bdb5b86db79 "$B/envelopes/20261223T203007.260566Z" \
  --capture "$B/validation-fresh-2046" 669ac7b0b375fa78b11def67d097071646ac16b0c0197fb2a76fe35b74c499c0 "$B/envelopes/20261223T204614.282876Z" \
  --capture "$B/validation-fresh-2106" 3a329edec43981b872863e638060db04841070c577fc63f3ec035cd57880a70d "$B/envelopes/20261223T210649.181982Z" \
  --capture "$B/validation-fresh-2120" 836a64c3b3e8a0a12e3b349a3528dfa478659992ce51244d4602fae73b2dd5dd "$B/envelopes/20261223T211953.731102Z" \
  --output "$O"
F=$(realpath "$O/pooled/Pooled.lean")
(cd lean && lake build CorrectionEvidence && lake env lean "$F")
```

Append `--capture SEALED PIN RAW` before `--output` for each additional sealed capture. `decision_pilot` verifies the pinned commitment, current locked dependencies and protocol, payload inventories and hashes, and forecast replay; it does not authenticate pin origin or perform timestamp verification. The Lean certificate checks the supplied forecast disagreement bound for any common Boolean scorer; it does not validate the input decoding, inventory, grouping, origin, outcome, statistical power or human custody. Audit and proof outputs remain local.
