# Historical radar and guidance replay

At 48.775° N, 121.825° W, the six-hour radar estimate often differed sharply from surrounding pixels. We sampled four dates per month from November 2020 through December 18, 2026 with seed 20261223, assigning one date to each synoptic hour. The fixed sample contains 296 windows. July 19, 2021 at 18 UTC was unavailable and remains explicitly missing. A spike required at least 50 mm and at least 40 mm above the median of 952 surrounding pixels at Chebyshev offsets 2–15. These breakpoints were chosen after inspecting the record.

| Period ending in UTC | Spikes / usable windows |
|---|---:|
| Through August 24, 2022 at 12 | 0 / 87 |
| Through June 12, 2023 at 12 | 32 / 38 |
| Through November 28, 2023 at 14 | 0 / 22 |
| After restoration | 146 / 148 |

On June 12, 2023, the rate fell from 7.4 mm/h at 15:30 to zero at 15:32. On November 28 it rose from zero at 14:32 to 17 mm/h at 14:34. The timing aligns with NOAA’s Canadian radar changes, but simultaneous software changes and a single interruption limit attribution. The August 25, 2022 daily field reported 109.8 mm while its hourly fields summed to 0.1 mm. This prevents dating onset precisely. Instantaneous rates cannot substitute for continuous accumulation.

The 62 comparison times were selected in the earlier terrain investigation and fixed draw. Their timestamps are selection metadata. At row 622, column 817, we sample six-hour MRMS radar precipitation, FLASH ratio, multisensor Pass 2 precipitation and radar accumulation quality. We compare the two precipitation estimates to the same six-hour guidance retrieved for each time. All 62 changed sides of the threshold. This selected series cannot estimate the probability of a reversal in the wider population.

From the initialized external workspace, run the following with the study environment active.

```sh
cd "$WORK"
python baker-followup/history/replay.py --raw history-cache --output draw.csv
python baker-followup/history/replay.py --edges --raw history-cache --output edges.csv
python baker-followup/history/replay.py --minutes --raw history-cache --output minutes.csv
python baker-followup/history/canadian.py --raw casag
python baker-rerun/ffgstudy/replay.py --raw history-cache --output baker-rerun/ffgstudy/guidance_comparison.csv
```

The last file is required by `model/checks.py`. The hourly windows cover August 24–25, 2022, June 4–13 and November 27–29, 2023. The two-minute retrievals cover the June and November changes. Each full compressed grid is cached. Use a new directory for revisions. The [Canadian historical viewer](https://climate.weather.gc.ca/radar/index_e.html) supplies CASAG images for January 6–7, 2025, not native volumes. The [NOAA MRMS archive](https://noaa-mrms-pds.s3.amazonaws.com/index.html) and [Iowa Mesonet FFG API](https://mesonet.agron.iastate.edu/api/#ffg_bypoint) can change or retire inputs.
