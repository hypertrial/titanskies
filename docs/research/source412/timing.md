# GDAS Deadline Timing Test

This exploratory test asks whether correction precedence is explained by a batch deadline applied to the **GDAS receipt proxy**. It uses the digest-pinned December 21 policy projection, not a GHCNh processing log. Original-first and correction-first both fall back to the other version when the preferred field is missing. A frame pair receives one shared choice across its station rows and four fields. Each original/correction pair is tested separately; this is not a replay of a cumulative sequence of multiple corrections. A numeric published comparison constrains the prediction; an unavailable comparison is unconstrained. This distinction matters because unavailable can reflect flags or another source, not a literal blank.

Of 1,186 projected rows, 958 have a usable proxy and belong to 59 frame pairs. Twenty-eight pairs require correction first, four original first, and 27 permit either. Thus 32 pairs are informative. They include 883 station rows at 254 station IDs, but only 66 station rows at 26 station IDs individually distinguish the choices. They span 16 observation timestamps. Stations, fields, repeated frames and hours are dependent, not independent trials. No numeric pair rejects both orders. Treating every unavailable value as an actual missing output instead would make both choices fail for 11 of the 59 pairs; this stronger assumption is not justified by these comparison vectors and is not evidence of blank raw fields.

A single global elapsed-minute threshold, with correction preferred on or before it, fits at most 28 of 32 informative pairs. Reversing the direction also fits at most 28. Nine pairwise conflicts have equal delays and opposite requirements. Four occur at 50 minutes, three at 66 minutes and two at 95 minutes. At 05 and 12 UTC on December 19, station 86695 requires opposite precedence at that same delay. [TimingEvidence.lean](../../../lean/TimingEvidence.lean) checks those supplied numeric quartets and proves that any deterministic choice based only on equal delays cannot fit both. It does not authenticate the timestamps, values or proxy.

An independently fitted early-correction threshold for **each observation timestamp** fits all 32 pairs across the 16 timestamps. This is a highly flexible retrospective fit, not a forecast or evidence for a real production schedule. At 05 UTC, delays 36, 50, 66 and 95 minutes require correction, original, original and original respectively. An early cutoff can fit them; the reverse direction cannot. Separate thresholds for each timestamp can therefore evade the global conflict. Other rules using absolute time, clock hour, bulletin identity or processing state remain possible.

For a descriptive out-of-time exercise, the first 10 informative timestamps, through December 19 at 12 UTC, are training; the remaining six are holdout. The global early-delay model fits 21 of 25 training pairs, and all training-optimal thresholds fit 7 of 7 later pairs. The reverse-direction model also fits 21 of 25 and 7 of 7. These holdout pairs all favor correction, so the result is consistent with the constant correction-first baseline, which also scores 7 of 7. The split and hypothesis were chosen after inspecting the same data; this is not a blinded validation or an independent replication.

The code also evaluates thresholds on absolute GDAS receipt minutes and receipt minute-of-day, in each direction. For the early absolute-time model the training optimum is 21/25 and different equally optimal training thresholds score between 1 and 7 of 7 on holdout. The early time-of-day model fits 22/25 and 6/7. This range preserves all training-optimal threshold intervals rather than selecting the best using holdout outcomes. Clock boundaries, receipt rounding and unknown GHCNh ingestion times limit interpretation. These comparisons do not establish which clock production uses.

## Replay

From the repository root, with the research Python environment and a fresh output directory:

```sh
T=$(mktemp -d ../titanskies-data/sigma412/world/next/timing.XXXXXX)
scripts/run_python.sh -m research.station.decision_timing \
  ../titanskies-data/sigma412/world/next/policy1/21.json \
  "$T/output"
(cd lean && lake build TimingEvidence)
```

The script verifies the input SHA-256 through `checked` and `POLICY`, checks that each retained frame pair has one observation time and delay, and emits group-level fits, exhaustive threshold representatives, the chronological split and equal-delay conflicts. It does not independently reconstruct the projection. Lean checks the supplied witness and general logical implication, not the Python counts, threshold search, extraction, station linking, archive completeness or GDAS/GHCNh clock equivalence. See [precedence](precedence.md) for reconstruction and other limits.

## Upper Bound for Any Delay Function

The generated `Delay.lean` checks 32 supplied preferences grouped by identical delay. Any deterministic Boolean choice from delay alone must agree within each group. Its score is bounded by the sum of the majority counts, even if it uses an arbitrary lookup table. The replay records every delay where original-first wins a strict majority in `original_first_delays`. Ties go to correction. Lean checks the score of that lookup and the separate constant-correction baseline (`always_correction`). Both attain the upper bound of 28 in this sample. This result is stronger than the threshold search. It is conditional on the Python extraction of the votes. The generator rejects a mixture of available and missing clocks within a pair. With the output directory from the command above, run the following from the repository root.

```sh
F=$(realpath "$T/output/Delay.lean")
(cd lean && lake env lean "$F")
```
