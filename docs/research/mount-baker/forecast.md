# Forecast impact: connected routing reproduction

20 December 2026. **Gauge-scale forecast impact remains unresolved.** A local rerun of the earlier connected regional component experiment reproduces its small paired responses, but control discrepancies are much larger than the changes at the two gauged reaches. This is not an operational forecast replay and does not establish a warning impact.

We reran `connected.py` and `score.py` using the existing archived real NWM inputs, previously reconstructed groundwater arms, linked tributary boundaries, channel geometry, and USGS observations. The only script modification replaces an import of the event list with the identical list, avoiding an unrelated forcing-file dependency. Width 0.5 m is shown below; the run also covers 0.1 and 1 m for January and December. Paired arms share boundary inflows and all other forcing. January removes all estimated suspect snowfall, a sensitivity bound, not a verified correction. December removes positive departures from the prior forecast, which can include real storm precipitation. The January allocation and states were fitted using this event; it is development evidence, not independent validation.

| UTC event, gauge | Largest 18 h paired difference (m³/s) | Largest control vs archived error (m³/s) | Archived vs observed MAE (m³/s), n | Control vs observed MAE (m³/s) |
|---|---:|---:|---:|---:|
| 2025-01-07 Middle Fork 12208000 | 0.01023 | 1.993 | 2.839, 18 | 3.168 |
| 2025-01-07 Ferndale 12213100 | 0.000053 | 7.386 | 6.982, 18 | 11.664 |
| 2025-12-11 Middle Fork 12208000 | 0.00085 | 34.214 | 127.850, 17 | 117.910 |
| 2025-12-11 Ferndale 12213100 | 0.00037 | 218.641 | 281.964, 18 | 343.095 |

Control and paired peak forecast hours matched at these gauges: January hours 10 and 18, December hours 5 and 18 respectively. Hourly differences summed over 18 hours and multiplied by 3,600 seconds give approximate signed paired volume differences of 434 and -0.22 m³ for January, 38 and 1.3 m³ for December, respectively; hourly samples do not establish exact integrated volumes. Signs reflect control minus paired. Control error and paired maxima need not occur at the same hour. Archived forecast MAE and control MAE are separate diagnostics, not confidence intervals.

At January source reaches 23956206, 23956410 and 24256025, maximum differences were 0.01042, 0.02021 and 0.02141 m³/s, exceeding their respective control maximum errors 0.00443, 0.00469 and 0.00479 m³/s. These are modeled headwater sensitivities, not gauge-validated forecast changes. The fourth source response was below its control error. The prior study describes uncertainty in routing, estimated precipitation and groundwater reconstruction.

The [Ferndale follow-up](ferndale.md) recovered the December 2025 warning’s 18 ft flood stage and examined 18 earlier forecast cycles. A single observed flow at that height provides a comparison point. The paired simulations still lack a dated stage–discharge relationship needed to infer historical stage crossings. The Baker Lake reservoir chain interrupts routing toward Concrete. Missing exact restart states and observation updates preclude operational replay. Other seasonal cases are reconstructed using existing arms and are not held-out validation of independent precipitation corrections. Reconstructed states, upstream contributions, width, nudging and precipitation bounds need independent checks; a full end-to-end rerun with matched states and inputs and historically valid thresholds remains necessary. The separate 2026 USGS study does not supply independent gauge measurements for these 2025 events.

## Reproduction and evidence

The scripts run against reconstructed model inputs in a separate data directory. `connected.csv`, `forecast.csv`, and `scores.csv` are generated outputs. This run does not independently reconstruct the groundwater arms or prove that their archived inputs are correct. See the study replay instructions for acquisition and prerequisites.

## March 15, 2025 development case

An additional 00 UTC March forecast uses newly downloaded v3.0 short-range channel files f001–f018, the prior analysis at 23 UTC, and the archived 00 UTC analysis. This is a new forecast test of the January allocation and parameter estimates, **but March was already examined and explicitly reserved as a development case in the plan**, so it is not independent held-out validation. The 00 analysis forcing valid time is correct; at four source cells its precipitation was 0.299, 2.126, 7.018 and 1.525 mm/h. Archived snow plus rain differed by at most 0.0129 mm/h, consistent with rounded land output. Previous snow storage was approximately 5,000 mm at each cell. The full-snow-removal sensitivity yields 11,701 m³ of overflow contrast across four cells. January-derived allocations predict reach-level analysis drainage contrasts of 73, 2,912, 3,316 and 4,031 m³; their archived analysis-versus-prior-forecast differences are 55, 2,895, 3,260 and 3,990 m³. That product comparison also includes other cycle differences and is not an independent precipitation truth.

The local component run initializes reconstructed groundwater from the 23 UTC bucket flow, applies that estimated reduction in the analysis hour, and keeps subsequent archived lateral inflows and weather fixed between arms. It includes a zero-change sham and half- and full-removal cases, with three channel widths. Full removal is an upper sensitivity rather than a verified weather correction. At width 0.5 m, maximum forecast-hour changes for the four source reaches were 0.000055, 0.001406, 0.002540 and 0.002365 m³/s, all below their respective maximum control errors of 0.005389, 0.004955, 0.004683 and 0.004867 m³/s. Thus even local March effects do not pass the prior error criterion.

