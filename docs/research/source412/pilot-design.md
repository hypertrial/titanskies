# Pooled Input-Only Pilot

`research.station.decision_pilot` combines any number of sealed pilot forecasts without reading GHCNh outcomes. Each capture requires its sealed directory, independently recorded commitment SHA-256 pin, and original raw capture directory. The tool checks the commitment, forecast, capture index, validation protocol and eight recorded code digests. It verifies the decoded source binding, forecast replay, bulletin headers and SHA-512 of each payload. The raw directory must contain the original `index.csv` and exactly the committed set of regular `.bin` files. Duplicate names, duplicate payload digests and symlinked payloads are rejected. This does not independently authenticate the pin, timestamp, release cutoff, or original decoder. Verify the timestamp and trust chain separately as described in [precedence](precedence.md).

Forecast slots are keyed by station, minute and variable. Identical repeated slots count once. Any cross-capture discrepancy in a slot causes the whole station-minute to abstain; any decoded singleton in any capture blocks the station-minute across the pool. Incomplete or internally conflicting quartets also abstain. The denominator retains every eligible quartet, including model ties. The generated Lean certificate bounds, for any common Boolean score, the number of differing scores by the count of different forecast quartets; it does not prove that the supplied data or Python grouping are correct. It gives no accuracy, power, independence or confirmatory credit.

Family coverage associates an eligible station-minute with each raw bulletin family that produced any forecast slot for it. Families can overlap; their station-minute counts do not necessarily sum to the denominator. This association is not a claim that the bulletin was ingested by GHCNh. The counts measure forecast differences, not independent samples. Missing forecasts can differ from numeric forecasts without establishing a resolved publication outcome.

For the two retained captures, the pooled input contains 644 distinct slots, including 16 repeated slots, with no cross-capture slot conflicts. Of 82 station-minutes, five overlap a singleton and four are incomplete or conflicting. Among 73 eligible quartets, seven differ from the named primary and four from the donor primary. Eight header families contribute eligible station-minutes; all seven and four disagreements respectively are in ISAI01 SBBR. The pool covers one ISO week. The maximum possible advantages on the complete fixed denominator are 7/73 and 4/73, subject to all outcomes resolving; changing the denominator changes these bounds. Other validation gates remain open.

## Replay All Four Captures

Run from the repository root. The command creates a fresh output directory. To reproduce an earlier snapshot, use the first two or three captures in the same order. Keep all eligible captures when evaluating outcomes.

```sh
B=../titanskies-data/boundary412
O=$(mktemp -d ../titanskies-data/sigma412/world/next/pilot.XXXXXX)/pooled
.venv/bin/python -m research.station.decision_pilot \
  --capture "$B/validation-fresh-2030" 711e455ad9c23accfead65cf0662b70d98ddb6712494bdaf54bd2bdb5b86db79 "$B/envelopes/20261223T203007.260566Z" \
  --capture "$B/validation-fresh-2046" 669ac7b0b375fa78b11def67d097071646ac16b0c0197fb2a76fe35b74c499c0 "$B/envelopes/20261223T204614.282876Z" \
  --capture "$B/validation-fresh-2106" 3a329edec43981b872863e638060db04841070c577fc63f3ec035cd57880a70d "$B/envelopes/20261223T210649.181982Z" \
  --capture "$B/validation-fresh-2120" 836a64c3b3e8a0a12e3b349a3528dfa478659992ce51244d4602fae73b2dd5dd "$B/envelopes/20261223T211953.731102Z" \
  --output "$O"
F=$(realpath "$O/Pooled.lean")
(cd lean && lake build CorrectionEvidence && lake env lean "$F")
```

## Third Capture

A 610-second focused subscription beginning December 23 at 20:56 UTC delivered 80 notices. Thirteen distinct payloads passed verification. Eleven decoded, including four multi-station frames, and two were unsupported. The supplemental input commitment was signed at 21:07:06.806 UTC. OpenSSL verified the receipt against the request and manifest using the retained CA. The announcement and delivery times do not establish which versions reached GHCNh or when the outcome first became public.

The three captures yield 1,044 deduplicated slots at 132 station-minutes. Nine overlap singletons and four are incomplete or conflicting. Of 119 eligible keys from ten nominal families in one week, eight differ from named primary and five from donor primary. ISAI01 SBBR accounts for seven and four. ISIE01 SOCA accounts for the remaining one in each comparison. At station 81405 at 21:00 UTC, the positional model forecasts missing temperature and pressure, speed 0.3 m/s and direction 10°. The named and donor models forecast numeric quartets. An absent station row would remain unresolved.

The kernel-checked upper bounds on a complete fixed denominator are 8/119 (6.72 points) and 5/119 (4.20 points). More eligible forecasts have lowered the attainable differences on this panel. Do not select only disagreements post hoc. A new locked design needs independent families rich in repeated occurrences and a separate power simulation. The [validation gates](validation-gates.md) remain unmet. No GHCNh outcome was opened for these forecasts.

## Fourth Capture

The focused subscription beginning December 23 at 21:13 UTC received 105 notices. Seventeen distinct payloads passed integrity verification. Five decoded, including three multi-station frames. Ten were unsupported and two were outside the profile. The timestamp receipt at 21:20:27.626 UTC verified against the request and manifest with the retained CA.

The four-capture pool contains 1,093 distinct slots, 16 repeated slots and no cross-capture slot conflict. Eleven station-minutes overlap singletons and seven are incomplete or conflicting. Of 121 eligible quartets across ten families in one week, nine differ from named primary and six from donor primary. ISAI01 SBBR contributes eight and five, ISIE01 SOCA one and one. The Lean upper bounds on possible advantages for a complete fixed panel are 9/121 (7.44 percentage points) and 6/121 (4.96 points). These are input-only differences. No publication outcomes were scored.
