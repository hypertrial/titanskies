# When Did Source 412 Appear?

**Coverage surged on April 1 by observation time. The May 2 archive
already contained 45,110 exact positional matches.** The earliest match
we found was dated April 1 at 15:00 UTC. We cannot establish when the
pattern began or which processing stage produced it.

## Three Dates to Keep Separate

| Date | What it measures | Evidence |
| --- | --- | --- |
| March 10, 2026 | Documentation | NOAA dated the [v1.1.0 update notes](https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/doc/ghcnh-version-updates.pdf) and [readme](https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/doc/ghcnh_DOCUMENTATION.pdf) March 10. The notes cover variables, codes and columns. They give no Source 412 activation date. |
| April 1, 2026 at 15:00 UTC | Observation time | First exact three-field positional matches in the [worldwide comparison](world-order.md). The inputs are later editions of 2026 observations. |
| April 22 to May 2, 2026 | Archive creation dates | The complete April 22 archive contained no Source 412 fields. The May 2 archive contains Source 412 records for earlier observations. These are consecutive entries in the retained [NOAA archive listing](https://noaa-ghcnh-pds.s3.amazonaws.com/?list-type=2&prefix=hourly/archive/ghcn-hourly_v1.1.0_d2026_). |

NOAA's [source table](https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/doc/ghcnh-source-list.pdf)
gives **2026** as the first year for Source 412, covering NCEI-decoded
SYNOP and surface land BUFR observations. It gives no month or day. The
versioned archive names follow `ghcn-hourly_v1.1.0_d2026_cYYYYMMDD.tar.gz`.
Here `d2026` identifies the data year and `c` the archive creation date.
Even the February 18 archive carries the v1.1.0 label. An object upload
time, a document revision and a processing change can all differ. For
example, the May 2 object's S3 last-modified timestamp is May 6 at 18:56 UTC.
The listing cannot establish the first public availability on any channel.

We checked all 11 listed v1.1.0 archives for data year 2026 through
May 2. Each full archive matched the listed size and single-part ETag.
The scan found no delimited `|412|` token in the 2026 station rows
of the ten earlier archives. March 12 is the first
listed snapshot after the documentation update. It contains 11,511
station files and **zero** Source 412 fields. There is no March 10
snapshot in this listing. A source code could have been defined before
records bearing it appeared.

| Archive creation dates in 2026 | Source 412 fields per archive |
| --- | ---: |
| February 18 | 0 |
| March 12, 20, 25 and 27 | 0 |
| April 5, 9, 13, 17 and 22 | 0 |
| May 2 | 18,794,401 |

## How Abrupt Was the Change?

We scanned all 53 source columns, including remarks, in the December 18 and
21 releases. Each count below is for one release. The two releases agree
on these counts and share observations. A station is a published station
ID with at least one qualifying field. The hourly rows use the entire UTC
hour and restrict the report type to `FM94_1`.

| Observation window | Source 412 fields | Stations |
| --- | ---: | ---: |
| March 31, all report types | 850 | 19 |
| April 1, all report types | 321,446 | 5,769 |
| April 1, 14 UTC, FM94_1 | 68 | 8 |
| April 1, 15 UTC, FM94_1 | 3,237 | 294 |
| April 1, 16 UTC, FM94_1 | 32,669 | 3,068 |

For temperature, wind speed and station pressure alone, the field counts
were 166 on March 31, 72,846 on April 1 and 221,328 on April 2. At 15:00
UTC on April 1, five Brazilian and three Estonian station rows differed
from the named station on all three values and exactly matched the other
station predicted by the archived order. There were 789 such rows on
April 1 and 1,616 on April 2. The [rule and exclusions](world-protocol.md)
matter. Neither count estimates the prevalence of errors.

## Why Earlier Releases Need a Different Search

The complete [May 2 archive](https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/archive/ghcn-hourly_v1.1.0_d2026_c20260502.tar.gz)
contains 18,794,401 Source 412 fields across 2,239,284 rows. All 4,923,907
Source 412 temperature, wind speed and station pressure fields carry
`FM12`. Applying the December study's `FM94_1` filter unchanged would
drop every one.

We reran the [positional rule](world-protocol.md) on the May 2 archive with `FM12`
in place of `FM94_1`. The other selection criteria stayed fixed.
Of 1,344,642 complete, unflagged triples, 94,328 had an eligible local
reference and disagreed on all three measurements. The predicted donor
matched exactly in **45,110** of those rows at **392** station IDs.
Seven matches occurred at 15:00 UTC April 1, five in Brazil and two in
Estonia. The corresponding December comparison has one additional
Estonian match at that time. Of the 45,110 matches, 43,998 are dated
April and 1,112 are dated May 1. The December 18 results reproduce 44,396
with the same station, native ID, time, three values and predicted donor.
Of the remaining 714, eight lack a corresponding Source 412 triple and
706 retain the same native ID but have changed values. Only eight of
those 706 now agree on all three values with the named GDAS reference.
A revision alone does not establish a correction.

In the first 32 MiB of the May 2 archive, 730 complete triples at six
stations matched the December 18 positional cases. The same search found
matches in every additional sample checked on May 7, 14 and 29, June 2,
7, 11, 15 and 29, and July 2, 4, 5 and 6.
The compressed prefixes cover different sets of stations. Counts across
them cannot establish a growth rate.

The July 5 and July 6 archive samples share 301 complete station files.
For 40,640 station-time and native-ID combinations, all three values
and their measurement and quality flags stayed the same while all three
report labels changed from `FM12` to `FM94_1`. Another 3,200 otherwise
unchanged triples had mixed labels in the second sample.

At Angolan station AOM00066305, April 1 at 16:00 UTC, the May 2, July 5
and July 6 releases give 27.0 °C, 3.2 m/s and 886.0 hPa. The first two
label all three fields `FM12`. July 6 labels them `FM94_1`. The December
comparison identifies WMO 66296 at position 8 as the candidate for
WMO 66305 at position 15. The named station's archived measurements
were 28.9 °C, 3.1 m/s and 1,007.8 hPa.

All 2,752 exact matches to December's selected triples in the July 5 sample
recurred in the July 6 sample, which contained 2,790 matches in total.
The matching step required identical station, native ID, time and values,
with blank measurement and quality flags. It deliberately allowed the
report label to change. This tests persistence of known cases and cannot
measure all earlier mismatches or independently validate the mechanism.

For historical searches, inspect every source column first. Preserve
`FM12`, `FM94_1`, mixed labels, flags and missing values separately. Do
not assume every FM12 record represents BUFR. Keep the original FM94_1
filter for direct replication of the published analysis.

## Can We Date the Pattern Earlier?

The December releases include scattered earlier fields. March 4 cloud
fields and March 16 temperature readings predate the expansion. Only
39 complete eligible FM94_1 triples predate April in each December
release. All are dated March 31. Two have usable named references and
both agree. The other 37 lack a matching reference. Zero detected
mismatches in two comparisons gives little information about earlier risk.

The May 2 archive contains 33 of those 37 unresolved triples under
`FM12`. The complete July 19 archive contains all 39 triples plus nine
dated February 8 and ten dated March 15 in Antarctica. None of those 19
had a matching station and minute in the corresponding archived GDAS
surface reports. Across the four releases, that leaves **two agreements
and 56 unresolved cases** among 58 distinct complete pre-April triples.
The first February 1 entries in July 19 are only four remarks fields.

Identical values can appear under different dates. The July 19 archive
places WMO 89108 at −73.09 °C, 0.0 m/s, 0° and 693.2 hPa on February 8 at
00:02 UTC. In the July 20 sample the same four values occur on June 8 and
July 8 at 11:55 UTC. This warrants a separate time-assignment investigation.
A repeated value alone cannot identify the intended time or establish a
station-indexing error.

## Rechecking the Evidence

1. Use the [NOAA archive](https://noaa-ghcnh-pds.s3.amazonaws.com/?list-type=2&prefix=hourly/archive/ghcn-hourly_v1.1.0_d2026_)
   and record the key, object length and ETag for each edition. Check the
   whole object before claiming absence. For the report-label samples,
   take compressed bytes 0–33,554,431 inclusive from each archive, inflate
   the gzip stream, and read only complete regular tar members with at least
   512 bytes following the payload. May 2, July 5 and July 6 contain 313,
   307 and 309 complete station files respectively. The prefix SHA-256
   digests in that order are
   `2a18f8635da229116d9f9de80d5edbe598e49d6b52dbbaf51ae78fc54dd1b921`,
   `31c853298e988bbb6d5eb3c16f7661b652ed4432f075327b3ea1f98d81865a3f`
   and `6be11f1c8abd52dfc69f87c8f62172b52c6137e068b9b147d6ca7a3ca696e218`.
   For the Antarctic date comparison use the full July 19 archive and
   the first 160 MiB of July 20, again retaining complete members only.
2. Read pipe-delimited tables with quoted remarks supported. May 2 has
   embedded newlines in quoted remarks. Use a record-aware reader such as
   Python's `csv.reader` with `delimiter="|"`, `newline=""` on the text
   stream, a header per member and a 329-column width check. The May 2
   archive SHA-256 is
   `e07dbfb8cfb439bc9d7b78cf9ad84360e0fe3edbc3e731c938160eb4e034086a`.
   Inspect columns ending in `_Source_Code` for exact code `412`. Count fields
   separately from rows and distinct station IDs. The existing
   [line-based census](../../../research/source412/census.c) cannot
   parse those multiline records directly. Its default projection retains
   only three variables and the all-measurement projection excludes
   remarks. For the all-column time series, retain the timestamp for
   every matching column before those output filters.
3. Follow the [worldwide replay](world-order.md) for the December
   comparison. For May 2, adapt the [eligibility query](../../../research/station/census.py)
   to the record-aware projection and `FM12` label, then use the
   [same donor and exact-value conditions](../../../research/station/world.py).
   Use the four surface cycles per day from the
   [GDAS archive](https://gdex.ucar.edu/datasets/d461000/), including
   February 8 and March 15 for the two extra Antarctic windows. Keep
   archive day in the group key and include the following day's 00 UTC
   cycle when searching for late-evening observations. For release comparisons,
   require one value per variable at the same station, timestamp and
   native ID. Keep ambiguous duplicates separate. Do not pool repeated
   releases. Keep the [July 19–20 rainfall revision](../../../research_notes/source-412/REPORT.md)
   separate from the July 5–6 report-label comparison.

These are retrospective archive checks. The [Lean checks](world-order.md)
cover supplied comparisons under stated assumptions. They do not certify
the date a system went live, the completeness of NOAA's retained history,
or the production stage responsible.