At Middle Fork, the maximum paired change was 0.00135 m³/s versus a 0.466 m³/s control-to-archive maximum error; archived and control forecast MAEs against 18 approved hourly USGS readings were 0.273 and 0.367 m³/s. At Ferndale, these values were 0.0000381, 3.784, 7.136 and 9.098 m³/s, respectively. Both control and paired peaks occur at forecast hour 1. Hourly sums imply approximate signed 18-hour volume differences of 47.5 and -0.30 m³ (control minus paired), subject to sampling and numerical precision. Generated hydrographs and hourly comparisons show the control and observations; the tiny differences are not separately discernible on this scale.

The locally archived NOAA gauge metadata lists no category thresholds at Middle Fork and current Ferndale minor stage 18 ft, with no numerical flow threshold. These metadata do not establish the thresholds in force in March 2025; a dated stage-discharge relationship is also missing. No historical crossing can be assessed. This experiment lacks operational restart and assimilation state, relies on the earlier fitted parameters and precipitation assumption, and cannot attribute actual forecast or warning changes.

Replay the March case after acquiring its channel files and USGS data, and generating the model and national-screen inputs. From the forecast directory run `python march/experiment.py`, `python march/check.py`, and `python march/figure.py`. Outputs and download receipts remain local.

## January 1, 2024 multi-hour sensitivity

The new 18 UTC Baker case was not used for the January 2025 parameter fit. The national screen identifies three source cells with saturated prior and ending snow states for every hour from 00 to 18 UTC; all 57 cell-hours met its radar isolation test. Corresponding archived snow rates and matched forcing differ by at most 0.0179 mm/h, consistent with rounded snow output. The three cells contain 261,713 m³ of snowfall over the 19 hours under the one-hour convention. The fourth source cell used in the January 2025 experiment was absent from the near-cap screen and is excluded, not treated as dry.

This test assumes all snowfall in those three already-full cells contributes to overflow, and removes half or all of it from the analysis drainage, using January 2025 allocation weights and groundwater parameters. The 19-hour assumption is a stress case: radar isolation does not independently establish that all snowfall is false, and snow physics, changes to prior storage, and earlier contamination were not independently reconstructed. The unchanged and modified branches use identical later archived inputs and tributary boundaries. A sham produces zero difference; 0.1, 0.5 and 1 m minimum channel widths were tested. The control continuously reconstructs the 19 analysis cycles and 18 forecast hours from the 23 UTC bucket flow; it does not recreate cycle-specific assimilation or operational restart states.

For full removal and 0.5 m width, the forecast-hour results are:

| Reach | Maximum paired change (m³/s) | Maximum control-to-archive error (m³/s) | Interpretation |
|---|---:|---:|---|
| 23956206 | 0.03195 | 0.00923 | Above control error; narrowly passes the 0.01 criterion |
| 23956410 | 0.04992 | 0.00995 | Above control error; narrowly passes the 0.01 criterion |
| 24256025 | 0.05243 | 0.01147 | Control exceeds the 0.01 criterion |
| 24256031 | 0.00145 | 0.00499 | Below control error |
| Middle Fork 12208000 | 0.03190 | 0.69259 | Gauge-scale effect unresolved |
| Ferndale 12213100 | 0.000092 | 37.746 | Gauge-scale effect unresolved; numerical precision matters |

Against 18 approved, unqualified USGS hourly discharge observations, archived forecasts had MAE 1.156 m³/s at Middle Fork and 9.736 m³/s at Ferndale; reconstructed controls had MAE 1.380 and 43.876 m³/s. Both arms peak at forecast hour 5 and 10 respectively. Hourly summed differences imply approximate signed 18-hour volumes of 1,868 and -1.48 m³, respectively, and should not be read as precise integrated discharge. At half removal the source maxima are approximately half as large. Generated paired hydrographs and gauge table give the full values. Current stage thresholds do not establish historically valid flow thresholds, so no threshold crossing or warning impact can be inferred.

This is an out-of-sample event for the earlier parameter fit, not a fully independent validation of physical attribution: the case was selected after inspecting the national screen, estimated storage and allocation are shared assumptions, and no independent correction of the radar precipitation was available. Two reconstructed headwater responses pass the stated numerical control checks but remain sensitivity results; the margin for 23956410 is especially narrow. Gauge-scale effects are not resolved.

Replay the 2024 case after acquiring its inputs and generating the national screen: from the forecast directory run `python event2024/experiment.py`, `python event2024/check.py`, and `python event2024/figure.py`. Outputs and download receipts remain local.

## Forecast replay prerequisites

Run from the copied data workspace's `baker-full/forecast` directory with the study Python environment. First complete the model reconstruction, including `topology.csv`, `upstream.csv`, `ground.csv`, `seasonal_ground.csv`, and `gauges.csv` in `baker-rerun/model`. The Python scripts import that directory and run the model with it as the working directory; no archived symlinks are needed. Run `python connected.py` and `python score.py` for the January and December comparisons (and the other seasonal cases). The source also depends on the model's compiled routing libraries and archived channel inputs.

For March, run `python march/download.py` and `python march/extra.py`. The national audit must also supply `march_reaches.csv` and the March 14 23 UTC land and March 15 00 UTC land, forcing, and channel files under `snow-audit/national/raw/conus`. Then run the experiment, check, and figure commands above. For January 2024, run `python event2024/download.py`; the national screen must supply hourly `hours` and `matches` files from December 31 23 UTC through January 1 18 UTC, and the forcing study must supply `cells.csv`. Then run the experiment, check, and figure commands above. Download scripts contact NOAA and USGS and may fail if historical products are no longer available. These external files, figures, tables, and compiled libraries are not included in the repository.
