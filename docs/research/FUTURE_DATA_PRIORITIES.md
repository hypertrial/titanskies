# Future Data Investigation Priorities

This planning note records the December 2026 research prioritization. The ratings reflect qualitative judgments based on published sources. They do not measure defect rates or establish that TitanSkies found a new defect in each dataset.

| Rank | Dataset | Operational importance | Scientific importance | Likelihood of issues | Research priority |
| --- | --- | --- | --- | --- | --- |
| 1 | NOAA MRMS precipitation | Very high | High | High | Exceptional |
| 2 | USGS river and stream gauges | Very high | High | Very high | Exceptional |
| 3 | ECMWF ERA5 climate reanalysis | High | Very high | High | Exceptional |
| 4 | Argo ocean observations | High | Very high | Very high | Exceptional |
| 5 | Weather balloons and radiosondes | Very high | Very high | High | Excellent |
| 6 | Surface weather stations | Very high | Very high | High | Excellent |
| 7 | NOAA National Water Model | Very high | High | High | Excellent |
| 8 | NASA IMERG precipitation | High | Very high | High | Excellent |
| 9 | NEXRAD weather radar | Very high | High | High | Excellent |
| 10 | AirNow and EPA air quality | Very high | High | High | Excellent |

## Research Leads and Sources

1. **MRMS precipitation.** Test accumulation windows, data gaps, version changes and agreement with independent rain gauges. Test whether discrepancies change which rainfall estimates exceed flash flood guidance for the same location and accumulation period. NOAA describes the [operational rainfall product](https://vlab.noaa.gov/web/wdtd/-/qpe-radar-only?selectedFolder=9234881) and provides a [public archive](https://registry.opendata.aws/noaa-mrms-pds/). Account for gauge representativeness and whether a gauge was already used in the estimate.
2. **USGS gauges.** Preserve provisional observations prospectively and compare with later reviewed values, including flood-category changes and timing. Check estimate flags separately from approval status. Historical provisional versions may be unavailable. [USGS explains why streamflow data are revised](https://www.usgs.gov/faqs/why-might-usgs-streamflow-data-be-revised).
3. **ERA5.** Investigate preliminary versus final revisions, implausible extremes and observation-driven anomalies. An established benchmark is the [2021 ERA5T snow observation issue](https://confluence.ecmwf.int/spaces/CKB/pages/242084340/ERA5T%2Bissue%2Bin%2Bsnow%2Bdepth), which affected several surface fields.
4. **Argo.** Compare original and delayed-mode adjusted measurements, flags and instrument metadata to test whether drift can be detected earlier. Examine independent nearby observations and downstream scientific products. The Argo program documents [salinity sensor drift and delayed corrections](https://argo.ucsd.edu/argo-salty-drift-salinity-data-issue-notice-2021/), and a [published study](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1029/2023JC020871) examined effects on gridded salinity products.
5. **Radiosondes.** Examine profile completeness, delivery latency, wind components and physical consistency. NCEP publishes [quality-control reports](https://www.nco.ncep.noaa.gov/omb/dataqc/raobqc/rmmo/). Receipt alone does not establish assimilation or forecast impact.
6. **Surface weather stations.** Investigate daily extrema, duplicate reports, station changes, units, timestamps and precipitation resets. Distinguish changes in observing practice from defects and use independent stations where feasible.
7. **National Water Model.** Trace precipitation and streamflow inputs through forecast products and compare appropriate assimilation and open-loop configurations. NOAA describes its [model configurations and observation inputs](https://water.noaa.gov/about/nwm). A causal attribution requires matched experiments or equivalent evidence.
8. **IMERG.** Extend the existing [verification study](../IMERG_VERIFICATION.md) and replicate monthly comparisons. First establish whether NASA's calibration ratio applies to the actual quantities compared. [NASA's documentation](https://gpm.nasa.gov/sites/default/files/2023-07/IMERG_TechnicalDocumentation_final_230713.pdf) describes the ratio using satellite-only accumulations.
9. **NEXRAD.** Investigate radar coverage, missing observations, beam blockage, clutter and artifacts, then assess their influence on derived rainfall estimates. Separate sensor and estimation uncertainty from provable processing inconsistencies.
10. **AirNow and EPA air quality.** Compare matched preliminary and reviewed monitor observations, accounting for station, pollutant, units and averaging periods. Later AQS data can provide a useful reference but often share the original monitoring stream. [AirNow explains its data and preliminary quality assurance](https://www.airnow.gov/about-the-data/).

## Suggested First Study

Study the flood data chain from radar and gauges through MRMS precipitation and the National Water Model to decision-support thresholds. Begin prospective USGS snapshots to retain original values, then select historical events with independent gauge data and documented product versions. Quantify threshold changes before claiming effects on an actual warning or decision.

Across all candidates, distinguish mathematical inconsistencies, physically suspicious observations, independently corroborated defects and demonstrated downstream effects. Record uncertainty, data versions, provenance, coverage and unresolved assumptions.
