# How Far Did the Rainfall Discrepancies Travel?

**Technical report • 24 December 2026 • Public evidence only**

[Forecast experiment](forecast-verification.md) · [Lean checks](forecast-proof.md) · [Original rainfall comparison](rainfall-impact.md)

## Evidence for Station Misassignment

The evidence strongly supports station misassignment in selected rainfall records. The most precise claim is that a repeatable position rule predicts another station’s reported amount while the named station has a different reading. No production trace identifies the responsible decoder or stage. The first detected positional examples are dated April 1. An April 22 archive lacked the fields and a May 2 edition contained earlier observations. Treating April 1 as the deployment date would confuse observation time with publication. See the [archive timeline](timeline.md) and [field evidence](trace.md). Temperature, wind and station pressure also show positional matches, while dew point can stay with the named station. We identified no specific downstream decision involving those fields.

The [original product comparisons](rainfall-impact.md) support 847.2 versus 0.7 mm at Daugavpils on July 5 and the Osaka discrepancy. Errors can go in both directions. The 343 and 63 counts are **exclusive** crossings. Including 13 shared events gives 356 and 76. Only 2.68% of the original candidate days qualified. Neither that selection nor the forecast sample measures global bias.

We cannot estimate the proportion of protected grids. CHIRPS has a direct SSOD route. We also cannot certify operational models and reanalyses as universally unaffected. The public draft to NOAA is unsent in the project record. The state of any provider fix is unknown. Filtering every Source 412 value loses coverage and can introduce new bias. Preserve the source, station, duration, flags, original units and version. Compare exclusions against validated substitutions and disclose missing observations.

## Results by Pathway

| Route | Strongest observed result | Limit on interpretation |
|---|---|---|
| NOAA statistics | Three sets of released monthly statistics reproduced. One daily Osaka source-2 value traced directly. | Historical September selection and exact build unavailable. |
| Independent verification | Osaka MAE order reversed. September 6 event classification changed with just 12 substitutions. | New retrospective analysis. No historical agency score identified. |
| CHIRPS | Station listings and documented feed exposure. | Accepted amounts, alternate feeds, weights and vintage missing. |
| Research and software | Tokyo value propagated through an executable export. A public project reports 2026 ingestion. | No changed paper, actual download or third-party conclusion established. |
| Triggered decisions | Examined a real no-payment decision, settlement rules and warning systems. | No connected input and decision record. |
| Assimilation | One GDAS prepared cycle preserved the two stations separately. | No evidence of actual use, rejection or forecast change. |

### NOAA Releases

