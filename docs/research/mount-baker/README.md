# Mount Baker, radar precipitation and modeled runoff

**An isolated precipitation signal repeatedly coincided with a full modeled snowpack at Mount Baker.** In a regional experiment, reducing the estimated contribution changed flow at two modeled headwater reaches beyond their reconstruction errors. At downstream gauges, the errors were larger than the changes. The evidence cannot establish a changed flood forecast or warning.

![Cumulative modeled snowfall and nearby precipitation during the longest run](web/figure.svg)

The chart samples the central model cell every 12 hours and at the final hour of the November 26–December 6, 2024 run. The line at the baseline represents the range of station changes at this scale. The full hourly series comes from `gauges/long.py`. Water equivalent is the depth of water contained in snow, distinct from snow depth.

## 1. How often and where?

The [continuous screen](national.md) paired each of 17,544 hours in 2024–25 across the contiguous US with the preceding model state. We required at least 5,000 mm of snow water equivalent before and after the hour, and at least 1 mm of modeled ground snowfall. The radar peak within 3 × 3 pixels had to reach 5 mm while all 576 outer comparison pixels stayed below 1 mm.

| Peak group | Eligible hours | Matching hours | Eligible cell-hours | Matching cell-hours |
|---|---:|---:|---:|---:|
| Baker | 10,474 | 7,261 | 42,695 | 19,666 |
| Rainier | 1,732 | 0 | 18,644 | 0 |
| Olympus | 602 | 0 | 2,411 | 0 |
| Adams | 542 | 0 | 1,177 | 0 |
| Hood | 238 | 0 | 283 | 0 |
| St. Helens | 227 | 0 | 574 | 0 |

Baker matched in 3,573 hours in 2024 and 3,688 in 2025, across 477 UTC dates. Multiple cells can share one radar return. The 675 consecutive runs do not represent independent storms. Stricter and broader definitions gave 5,195 and 9,443 Baker hours respectively, with no matches elsewhere. Alaska and Hawaii fall outside this comparison. The screen only detects this particular spatial pattern at the storage limit.

## 2. Is the precipitation real?

During the longest run, at least one Baker cell qualified in each of 253 hours. The central cell qualified in 251. Across the full run its modeled snowfall totaled 2,312 mm of water equivalent. Four lower USDA stations 9.4–11.2 km away recorded net precipitation changes of 0–7.62 mm. The fixed location and discrepancy strongly suggest contamination. The stations cannot measure summit snowfall.

