# What can falsify the Source 412 indexing hypothesis?

**Station position predicts many values. It cannot by itself specify which bulletin version supplies a published observation.** The clearest counterexample comes from Brazilian station 86971 on December 16, 2026. The original and CCC had identical respective station rosters at 13, 15 and 17 UTC. Every candidate field was available. At 13 and 15 UTC all four published values require CCC. At 17 UTC all four require the original.

| UTC | Original donor 86820 | CCC donor 81812 | Published quartet agrees with |
|---|---|---|---|
| 13 | 29.3, 1.6, 295, 914.9 | 27.5, 0.5, 147, 1008.6 | CCC |
| 15 | 29.9, 3.9, 300, 914.3 | 28.2, 0.6, 188, 1008.1 | CCC |
| 17 | 31.3, 3.4, 275, 912.5 | 30.7, 0.7, 224, 1006.1 | Original |

Values are air temperature in °C, wind speed in m/s, wind direction in degrees and station pressure in hPa. The target occupied slot 373 of 425 in the original and 11 of 11 in CCC. Both layouts have two occurrences per slot. The donor slots are 187 and 6 respectively.

Lean compares the complete sequences of packed identifiers, the two target positions and the availability masks of both addressed quartets. It proves for **each field separately** that no deterministic original-versus-CCC selector using only those features can match both 13 and 17 UTC. That excludes arbitrary fixed field preferences as well as whole-message precedence. Selection using times, values, quality control, extra versions or a different input stream remains possible. The proof assumes the supplied input slices, layout, identities, edition join and published values.

## One policy across stations and times

The frozen archive has 59 December and 16 October hourly files. We cross-decoded 371 ISAI01 SBBR frames containing 41,716 subsets at 87 observation times. The December 21 projection supplies 2,857 unique complete Source 412 FM94_1 station-minutes and 613 partial cases. For 28,127 other raw station-minutes the filtered four-variable projection has no row. This does not prove that NOAA dropped an observation. We require a common publication row, matching WMO ID, blank flags and exact numeric conversion to thousandths. The partial analyses score observed values only. Missing fields never score as zero.

We enumerated all 1,956 nonempty ordered subsets of the original and CCA through CCE. Each order applies to all keys. The first available version supplies the whole prediction, or lower-priority versions fill only missing fields. Orders may omit versions. Competing mechanisms receive the same search budget.

| Routing rule | Best whole-version matches | Best with field fallback |
|---|---:|---:|
| Flatten transmitted occurrences and read the target index | 2,496 | 2,596 |
| Always use that donor's primary occurrence | 2,496 | 2,516 |
| Named station primary | 89 | 89 |
| Remove incomplete occurrences before indexing | 71 | 71 |

These are in-sample maxima. Of the 72 tied best positional orders, the first in enumeration prefers CCA, CCB, CCC, CCD, CCE and then original. The 21 tied best orders on the December 18 projection matched 1,491 of 1,648 complete keys and 1,104–1,105 of the 1,209 additional complete keys in the later edition. All earlier complete keys recur unchanged. This is a retrospective transfer, with possible earlier partial exposure. Among 103 complete keys at the three locked hours, one fixed order matches at most 102. Choosing orders separately by hour fits 103 but uses the outcomes.

Even allowing each station, time and field to choose any retained positional version, only 2,608 of 2,857 complete quartets are possible. Of these, 2,598 match a single version and ten require mixing. Of the other 249, 135 have a conflicting field only, 109 have a missing candidate field only and five have both. The named primary exactly explains 25 of the 249. [A subsequent recovery](historical-challenge.md) removes five exceptions on that fixed denominator.

Of 1,062 original-plus-one-correction cases, 971 have a unique GDAS correction receipt delay for the target. With missing-field fallback, 866 fit either preference and 17 fit neither. Of 88 that distinguish them, correction-first fits 77 and any deterministic function of delay alone fits at most 82. The best single threshold in either direction scores 943 of 971. The GDAS clock is a proxy. It cannot identify GHCNh receipt order.

