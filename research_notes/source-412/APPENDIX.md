# Scientific appendix

This is a retrospective, version-specific study. The earlier discovery was known to the lead. The protocol and subsequent amendments are recorded in protocol. Masking consisted of withholding expected results and the lead’s analyses from the fresh replication worker. The filesystem was shared. This is neither a prospective experiment nor independent human review.

## 1. Sampling and measurement

The December 18 GHCNh file contains 202,167,985 records in 12,581 files. The all-variable source code census finds 23,175,291 records mentioning 412 somewhere. The exposure of interest is narrower. A fresh extraction of four precipitation fields recovered every one of the 9,785,686 fields in the earlier projection. Original release, station-file ordinal, physical data line and field type identify an occurrence. Subject to local quality codes, station and reporting-window agreement, observations in tenths are compared without imputation. Blank values remain unavailable. A published numeric zero can be trace coded.

| Field | Source 412 | Usable same-period comparisons | Unequal amounts |
|---|---:|---:|---:|
| Nominal precipitation | 7,962,710 | 3,489,908 | 422,343 |
| Three-hour | 37,242 | 0 | Unknown |
| Daily | 1,780,772 | 1,558,288 | 10,454 |
| Fifteen-minute | 4,962 | 0 | Unknown |

A nominal report is not necessarily a one-hour accumulation. The hourly amount at the receiving station is a comparator. Its semantics may differ. The nominal disagreements comprise 272,734 higher and 149,609 lower published values. The ledger and outcomes separate unsupported formats, duplicates, unknown comparisons and unequal values. These categories cannot be added to pattern counts.

The second reader walks a supported uncompressed BUFR layout from bytes using an extracted DX table. It rejects compressed messages and changes to the dictionary fingerprint. NCEPLIBS handles the compressed test separately. The initial stock ecCodes attempt failed on local descriptors. The Python walker passed the pilot, followed by a compiled specialization with another pilot on nine dates. Both the specialization and NCEPLIBS preserve the ordered precipitation projection, including missing and negative markers. Across 706,309 target messages, 45,075,542 subsets produced 36,727,646 lines with a usable station and time identity. Every daily text digest agreed. This excludes unprojected metadata, rows lacking identity and the missing September 1 18 UTC cycle. Neither reader has independent dictionary provenance.

## 2. Daily contrasts and sensitivity

The [SSOD day](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly/synoptic-summary-of-the-day) uses 00–23 UTC report labels. The estimand below concerns that numerical comparison. Matching the labels does not validate the physical gauge interval at every site. Require exactly one nominal source field for every whole hour, one source station and a unique usable reference one-hour value per label. Join SSOD by station and date, admitting all nonnegative numeric values. We did not require a published sum or count match to enter. All 21,629 eligible days independently passed both additional checks. Equal totals need not imply equal components. The second analyst used the original text projections and independently implemented the eligibility and summation tests. The lead also checked the selected daily and annual records against the raw releases.

For a threshold T, subtract reference-only days from published-only days and divide by every eligible station-day, including both and neither. At 50 mm the component rates per 1,000 are 15.86 and 2.91. Both indicators equal one on 13 days, and cancel in the contrast. The protocol treated all other thresholds as descriptive.

| Selection or weighting | Days | Net per 1,000 |
|---|---:|---:|
| Complete, observation weighted | 21,629 | +12.95 |
| Equal station means | 21,629 | +11.35 |
| Equal station-prefix means | 21,629 | +20.87 |
| Exclude measurement and quality codes | 21,382 | +12.86 |
| Also require 23 UTC daily reference agreement | 4,885 | +58.34 |
| No original screen flag | 21,522 | +10.45 |
| No primary positional match | 20,064 | +1.99 |
| Broader reference-complete comparison | 112,809 | +6.52 |

In the last row, 91,180 days lack the strict hourly coverage. We exclude FM12 and ambiguous same-day source identifiers in this diagnostic. The extra days compare different source coverage and cannot replace the primary result. On the 21,540 dates supporting both windows, swapping the first hour for the next midnight leaves the marginal counts of one-sided crossings unchanged. This check alone does not align every individual event.

Leaving out Latvia gives +5.70 and leaving out Brazil gives +25.15 per 1,000, the smallest and largest single omissions. The seven-day circular block procedure draws 28 whole prefixes with replacement, then a common set of calendar blocks with replacement across all stations, truncated to 262 days. The numerator and denominator vary together. With 2,000 replicates and seed 41220261221 the central 95% spans −0.53 to +44.20. Three-day and 14-day ranges are −0.61 to +43.48 and −0.62 to +46.03. Prefixes need not be statistically independent. Empty cells remain empty. These ranges assess sensitivity under this resampling scheme. The full fixed archive counts have no sampling uncertainty of this kind.