The [historical study](history.md) found that the signal disappeared and returned around NOAA’s [Canadian radar interruption](https://inside.nssl.noaa.gov/mrms/2023/06/canadian-radar-changes-and-mrms-outages/) and [restoration](https://inside.nssl.noaa.gov/mrms/2024/02/update-on-canadian-radar-changes-and-mrms/). Software also changed. The [radar and terrain investigation](radar.md) decoded 31 US KATX volumes and found terrain interference at low beam elevations. GOES-18 indicated cloud in 22 of 24 scans at assumed summit height in January 2024. Real snow remains possible. Attribution requires native Canadian volumes and an exclusion experiment. [Environment and Climate Change Canada](https://eccc-msc.github.io/open-data/faq/readme_en/) describes archive requests. No paid order or email was sent.

In 62 selected six-hour windows, radar precipitation reached the flash flood guidance threshold and multisensor Pass 2 stayed below it. Those product substitutions cannot establish false warnings or a population error rate. In the separate continuous screen, 19,551 of 19,666 matching cell-hours had an interpolated accumulation quality index of at least 0.8. Both Pass 1 and National Water Model forcing reached 1 mm in 19,645. The two agreed within 0.05 mm in 19,650 of 19,665 available pairs. Related products can share errors. Radar and forcing were recovered for an hour on November 15, 2024 with no public Pass 1 file. Operational logs would be needed to confirm which input was used.

## 3. Does the signal change streamflow?

The [routing experiments](forecast.md) reconstructed regional groundwater and channel components. In January 2024 we adjusted estimated inputs over 19 analysis hours before an 18-hour forecast initialized January 1 at 18 UTC. The three cells were chosen after screening. Coefficients came from January 2025. Zero removal gave identical arms. Half and full removal bound sensitivity to the assumed input, with no independent estimate of the correct precipitation.

| Reach | Maximum absolute change at full removal (m³/s) | Maximum control error (m³/s) |
|---|---:|---:|
| Middle Fork source | 0.03195 | 0.00923 |
| Glacier Creek source | 0.04992 | 0.00995 |
| Baker source | 0.05243 | 0.01147 |
| Fourth source | 0.00145 | 0.00499 |
| Middle Fork gauge | 0.03190 | 0.69259 |
| Ferndale gauge | 0.000092 | 37.746 |

We required maximum control error below both 0.01 m³/s and the paired change. Only the first two passed, including half removal and all three routing widths. Glacier Creek barely cleared the cutoff. The maxima can occur at different hours. The two gauge series had the same peak hour in both arms. March 2025 failed at all four sources. January and December 2025 also left gauge impacts unresolved. Exact operational restarts, assimilation, reservoir operations and historical threshold conversions were unavailable. Failure to resolve an effect does not establish zero effect.

The [December 2025 Ferndale warning investigation](ferndale.md) examined 18 earlier forecast cycles. Reducing the estimated Mount Baker contribution never changed the first hour that simulated flow reached any of three comparison levels. The two medium-range reconstructions reached the central benchmark six hours later than the archived forecasts. This discrepancy prevents a conclusion about the actual warning.

## 4. What happens when storage fills?

[Component tests](model.md) crossed five caps with original, half and zero snowfall. Raising the ceiling from 5,000 to 5,100 mm shifted about 103,891 m³ from immediate overflow to storage over six hours in January 2025. In a separate 24-hour January 2024 calculation, overflow fell from 332,539 to 113,023 m³. The driver reported a maximum hourly imbalance below 0.0005 mm. [Formal checks and compiled replay](verification.md) found a maximum of 0.000707 mm when recomputing the balance exactly from the binary inputs and outputs. The storage limit depends on when the model updates the layer totals. This longer calculation extends beyond forecast initialization.

In the archived 2024 model states the three cells first showed at least 1 mm of free space between June 8 and 25. At the center, 100 mm became available July 8. In 2025 the corresponding central dates were June 8 and July 6. Four December cells showed no 1 mm deficit in the remaining 503 hours. We did not carry the modified snowpacks through a validated melt simulation. Delayed release and basin water balance remain open questions.

## Relation to previous work

The [Noah-MP technical note, section 3.7.3.6](https://www2.mmm.ucar.edu/wrf/users/physics/phys_refs/LAND_SURFACE/noah_mp_tech_note.pdf#page=138) already describes the cap and transfer into runoff. [Grim, Zhang and Gochis](https://doi.org/10.3389/feart.2022.995424) studied mountain radar coverage, snow and model streamflow. [MRMS research](https://journals.ametsoc.org/view/journals/hydr/18/5/jhm-d-16-0197_1.xml) documents precipitation errors over terrain. The candidate contribution is the repeated Baker signal, its measured overlap with saturated snow storage and its modeled headwater sensitivity. The targeted literature search did not establish publication priority.

## Reproduce the investigation

Use [the scripts](../../../research/mount_baker/) on a local machine with Python 3.12, Git, a Fortran compiler and ample storage. Keep the environment and data outside the checkout. The land scan alone transferred 91.3 GB in ranges. The radar step requires 60 GiB free in addition to what is already stored. Budget further space for the cycles, raw radar and model build. Keep each run separate so later provider corrections remain distinguishable.

```sh
# From the public repository root, choose new sibling paths.
export WORK="$(pwd)/../baker-work"
uv venv --python 3.12 ../baker-env
source ../baker-env/bin/activate
uv pip install -r research/mount_baker/requirements.txt
export MPLBACKEND=Agg
python -m research.mount_baker "$WORK"
python "$WORK/inputs.py"
```

1. Check the [fixed inputs](inputs.md). Run the [historical sampling and guidance comparison](history.md) before the model checks.
2. Run the [national scan](national.md) through the summary, audit and validation. Run [radar, terrain, cloud and station checks](radar.md) from the workspace’s `baker-full` folder.
3. Build and run the [regional model and storage sequence](model.md). From `$WORK/snow-audit/national` run `python march.py` after generating `ground.csv`.
4. Run the [forecast cases](forecast.md) from `$WORK/baker-full/forecast`. Finish the national event and tracking steps after those cases. Preserve local receipts and hashes. A full rerun depends on providers retaining their historical files and range support.

For the synthetic regressions, from the public checkout run `make lean-build` and then `BAKER_PAIRED="$WORK/baker-rerun/model/paired" uv run --frozen --all-extras pytest -q tests/research/mount_baker`. Without the executable the compiled-component tests skip. No API key is required for the local calculations. USGS may rate-limit anonymous downloads. Set `USGS_API_KEY` in the environment if needed.

The publication check used a clean Python environment and a fresh build of the pinned NCAR source. We replayed retained hourly extracts, radar files, observations and model cycles locally, and independently fetched a sample land hour. This checks the analysis against the preserved evidence. It does not certify fresh availability of every external object. Raw observations, local receipts, binaries and generated tables stay outside Git.
