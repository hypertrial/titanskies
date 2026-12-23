# Three measurements match another station

We counted all 53 source-code columns across 202,167,985 records in 12,581 station files. Besides remarks, 26 columns contained 201,576,799 occurrences of code 412. The three variables below account for 49,247,689 fields, including records without Source 412 rain.

| Variable | Fields | Exact agreement | Numeric difference |
|---|---:|---:|---:|
| Temperature | 17,587,891 | 11,418,347 | 1,031,791 |
| Wind speed | 14,461,064 | 10,779,648 | 1,166,671 |
| Station pressure | 17,198,734 | 10,609,975 | 948,628 |

Other fields lack accepted report types, times or numeric references. We compare FM94_1 records by native five-digit station ID and timestamp, converting hundredths of kelvin to Celsius, tenths of metres per second to speed and tens of pascals to hPa. We use station pressure and ordinary speed. Exact differences include rounding. For example, 54,164 temperature differences are within 0.05 °C.

## A raw example

On April 1 at 16 UTC the station file MXU076122-1 identifies WMO 76122 as the source for all three fields. The [witness replay](../../../research/source412/witness.py) reads the compressed station file and independently parses two subsets at byte 12,216,976 of the 18 UTC surface archive.

| Record | °C | m/s | hPa |
|---|---:|---:|---:|
| Published under 76122 | 23.2 | 2.4 | 1,006.9 |
| Subset 111, station 76122 | 19.0 | 0.0 | 852.1 |
| Subset 110, station 76061 | 23.2 | 2.4 | 1,006.9 |

The Lean example checks that only the preceding subset matches within this pair. The wider search checks uniqueness across the retained time slice.

## Joint comparison

We required all three values on the same station-file row with the same native ID, one local reference, no measurement or quality codes, and a ten-minute reference wind interval. Of 9,839,035 qualifying rows, 708,786 differed on all three values. We searched other retained stations at the same minute for all three published numbers together. We also shifted the search by one day in each direction.

| Search time | One matching report | Multiple reports |
|---|---:|---:|
| Previous day | 286 | 0 |
| Same time | 684,069 | 214 |
| Following day | 234 | 1 |

The same-time singleton matches cover 532 published stations. Exactly 24,503 selected rows had no match. Of 658,718 singleton matches within the same raw message, 658,320 appeared earlier in subset order and 398 appeared later. Another 25,351 crossed message boundaries. The gap varies. An immediate predecessor alone accounts for 58,306. These are archived subset positions. The production pipeline may have used a different order.

Restricting to 682,542 rows where the receiver has reports on both adjacent days and requiring ten-minute candidate winds gave 658,575 same-time singletons versus 276 and 226 on neighboring days. This check limits edge effects. Shifted dates do not preserve identical weather or all candidate availability. The largest origin code, SBBR, contributes 397,437 of the original singleton matches. Rows share stations, weather systems and bulletins.

The result supports a systematic association with station ordering. It cannot identify whether the error is in attribution, station identifiers, the comparison archive or another processing stage. Both archives can share upstream observations. A direct production trace and independent station records would distinguish these possibilities. The conditional 96.51% rate applies only to rows selected for three disagreements.

See matches.csv, positions.parquet, joint.csv, supported.csv and weather-sensitivity.csv in the local evidence directory.

## Downstream NOAA Products

At three deliberately selected stations with frequent mismatches, **14,579 of 14,992 suspect hourly observations** reappeared in NOAA's [Local Climatological Data v2 (LCD)](https://www.ncei.noaa.gov/products/land-based-station/local-climatological-data). On **124 of 134 complete UTC days**, all three [Synoptic Summary of the Day v2 (SSOD)](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly/synoptic-summary-of-the-day) means agreed with averages of the suspect observations. These are sample-specific numerical comparisons. They do not establish an archive-wide error rate or identify the processing step responsible.

| Station | LCD hours matched / selected | SSOD days matched / selected | NOAA 2026 files |
|---|---:|---:|---|
| Estonia · ENM00026115 | 5,208 / 5,364 | 49 / 51 | [LCD](https://www.ncei.noaa.gov/oa/local-climatological-data/v2/access/2026/LCD_ENM00026115_2026.csv) · [SSOD](https://www.ncei.noaa.gov/oa/synoptic-summary-of-the-day/v2/access/by-year/2026/csv/SSOD_ENM00026115_2026.csv) |
| Belgium · BEM00006434 | 4,777 / 4,950 | 36 / 40 | [LCD](https://www.ncei.noaa.gov/oa/local-climatological-data/v2/access/2026/LCD_BEM00006434_2026.csv) · [SSOD](https://www.ncei.noaa.gov/oa/synoptic-summary-of-the-day/v2/access/by-year/2026/csv/SSOD_BEM00006434_2026.csv) |
| Latvia · LGM00026313 | 4,594 / 4,678 | 39 / 43 | [LCD](https://www.ncei.noaa.gov/oa/local-climatological-data/v2/access/2026/LCD_LGM00026313_2026.csv) · [SSOD](https://www.ncei.noaa.gov/oa/synoptic-summary-of-the-day/v2/access/by-year/2026/csv/SSOD_LGM00026313_2026.csv) |

### How We Compared the Files

We selected clean, ten-minute, same-time singleton matches from `positions.parquet` in the December 18 GHCNh analysis. Each selected timestamp was unique within its station. We compared LCD rows labelled 412 using fixed local standard time offsets of UTC+2 for Estonia and Latvia and UTC+1 for Belgium. A match required identical dry-bulb temperature, wind speed and station pressure at the same instant. Moving the assumed offset by one hour in either direction yielded only seven matches combined. The denominator includes hours without a usable LCD row.

We independently grouped the selected GHCNh observations by UTC date, requiring all 24 hourly slots. Each SSOD mean had to report 24 inputs and differ from the corresponding arithmetic mean by strictly less than 0.05 in its published units. Exact rounding ties did not qualify. Unmatched cases remain unresolved. The Mexican example above had no eligible full day and its LCD file returned HTTP 404, so it contributes to neither denominator.

### Latvia on April 2, 2026

| Measurement | Published SSOD | Mean of 24 GHCNh readings | Mean of 24 same-station BUFR readings |
|---|---:|---:|---:|
| Temperature (°C) | 4.3 | 4.28 | 2.30 |
| Wind speed (m/s) | 0.9 | 0.91 | 2.06 |
| Station pressure (hPa) | 1,001.8 | 1,001.85 | 1,013.68 |

The comparison used unrounded means. For example, the GHCNh pressure mean was 1,001.845833… hPa. The two sets of hourly reports imply daily temperatures almost 2 °C apart. Determining the actual conditions requires independent evidence.

These exploratory checks used live NOAA files without preserving dated copies or checksums. Revisions may change the counts. The downstream comparisons are outside the Lean proofs. Propagation of these three-variable discrepancies into monthly summaries, annual products or third-party services remains unverified.
