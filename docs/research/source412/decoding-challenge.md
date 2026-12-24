# Challenge to the Code-9 Wind Interpretation

This retrospective control checks the wind result against original bits and an independently retained publication projection. It does not show that the GHCNh production implementation uses any particular indexing algorithm.

## Descriptor and Sample Scope

In the pinned ecCodes WMO Table B definitions, descriptor 008023 is a six-bit first-order-statistics code; 011001 is a nine-bit direction in degrees, and 011002 is a twelve-bit speed with scale 1 in m/s. The WMO [code table](https://codes.wmo.int/bufr4/codeflag/_0-08-023) labels value 9 as the sample standard deviation estimate. The table label identifies the encoded statistic; absent the source observations, it does not establish that the producer calculated a standard deviation correctly. In particular, a directional standard deviation is not an ordinary wind direction merely because its numeric value lies within 0–360.

Of 65,768 subsets in 4,200 supported, digest-checked frames in the retained replay, 48,931 have code 9 and 16,837 have a missing or absent first statistic in the retained representation (10,987 with two occurrences and 5,850 with one). Code-9 counts by master table version are 2,194 for 15, 1,404 for 16, 983 for 28, 37,255 for 33, and 7,095 for 38. Across those 48,931 subsets, 8,195 have both secondary wind fields present; 40,736 have missing secondary speed and 40,624 have missing secondary direction. These missing counts overlap. Among complete pairs, one equals its own primary wind pair, and none has a secondary direction value above 360. Neither condition establishes the producer's computation. The inventory is filtered and partially supported, not a census of all weather observations or archive messages.

## Competing Interpretations

The frozen December 21 census contains 1,325 available target keys with at least one code-9 positional candidate, after the census's existing target-identity exclusions. The separately generated publication projection supplies the pair only when both fields have the expected WMO identity, source, report type, and blank measurement and quality flags. Of these keys, 89 lack a unique eligible publication pair, 42 have multiple code-9 candidate frames, and 474 have an incomplete selected secondary pair. This leaves 720 comparisons. These groups partition the 1,325 keys; they should not be confused with the larger pre-exclusion population.

| Interpretation on the 720 comparable keys | Exact pair matches |
|---|---:|
| Addressed donor's secondary pair | 720 |
| Target's primary pair | 0 |
| Addressed donor's primary pair | 0 |
| Any primary pair in the same selected frame | 0 |
| Swap the raw nine-bit direction and twelve-bit speed values before applying their respective destination scales | 58 |

The swapped control is a deliberately specified numeric reinterpretation, not an asserted alternative BUFR layout; equal or zero values can make such comparisons non-discriminating. The zero primary matches hold only for the selected supported frame, not every possible correction, transmission or bulletin. The controls are conditional, retrospective comparisons and do not estimate a population error rate.

## What the Byte and Lean Checks Establish

The script checks the frozen manifest, every retained container used in the replay, each frame digest, the replay and publication projection digests, and the census and table definitions. For every code-9 subset it reads the statistic, secondary wind bits and reset directly at the supplied replay offsets. It checks both the primary and secondary pairs against the replay's values, and checks that the code and reset are 9 and missing respectively. It reads the publication pairs separately from `joined.json` and requires agreement with the census values, independently of the stored model predictions. It recomputes positional addresses from transmitted subset widths and compares the stated alternatives from the bits.

The generated Lean file contains 720 kernel-checked certificates that each supplied 70-bit slice contains code 9, the missing reset, and the stated matching wind pair. It does **not** prove frame hashes, descriptor expansion, offset discovery, all subset widths, observation extraction, the table's interpretation, or the inventory's completeness. The bit locations and replay inventory originate from the existing table walker, so this is not an independent full BUFR decoder or independently authenticated publication. Earlier certificates provide additional conditional checks of station addresses and primary collisions; this challenge does not replace them.

## Reproduction

Run from the TitanSkies root using the retained data and Python environment. The output prefix must be unused; the generated JSON and Lean file stay outside the repository. This specific sample and pinned inputs cannot be silently replaced by a later backfill.

```sh
D=../titanskies-data/sigma412/world
P=.venv/bin/python
"$P" -m research.station.challenge_decode \
  "$D/five.56kKAH" "$D/falsify/review.atrYVw" \
  "$D/next/decisions/21/joined.json" "$D/next/falsification2/decode"
"$P" -m pytest -q tests/research/test_falsify_challenge_decode.py tests/research/test_falsify_bits.py
L=$(cd "$D/next/falsification2" && pwd)/decode.lean
(cd lean && lake build WindEvidence && lake env lean "$L")
```