**Partial identification.** Of 786,050 unpaired nominal days, the published value is below 50 mm on 769,022 and reaches it on 17,028. Assigning every possible unknown reference outcome adversarially permits a net of −768,742 to +17,308, or −951.79 to +21.43 per 1,000 of the 807,679 nominal days. These bounds condition on the published side, the nominal-source frame and complete-day classifications. They do not describe all SSOD days or weather worldwide. Lean and Z3 check the algebra in proof. Neither sign is forced by the missing records.

## 3. Mechanism and falsification

The two-position test requires the nominal amount to exceed all usable local amounts. The five-position test requires a positive amount. Both exclude types of underreporting. For each of six observations there is a unique matching cell in its reconstructed bulletin. Within the integer affine lookup family each three-equation system forces stride 1, offset 0 and width 5. The unbounded integer proofs, bounded enumeration and leave-one-witness-out checks are in the proof report. Flattening five complete slots gives the same answer and cannot be distinguished by these observations. Four numeric disagreements and five unavailable predictions in Mexico survive the wider replay. Sorting by station changed the predictions on the selected Latvian, Brazilian and Osaka examples. This establishes dependence on ordering. Production intake order is unknown.

We held the preconditions fixed and rotated the predicted donor and period together across eligible receivers within archive, origin, header, sequence and observation time. For groups with at least two eligible receivers the two-position rule matched 117,413 of 151,467. The mean over nontrivial offsets, summed across groups, was 9,152.4. The five-position test matched 38,362 of 38,365 versus 6,214.7 under rotation. This is a selected diagnostic with real coincidences. It is not a test of known negatives. See alternative widths and units, common support and rotations.

We drew 3,343 lower-rainfall comparisons in 181 prefix-month strata using a fixed hash and saved inclusion probabilities. They are not confirmed true negatives. No empirical false-positive or false-discovery fraction is identifiable. The conservative upper limit with zero validated independent negatives is 100%. With zero observed false alarms and independent negatives, a single binomial claim would require at least 2,995 negatives for a one-sided 95% bound below 0.1%, or 3,688 per claim for two Bonferroni-adjusted claims. Storm and station clustering can increase the requirement. Certification remains open.

## 4. Extremes and physical evidence

The nominal-day screening union includes 9,071 cases from published totals, full or partial hourly sums and 23 UTC trailing readings. It retains all 140,181 nominal records on those dates. Of the 8,483 published crossings here, 4,962 have a primary pattern. The broader published frame independently finds 12,634 SSOD days at least 100 mm in 2026. Of these, 4,040 have no source 412 rainfall and 111 have only other 412 periods. An independent reference search finds 217 full hourly sums at least 100 mm, including 153 without a unique crosswalk and 25 lacking a corresponding nominal key. The archive list also includes partial or trailing readings. The 24-hour list retains reported rolling maxima. Populations overlap.

Each list received an automated check for station identity, coverage or corresponding records, and a satellite lookup with missingness retained. The [UC Irvine PERSIANN daily files](https://persiann.eng.uci.edu/CHRSdata/PERSIANN/daily/0readme.daily.txt) provide UTC regional context. Of the 9,071 nominal cases, 8,985 have a cell estimate, 79 fall outside the grid and 7 have missing pixels. In the broader supplemental union 13,465 of 14,147 have cell values, 344 lie outside the domain, 280 lack station coordinates and 58 have missing pixels. A quarter-degree grid cell may miss intense local rain. The control evidence in Norfolk precludes using a low estimate as disproof of a storm. A separate station-by-station physical adjudication of every case remains incomplete.

The agency inventory records leads for 50 flagged codes plus Brazil. Of 51 attempted links, 36 rendered and 15 were inaccessible in that test. Those include catalogues and secondary leads. A prefix is not always a country. Latvia and Japan have station-specific evidence, with differing time and lineage caveats. Full national gauge coverage has not been achieved.

## 5. Impacts and next evidence

The published product review confirms the captured monthly values in Osaka and Ji’an. San Pedro’s October total and maximum reproduce from the daily file. That particular maximum had no primary signature and is included as an arithmetic comparison only. December monthly and 2026 annual propagation at the selected sites was not established. No actual model use, insurance payment, flood decision, research conclusion, gridded change or worldwide trend effect has been verified. See the earlier external-use review. The national records and downstream matches do not establish which message version the product builder accepted.

The next decisive evidence would be original messages and field-by-field production logs, authenticated builds and quality decisions, aligned national gauges and independent radar for unmatched cases, a genuinely future holdout, sufficient externally labelled controls and a human review. The latest annual hourly listing captured during this run ends at the December 18 release. The masked reconstruction is retrospective. This is a technical evidence package with open research questions.

## 6. Historical qualification

The release comparison distinguishes observation dates from publication. April 5, 9 and 13 full releases contain no source 412 rainfall in the tested fields. July 19 already has source 412 rainfall in the wider sample. In the 1,404 shared station files, 285 later matches appear between July 19 and July 20. Of these, 281 replace blank amounts on existing rows and four have new timestamps. The whole archive was not scanned for every intervening vintage. This demonstrates retrospective insertion in a sample. It cannot establish the date of the first erroneous observation or its production cause.