Lean checks the example conflict, supplied batch counts for the nominated orders, field-availability and contradiction counts, the impossibility of choosing absent values, and the delay-function bound for supplied votes. Python performs the exhaustive ranking, input joins and cohort selection. Lean does not independently prove the ranking search, BUFR framing, upstream data authenticity or a NOAA implementation defect.

## Four complementary tests

1. [Natural station-order changes](natural-tests.md) produced 102 exact current-address matches, zero prior-address matches and 37 named ties. No common-station width change was eligible.
2. [Historical recovery](historical-challenge.md) found ten matching routes among 37 apparent violations after the next hour arrived. The three pre-recovery December roster predictions also matched all 447 slots, including one missing identifier. All 194 available primary forecasts matched the raw quartets, including explicit missing components. Another 31 slots had no forecast. These are raw input checks, separate from publication matches.
3. [Wind interpretation](decoding-challenge.md) found 720 exact secondary code-9 wind pairs in 720 comparable cases, with zero primary matches for the named station or addressed donor. The descriptor identifies a statistic. Its physical calculation and the responsible processing stage remain unverified.
4. [Prospective pilot](prospective-challenge.md) and [power sensitivity](power-sensitivity.md) used five captures. The pilot had 123 paired station-minutes and 18 unresolved, eleven nominal header families and one week. Only nine paired predictions differed from the named primary and six from the donor primary. A ten-point improvement is impossible on this paired sample. No future GHCNh outcomes were read. Admission remains closed pending independent cutoff evidence, custody, adequate independent coverage and demonstrated power.

The protocol manifest received a verified RFC 3161 timestamp on December 24 at 07:04:02.987 UTC, after capture started. The fifth prediction commitment received one at 07:08:00.762 UTC. All five receipts were verified against the requests and commitments under the retained FreeTSA CA. Only digests and timestamp request metadata were submitted. The first four commitments predate this protocol. Timestamps alone cannot establish pre-publication ordering. The sealed pilot source is preserved in the local protocol archive. Subsequent formatting and type annotations give the repository copy a different file digest. The replayed pooled report and Lean file are byte-identical. The audit metadata records the respective program digests.

## Archive access

The August 24 14 UTC request returned HTTP 403. The [prior archive survey](overlap.md) observed similar refusals in earlier months. No contemporaneous response body establishes the cause. October requests succeeded. The collector now stops on denial, logs it separately from absence, retains request accounting and observes any Retry-After. The existing collector resumed with `--history-from 20261001` for supplemental priority windows only. August 24 at 14 and 15 UTC remain deferred. The December 1–20 queue, single-writer lock, request budgets, free-space reserve and verification watches remain in effect. Do not start a second collector. Reconcile the two deferred hours when the provider permits access.

## Replay

Run from the repository root with the retained research drive and a new output directory. The projection, 75-file manifest, table definitions, pre-recovery predictions, panel and extra hour are digest-pinned. Additional receipts do not silently change the frozen tests.

```sh
set -e
W=../titanskies-data/sigma412/world
R="$W/falsify/review.atrYVw"
P=.venv/bin/python
O=$(mktemp -d "$W/next/replicate.XXXXXX")
"$P" -m research.station.challenge_archive "$W" "$R" "$O/archive75"
for module in policy locked history; do
  "$P" -m "research.station.challenge_$module" "$W" "$O/archive75" "$O/$module"
done
"$P" -m research.station.challenge_limits "$W" "$O/policy" "$O/limits"
"$P" -m research.station.challenge_update "$W" "$R" "$O/archive75" "$O/policy" "$O/supplement"
(cd lean && lake build DecisionEvidence TimingEvidence)
for certificate in "$O"/*/*.lean; do
  file=$(realpath "$certificate")
  (cd lean && lake env lean "$file")
done
```

Use the separate order and wind replay instructions above. To replay the fifth capture, append the following argument to the four-capture protocol command before the output argument.

```sh
--capture "$B/validation-fresh-0708" 33a2f430d23e4b9a94f848fac36430fcecb31da33734ed4501dae28d0059be8d "$B/envelopes/20261224T070741.140679Z"
```
