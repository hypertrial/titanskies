# Formal checks of Mount Baker snow storage

The [January experiments](README.md#4-what-happens-when-storage-fills) reproduced with a fresh build of the NCAR snow routine. The storage limit is conditional. The routine removes the excess calculated from one stored total, then sums the layers again. Those totals can differ.

## What the proof establishes

Let `P` denote the value of `SNEQV` on entry to the limit check, `L` the sum of ice and liquid across active layers at that instant, and `C` the storage limit. In exact arithmetic the layered branch implements

    excess = max(0, P − C)
    final storage = L − excess = min(P, C) + (L − P)
    final storage + flow rate × duration = L

When `P = L`, final storage cannot exceed the limit. If a pack already at the limit gains only snow and both totals reflect that addition, all the additional mass becomes overflow. Raising the limit for the same incoming state cannot increase immediate overflow. These statements require a positive time step, positive bottom ice and thickness, nonnegative layers and enough bottom ice to remove the excess. In particular, a proof of mass conservation alone cannot establish that the bottom layer remains physically valid.

[Lean](../../../lean/BakerMain.lean) proves the mass identities, conditional limit, ice and monotonicity properties over arbitrary scaled integers, and conservation across a sequence of connected steps with signed residuals. The executable also checks individual observed states and water budgets and verifies the rounded volume for each experiment. The volume calculation sums overflow depth in mm times cell area in m² and divides by 1,000. It uses exact integer representations of the binary values, requires a strict half-unit rounding interval and rejects ties. Lean proves uniqueness inside this interval.

[Z3](../../../research/mount_baker/water_proof.py) checks the ordered assignments in [NCAR SNOWWATER](https://github.com/NCAR/wrf_hydro_nwm_public/blob/e7185cbd318e43bfb7796aaa87fc169a3eecaffb/trunk/NDHMS/Land_models/NoahMP/phys/module_sf_noahmplsm.F#L6111-L6126). The checker requires the reviewed source hash and branch text for a compiled run. The guard and layer summation are transcribed explicitly. The five assignments are interpreted in order. With real arithmetic, each negated property must be unsatisfiable, including preservation of density through the bottom layer update when thickness remains positive.

For IEEE binary32 with nearest-even rounding, Z3 also proves finite nonnegative overflow rate, positive rate on the active branch, positive remaining bottom ice, monotone excess before division, and the rate comparison between the 5,000 and 5,100 mm endpoints. This covers all representable inputs with stored totals 4,900–5,500 mm, limits 5,000–5,100 mm, bottom ice 3,000–5,500 mm and a 3,600 s step. Those rate and ice calculations are independent of thickness. The exact real-number conservation theorem does not carry over unchanged to floating point.

## A counterexample in the Fortran implementation

In the compiled study driver, start with 5,000 mm, depth 10 m, three dry layers and temperature 270 K. Apply snow at 0.001 mm/s for an hour, then 1 mm of rain over the next hour without snowfall. The second step returns **5,001 mm of storage and zero overflow** at a 5,000 mm limit. The earlier total remains 5,000 mm when the branch tests it. `SNOWH2O` has already added liquid to the layers. The final sum includes that liquid. The compiled result agrees with the binary32 transition, and the Lean trace checker rejects the equal-total assumption as expected.

This synthetic example rules out an unconditional storage ceiling. It does not show water creation, or establish that a rain event caused the historical signal. All archived steps in this experiment have zero rain, ponding and bottom drainage.

## Compiled replay

The [build harness](../../../research/mount_baker/water_fortran.py) compiles the original physics module twice in a temporary directory, exposing the private routine as in the study build. A second build records the raw bits immediately before and after the branch. Both use the study driver with the unrelated groundwater mode removed, a selectable limit and a check for nonzero ponding. The four driver outputs must match between builds, agree at binary32 precision with each archived row and match the pinned output digest. The replay pairs rows by event, limit, snowfall fraction, cell and hour, checks the cell area and rejects missing, duplicate or extra rows. The binary32 calculation must reproduce every observed bottom ice, bottom thickness, flow rate and final storage bit pattern. Each case starts from the same reconstructed state across limits, with initial storage clipped to 5,000 mm.

The replay under GNU Fortran 16.2.0 covered 225 cases and 1,560 hourly steps. Lean verified all 60 totals across five limits and three snowfall fractions for four events. The full snowfall endpoints are shown in cubic metres.

| Experiment | Duration | 5,000 mm | 5,100 mm |
|---|---:|---:|---:|
| January 2024 | 24 h | 332,539 | 113,023 |
| January 2025 | 6 h | 103,891 | 0 |
| March 2025 | 1 h | 11,701 | 0 |
| December 2025 | 1 h | 37,916 | 0 |

For equal initial storage and equal total input, Lean proves that the difference in ending storage equals the reduction in overflow plus the difference in signed residuals. The replay separately checked the increase in final storage from the layers' returned water equivalents and cell areas. Rounded to cubic metres, the increases were 219,516, 103,891, 11,701 and 37,916 in table order.

The largest absolute residual printed by the binary32 driver was 0.00048828125 mm. Recomputing the hourly balance exactly from the binary32 starting storage, snowfall rate, duration, ending storage and returned overflow depth gives a larger maximum of **0.0007068775594234467 mm**. The first calculation rounds at the scale of total storage. The largest observed overshoot was 0.00048828125 mm. The independent trace and budget checks allow 1/1,024 mm, two binary32 spacings at 5,000 mm. This is a finite replay acceptance criterion. It gives no universal bound on accumulated rounding error.

## Radar and routing evidence

The [evidence checker](../../../research/mount_baker/water_evidence.py) requires 17,544 ordered hours, unique cell keys and complete counts for all six peak groups. Z3 evaluates the radar threshold on exact decimal values from the retained tables. Python groups by hour and Lean independently counts the supplied hourly classifications. The result was 7,261 of 10,474 eligible Baker hours (69.3%), 19,666 matching cell-hours, a longest run of 253 hours and zero matches in the other five groups.

For the January 2024 routing experiment the checker requires a complete grid of 226 reaches, 37 time steps, three widths and three removal levels, including an unchanged zero-removal control. At each reach and time step the archived flow must agree across all runs, and the control flow must agree across removal levels for each width. Python computes maxima over the final 18 forecast hours from the archived decimal records. Z3 checks the comparisons with the 0.01 m³/s error threshold and the paired change. Two of four headwater reaches passed at all three widths and both nonzero removal levels. Both gauge errors exceeded the corresponding changes.

These are checks of the archived evidence. They assume the site mapping, radar decoding, prior-state flags, model inputs and routed series. They do not prove the channel routing implementation or the physical origin of the radar signal.

## Reproduction

From the repository root, install the locked Python environment and Lean toolchain per the [README](../../../README.md#make-commands). Run `make verify-water` for proofs and synthetic tests. The archived runs need the external [study workspace](README.md#reproduce-the-investigation), including the storage, national and January 2024 routing inputs and outputs. Set `BAKER_STUDY="$WORK"` when running `make verify-water` to include the optional archived radar and routing tests. The compiled replay below requires both storage tables. No downloads occur in the verifier.

```sh
make verify-water
source_file="$WORK/baker-rerun/model/wrf-hydro-source/trunk/NDHMS/Land_models/NoahMP/phys/module_sf_noahmplsm.F"
.venv/bin/python -m research.mount_baker.verify_water --source "$source_file" --study "$WORK"
```

Set `FC` to the GNU Fortran executable if needed. For a separate macOS linker, set `CC` and `FC_LIB_DIR` as in the [model build](model.md). With only `--source`, the checker compiles both builds and runs the synthetic example. The required unmodified source SHA-256 is `1e84c5867b3b7b5b031283e2eef76722bd9067020697a2cc271b2f8631421205`. The [replay code](../../../research/mount_baker/verify_water.py) binds the ordered input values and the four returned binary32 values per step from `newyear_storage.csv` and `extended.csv`. A changed edition or different numeric build requires investigation before updating a digest.

The trusted boundary includes data extraction, unit and time conventions, reconstructed layers and cell areas, the Fortran compiler, the source translation and the Lean and Z3 runtimes. Only the cap branch has symbolic implementation checks. The surrounding snow physics executes in the compiled replay. The evidence cannot prove radar contamination, establish a real-world precipitation correction or determine a downstream forecast or warning impact.