[The original comparison](../../../research_notes/source-412/REPORT.md) and the follow-up joins distinguish the 21,629 complete comparison days from 229 daily source-2 signature matches without complete reference coverage. There is no basis to say that the 343 exclusive crossings propagated to GHCN-Daily. A separate 115,990-row comparison joined 523 equal unflagged source-2 values. The [daily specification](https://www.ncei.noaa.gov/pub/data/ghcn/daily/readme.txt) identifies source 2 as SSODv2. A [monthly flag](https://www.ncei.noaa.gov/pub/data/cdo/documentation/gsom-gsoy_documentation.pdf) can represent a dominant source, so it cannot establish each daily choice.

On December 7 Osaka had 200 mm in SSOD and GHCN-Daily (H, blank quality flag, source 2), against 5 mm in both JMA windows. For September, SSOD reproduced the released Osaka monthly total, daily maximum, date and number of days ≥25.4 mm. Ji’an in September reproduced 236.8 mm, a maximum of 66.7 mm on September 22 and three qualifying days, with five days missing. San Pedro in October reproduced 340.8 mm, a maximum of 112 mm on October 4 and four qualifying days. Osaka's 1,328 mm ranks first against 33 earlier populated Septembers, some incomplete. Using 244 mm ranks fifth. Changing only four positive terms gives 1,007.5 mm, still first. We computed the rank against the available historical months. Neither an official ranking change nor a NOAA correction was observed. Reopening the historical claim requires dated daily inputs, build configuration, source priority, QC and release identifiers.

For the 21,629 selected days, each cell below gives SSOD-only / hourly-only crossings. Excluding coded observations removes nonblank measurement or quality codes. The [signature](../../../research_notes/source-412/APPENDIX.md) is a screening marker. Both exclusions change the sample.

| Threshold | All | Exclude coded | Exclude signatures | Exclude both |
|---|---:|---:|---:|---:|
| 25.4 mm | 707 / 266 | 698 / 265 | 315 / 255 | 306 / 254 |
| 50 mm | 343 / 63 | 338 / 63 | 101 / 61 | 96 / 61 |
| 100 mm | 144 / 7 | 141 / 7 | 37 / 7 | 34 / 7 |
| 200 mm | 53 / 0 | 52 / 0 | 16 / 0 | 15 / 0 |

At 50 mm Latvia accounts for 170 of 343 SSOD-only crossings, Portugal for 77 and Brazil for 61 of 63 hourly-only crossings. The 2,000-draw geographic and seven-day block resampling range for the net difference was −0.53 to +44.20 per 1,000 pairs. These unshifted comparisons differ from the smaller forecast sample that requires the following midnight.

### Grids and Drought

The [CHC announcement](https://climatehazardscenter.beehiiv.com/p/climate-hazards-center-july-2026-newsletter/) identifies SSOD ingestion. [Eight Final monthly lists and 50 Preliminary pentad lists](https://www.chc.ucsb.edu/data/chirps3/diagnostics) establish candidate matches including Osaka, Shizuoka and Ji’an. The [Final lists](https://data.chc.ucsb.edu/products/CHIRPS/v3.0/diagnostics/list_of_stations_used/monthly/) cover April–November. They give names and coordinates. The [Preliminary lists](https://data.chc.ucsb.edu/products/CHIRPS/v3.0/diagnostics/prelim_pentads/) cover April 1–December 10 in five-day periods with the sixth extending to month end. Shizuoka appears as `fGTS` in the first June period. Osaka and JIAN appear under that label in September periods 1, 2, 4, 5 and 6. Period 3 contains no Japan or China rows. JIAN at 27.12° N, 114.97° E is distinct from the northern JI’AN.

Of the 229 signature station-days, 16 fell after coverage. We matched the remaining 213 by period and approximate distance (111.2 km per degree, longitude scaled by cosine of station latitude, no antimeridian wrapping). At least one listing lay within 2 km for **111 of 213 station-days across 18 distinct dates**. For Ji’an on September 22, the nearest candidate was 0.491 km away. No nearby row had the literal label `ghcnd` and no parsed feed label contained `ssod` ignoring case. Listings can repeat across days. Missing labels do not exclude upstream use. Neither the generic feed label nor a monthly name identifies the rain amount that passed screening. A grid anomaly alone could reflect other stations, satellites or bias correction. No released grid or drought category was reproduced under intervention. The required records are the run-specific input vintage, station identity, value, receipt time, QC, alternate selection, aggregation and blending configuration. Reproduce the original raster within its published precision before changing any input. Repeat for Preliminary and Final separately and follow any changed pixels through the dated drought algorithm and issued bulletin.

### Research and Software

We queried OpenAlex, Europe PMC, Zenodo and GitHub repositories for GHCNh, hourly precipitation and related products. Across 40 successful requests we retained up to 20 results each. The 166 distinct service IDs comprise 43 OpenAlex, one Europe PMC and 122 Zenodo records. There were no GitHub repository metadata hits. Web and full-text searches supplied additional leads. Cross-service duplicates remain and we did not read 166 full texts. Search limits and incomplete full-text coverage rule out any exhaustive negative claim.

The [New Mexico water project](https://github.com/New-Mexico-Water/nmwater/issues/39) reports 185 stations through September 23. Its exact local archive, retained rows and subsequent calculations were unavailable here. For a qualifying study we would need the frozen input after QC, code and configuration, published baseline and a controlled rerun.

The [Chattogram](https://data.mendeley.com/datasets/psk5t53xc7/1) and [Khulna](https://data.mendeley.com/datasets/bzk2754cjy/1) releases extend into October but compared GHCNh only through March. [GHCNdgp](https://doi.org/10.1038/s41597-026-08145-8) covers 2020–2025. A [Bangkok rainfall record](https://zenodo.org/records/24491747) remained unresolved because the full record could not be accessed.

Other near matches illustrate why the observation dates and variables matter. The [ERCOT dataset](https://doi.org/10.5281/zenodo.23653132) and [RealBench](https://arxiv.org/html/2605.24945) stop at 2025. [Extreme Weather Bench](https://arxiv.org/html/2605.01126) uses earlier temperature cases. [FitzRoy](https://arxiv.org/html/2610.38775) evaluates GHCN holdouts in 2024–2025 and uses radar for its July 2026 Missouri illustration. Indirect effects on that case remain unresolved.

[Wetterdienst](https://github.com/earthobservations/wetterdienst/issues/3016) retained precipitation with a source flag and [tested Denver](https://github.com/earthobservations/wetterdienst/pull/3067). [worldmet](https://openair-project.github.io/worldmet/reference/import_ghcn_hourly.html) omits codes by default. Use `append_codes = TRUE` and `hourly = FALSE` to audit original rows. A warning or a code path is insufficient evidence of an affected user's result.

The [Climate Explorer](https://climateexplorer.app/guides/ghcnh/) export replay checked the saved JavaScript against extracted source lines and a Tokyo Parquet record at September 3 00 UTC, WMO 47662, source 412 with null QC. The local replay exported 275 in `precip_1h_mm`. Supplying null yielded blank, zero yielded 0, and unchanged and restored runs reproduced the original bytes. Both UTC windows for that Tokyo date were dry. This is an executable demonstration of propagation under a specific input. The full Tokyo SSOD day was 279 mm. We have no evidence a user actually downloaded the row.

### Decisions

[CCRIF’s October 2026 Jamaica water utility briefing](https://www.ccrif.org/sites/default/files/publications/eventreports/20261030_CCRIF_EventBriefing_CWUIC_NWC-JAM-AAS2%20SM-IC1.pdf) documents a real coverage decision for October 23–25. The loss index fell below the attachment point and no payment was due. The listed rainfall inputs were CMORPH, IMERG and four WRF configurations. No evidence connects a disputed station value to those inputs or the decision. A reference to NOAA weather analysis does not identify source 412.

[USDA processing instructions](https://www.rma.usda.gov/sites/default/files/2026-06/Rainfall%20Indexa%20Data%202027%20and%20Beyond%20Rainfall%20Index%20Processing.pdf) identify CPC data through crop year 2026. A US station discrepancy would require a match to the CPC input vintage, the policy grid and interval, the actual index and the settlement calculation. No such chain was found. [Africa RiskView](https://arc.int/africa-riskview) describes rainfall estimates including RFE 2.0 and ARC2. They are separate products. No country-specific contract or payout was linked to the disputed records.

The [RAINCLI amendment](https://www.polymarketexchange.com/files/notices/Exchange%20Notice%20-%20RAINCLI%20Amendment%20%282026.11.18%29.pdf) describes a US product with listing no earlier than December 3 and a conditional GHCN-Daily/GSOM fallback after missing CLI data for 72 hours, subject to the contract’s exceptions. None of the 229 signature matches is US. Denver USW00003017 had a candidate in April before eligibility. Its saved December 3–16 daily records all have source 1. No fallback or settlement was demonstrated. This screen cannot rule out a different US exposure.

[JMA surface runoff warnings](https://www.jma.go.jp/jma/kishou/know/bosai/hyomenshisu.html) use a hydrological index and [analyzed rainfall](https://www.jma.go.jp/jma/kishou/know/kurashi/kaiseki.html) combines radar and gauges. The [Latvian warning manual](https://bridinajumi.meteo.lv/doc/Apraksts_par_bridinajumu_sistemu_LV-LV_2024-05.pdf) and a [Brazilian forecast bulletin](https://portal.inmet.gov.br/noticias/inmet-divulga-previs%C3%A3o-para-semana-de-21-a-28-de-dezembro-de-2026) supply no record linking a disputed archive field to an issued action. A [Lu’an lead](https://czj.luan.gov.cn/zwzx/gzdt/5505808.html) surfaced only as a snippet and concerns a different city from Ji’an. Reopen with a dated rule, exact observation and vintage, evidence of actual use, overrides and the original issued result. A trigger crossing cannot prove a payment.

### Assimilation and Reanalysis

We inspected the [September 27 nonrestricted GDAS PREPBUFR archive](https://data.gdex.ucar.edu/d337000/tarfiles/2026/prepbufr.20260927.nr.tar.gz). We read the embedded dictionary from `prepbufr.gdas.20260927.t18z.nr`. The archive and member SHA-256 digests were `ad26bca6e5639a8c693fee22a92a4bfbb0c2ae6149cf496fa7f3bae4d1825a92` and `f2eb315a78736b7ff3f29814a3aeec4e5a9beaf20d628e7fcbb30a7253f661c1` respectively. Of 155,545 ADPSFC subsets, 24 matched the two IDs. The type 181 records have the following six-hour precipitation amounts in mm. One- and three-hour fields were missing at those times.

| Station | 16 UTC | 17 UTC | 19 UTC | 20 UTC | Sum of overlapping terms |
|---|---:|---:|---:|---:|---:|
| Osaka 47772 | 1 | 0.5 | 2 | 5 | 8.5 |
| Kagoshima 47827 | 101.5 | 101.5 | 78.5 | 47.5 | 329 |

These agree with the corresponding raw surface reports. The specific four-term Osaka anomaly is absent from these prepared fields. Neither sum represents daily rainfall. The check cannot establish which variables were assimilated. The [ECMWF surface observation account](https://www.ecmwf.int/sites/default/files/elibrary/2018/80920-use-situ-surface-observations-ecmwf.pdf) and [ERA5 evaluation](https://doi.org/10.1002/qj.4351) describe different pathways including indirect US radar/gauge information. They cannot resolve an individual 2026 cycle. A historical forecast impact would need comparable messages at intake, use flags, innovations, analysis increments, matched reruns and an issued forecast comparison.

## Verification Boundary

Independent checks reproduced the 30 Osaka dates, 21,325 retained station-days, the September 6 substitution, eight prepared fields, monthly and threshold tables and the initial CHIRPS screen. The wider overlap, resampling choices, software replay and search interpretations remain author analyses. [Four local Lean files](forecast-proof.md) check arithmetic at different levels. None proves parsing, gauge accuracy, data provenance or historical use. The pilot has no independent public preregistration, clean outside-path control cohort, powered holdout or model-version stratification. The strongest defensible conclusion is a changed calculation for real archived forecasts, alongside concrete discrepancies in published NOAA products.
