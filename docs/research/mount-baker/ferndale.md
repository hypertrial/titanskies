# Did Mount Baker snow change the Ferndale flood forecast?

**Reducing the estimated Mount Baker contribution changed simulated river flow slightly. At all three comparison levels, the first crossing hour stayed the same or neither simulation crossed within the forecast window.** The radar signal was present before the December 10, 2025 warning. The two longer forecasts reached a flow associated with flood stage six hours earlier than our reconstructions did. That timing error leaves the effect on the official forecast and warning unresolved.

The [snow-storage checks](verification.md) establish how the model can transfer snow into runoff. The downstream tests below use [regional routing](forecast.md) and archived observations. Lean and Z3 do not verify these December forecast scenarios or the warning decision.

## What was known before the warning?

All times below are UTC. Ferndale is on the Nooksack River in Washington. The National Weather Service (NWS) identifies the forecast point as NKSW1. The [NWS user guide](https://www.weather.gov/media/owp/operations/nwps_user_guide.pdf) distinguishes National Water Model guidance from official river forecasts.

| December 2025 | Evidence |
| --- | --- |
| 10th, 02:00 | Last qualifying hour in the four study cells before the warning. Snow continued outside the radar isolation criteria. |
| 10th, 16:03 | [Whatcom News](https://whatcom-news.com/nooksack-river-forecast-to-reach-moderate-flood-stage_233287/) reported a 21.2 ft forecast crest before a Ferndale warning. This is the article time. The underlying forecast issue time is unknown. |
| 10th, 17:42 | The [original Seattle warning](https://mesonet.agron.iastate.edu/wx/afos/p.php?e=202512101742&pil=FLWSEW) specified an 18 ft flood stage and forecast a 21.4 ft crest on December 12 at 00:00. It was 9:42 a.m. Pacific time when the warning was issued. |
| 11th, 00:00 | The [previously studied forecast](forecast.md) began 6 hours 18 minutes after the warning. That run could not have caused the initial warning. |
| 11th, 01:32 | An [NWS update](https://mesonet.agron.iastate.edu/wx/afos/p.php?e=202512110132&pil=FLSSEW) raised the predicted crest to 22.3 ft. The revision alone does not identify its cause. |
| 11th, 11:30 | [USGS station 12213100](https://waterdata.usgs.gov/monitoring-location/12213100/) recorded 18.00 ft and 24,200 cubic feet per second (ft³/s) together. |

We also searched the [Iowa Environmental Mesonet archive](https://mesonet.agron.iastate.edu/cgi-bin/afos/retrieve.py?pil=FLWSEW&fmt=text&limit=999&sdate=2025-12-06&edate=2025-12-13) for Seattle flood warnings and statements (`FLWSEW` and `FLSSEW`) around the four storage experiments. The query windows were December 29, 2023 to January 4, 2024 and January 4–10, March 12–18 and December 6–13, 2025. Only the December 2025 search returned Ferndale segments. Some queries returned no records, so the search cannot rule out other communications.

## Which earlier forecasts covered the flood?

We selected [National Water Model](https://water.noaa.gov/about/nwm) v3.0 cycles initialized on December 10 whose complete channel output appeared in the public archive before 17:42. We checked object creation times separately from initialization times. These timestamps cannot establish when forecasters saw or used the guidance.

| Forecast | Cycles examined | Last valid time examined | Archive timing |
| --- | ---: | --- | --- |
| [Short range](https://storage.googleapis.com/storage/v1/b/national-water-model/o?prefix=nwm.20251210%2Fshort_range%2F&fields=nextPageToken,items(name,timeCreated)&maxResults=1000) | 16 hourly starts, 00–15 UTC | December 11, 09:00 for the last run | The 15 UTC run was complete by 16:47. The first 16 UTC file appeared at 17:46. |
| [Medium range, member 1](https://storage.googleapis.com/storage/v1/b/national-water-model/o?prefix=nwm.20251210%2Fmedium_range_mem1%2F&fields=nextPageToken,items(name,timeCreated)&maxResults=1000) | 2 starts, 00 and 06 UTC | December 12, 06:00 for both | Complete by 06:26 and 12:30 respectively. The 12 UTC output began appearing at 18:23. |

The archive links return the first page of each listing. To check later cycles, pass each response’s `nextPageToken` as `pageToken` until no token remains. Compare the `timeCreated` values of the `channel_rt` and `channel_rt_1` files with the warning time.

Only the two medium forecasts extended to the predicted crest. We checked all 18 hours of each short forecast and the first 54 and 48 hours of the two medium forecasts. The 431 downloaded channel files comprised 288 short-range, 102 medium-range and 41 hourly analysis files. The archive listings covered all 240 leads per medium cycle. We did not test other ensemble members, forecasts initialized on earlier dates or the Skagit route through Baker Lake.

## How much did the simulated flow change?

The table uses the longer history starting December 9 at 00 UTC and a 0.5 m minimum channel width. The 00 UTC run included 217,562 m³ of screened snowfall through initialization. The 06 UTC run included 247,625 m³ because additional snow qualified through 02 UTC. Both runs applied the full estimated reduction after allocating snowfall to each reach and limiting removal to available drainage. All values are Ferndale flows in m³/s. The crest column uses the time named in the original warning, regardless of when a model's own peak occurred.

| December 10 start | Archived flow at predicted crest | Simulated reduction at that time | Largest absolute change over window | Largest control discrepancy from archive |
| --- | ---: | ---: | ---: | ---: |
| 00 UTC | 1,069.64 | 0.176 | 2.08 | 328 |
| 06 UTC | 998.92 | 0.135 | 2.76 | 291 |

Across the tested widths and histories, the largest estimated snow-related change **at the predicted crest time** was **0.0165%** of archived flow. The largest absolute change from estimated snow removal at any tested hour was 2.79 m³/s. In a separate extreme test we removed all new groundwater and surface inflow at both modeled headwaters, including ordinary runoff. The largest change at the predicted crest was about 0.75% of archived flow. This test gives context for the size of the response. It is not a physical upper bound.

### Did the crossing hour change?

The USGS measurement gives one event-specific comparison point. A full historical relationship between river height and flow would be needed to convert a simulated hydrograph to water levels. We compared the first hourly value at or above 24,200 ft³/s and repeated the calculation at 23,700 and 24,400 ft³/s, the flows observed at 11:00 and 12:00. No comparison level represents an official warning rule.

| December 10 start | Archive first reached 24,200 ft³/s | Reconstructed control | With estimated removal |
| --- | --- | --- | --- |
| Medium 00 UTC | December 11, 17:00 | December 11, 23:00 | December 11, 23:00 |
| Medium 06 UTC | December 11, 15:00 | December 11, 21:00 | December 11, 21:00 |
| Short 15 UTC | December 11, 09:00 | Never within 18 hours | Never within 18 hours |

The other 15 short forecasts stayed below the central benchmark within their windows. The two medium controls crossed **six hours late**. The final short control missed a crossing altogether. These discrepancies limit what the paired results can tell us about the issued forecasts.

### What the 504 checks counted

The main history contributed 432 checks (18 cycles × 8 scenarios × 3 flow levels). Repeating three cycles with an earlier start added 72. Of the 504 checks, 63 verified that unchanged inputs produced identical flows. The other **441 checks** changed inputs. Many shared the same forecast and none represents a separate flood event.

We evaluated those same 441 checks two ways. First, we compared the reconstructed control with the modified simulation. Second, we subtracted the simulated change (control minus modified flow) from the archived flow at each hour. This second calculation assumes the reconstruction error stays the same after the change.

| Comparison | Both reached the level at the same hour | Neither reached it within the window | Timing or crossing status changed |
| --- | ---: | ---: | ---: |
| Reconstructed control versus modified simulation | 84 | 357 | 0 |
| Archive versus adjusted archive | 126 | 315 | 0 |

Only the two medium forecasts contributed crossing times in the first comparison. The second also counted the final short forecast. The repeated checks cannot establish the probability of a warning changing in another storm.

## How the tests were constructed

1. **Screen snow.** Apply the [national screen](national.md) to the four study cells at zero-based row and column (3132, 573), (3133, 572), (3133, 573) and (3134, 573). Require the prior near-cap flag and the isolated radar match. From December 9 at 01 UTC through December 10 at 15 UTC, 38 cell-hours qualified. Multiplying snowfall water equivalent in mm by cell area in m² and dividing by 1,000 gives **247,625 m³**, about 248 million litres. This is estimated snowfall across the extended window. The amount attributable to radar error, converted to overflow or delivered to Ferndale is unknown.
2. **Set the history.** Start the main reconstruction at December 9, 19 UTC. Repeat both medium runs and the 15 UTC short run from December 9, 00 UTC to allow earlier differences to persist across a possible model reset. Use hourly analyses through each initialization. Hold forecast weather and boundary tributaries fixed. Remove no additional snowfall after initialization.
3. **Change drainage.** Use January-derived fractions of about 0.249 and 0.344 for Middle Fork and Glacier Creek reaches 23956206 and 23956410. Limit the hourly subtraction to available bottom drainage at each reach. Carry the resulting storage deficit forward using the fitted exponential groundwater response anchored to archived bucket flow, allowing spill above 0.955 m³/s at Glacier Creek. The fractions are empirical estimates. Individual summit cells can drain toward a different basin.
4. **Route to Ferndale.** Use the [connected channel calculation](../../../research/mount_baker/sources/baker-full/forecast/connected.py) to reach 23955772. Run unchanged and half-removal scenarios at 0.5 m minimum width, then full estimated removal and the extreme inflow test at 0.1, 0.5 and 1 m each. Unchanged inputs produced identical paired flows. Check the first crossing within each forecast window separately for each flow level.

## The later December 11 run

The 00 UTC December 11 experiment reduced positive precipitation differences relative to a prior forecast. That change could remove real precipitation. The two reconstructed Ferndale series agreed through forecast hour 13 at all widths. Their largest difference was 0.000366 m³/s, below the archive's 0.01 m³/s reporting increment. Both reached 24,200 ft³/s at hour 2, compared with hour 5 in the archive. Neither that result nor the later warning revision establishes a causal link.

## Evidence and limits

The analysis used the [regional study inputs](forecast.md#forecast-replay-prerequisites), USGS parameters 00065 and 00060, NWS bulletins and public channel files. The additional December analysis scripts, downloaded data and per-run tables remain in the external study workspace under `baker-issued-forecast/`. The repository's standard checks do not rerun this extension.

A stronger attribution would require the original restart states and observation updates, independently checked drainage and precipitation, a dated stage–discharge relationship and records identifying which guidance informed the warning. The results weigh against a large effect in these scenarios. They cannot rule out a smaller operational influence.
