# What can be verified in a satellite scan or a station report?

Two studies examine whether published numbers can be reconstructed from their stated inputs. One asks whether the summaries in a fire scan can all hold at once. The other traces rainfall fields through ordered weather reports. Neither study measures physical truth directly.

[Confirmation protocol](protocol.md) · [Replay instructions](replay.md) · [Draft website copy](website.md)

## GOES-19 fire summaries

For each quantity, the checker starts from one interval per eligible pixel. The question is whether each pixel can take a value in its interval while the reported minimum, mean and maximum all hold within tolerance. The mean is converted into an allowed range for the sum.

On May 25, 2026, the 09:36 UTC scan contains a single usable power reading of 65.222672 MW. With a single reading, minimum, maximum and mean must coincide. The reported minimum of zero lies outside the allowed band. A contradiction under this rule does not determine the presence of a fire or identify the producer’s software defect.

### Results

The May 25–31 and September 1–November 30, 2026 windows contain 28,224 expected five-minute slots. We replayed 28,141 retained files after checking their hashes. A new search of the provider archive recovered none of the 83 missing slots. All 84,423 scan-by-quantity comparisons agreed with the original v2 results under the comparison rules below.

| Quantity | Compatible | Contradictory | Count conflict | No usable statistics | Empty |
|---|---:|---:|---:|---:|---:|
| Fire power | 0 | 25,317 | 0 | 0 | 2,824 |
| Temperature | 17,690 | 0 | 0 | 5,418 | 5,033 |
| Area | 21,916 | 0 | 325 | 867 | 5,033 |

Every one of the 25,317 nonempty power scans reported a minimum of zero. Every eligible pixel had a strictly positive lower endpoint. Removing the minimum and rerunning the exact check made every remaining claim compatible. This isolates the statistic responsible for the contradiction under these rules.

A separate reader received the mask and quality rules with results withheld. It checked the first and last available scan of each day. Its sealed sample matched the source hashes, eligible counts and minima across 193 nonempty scans and identified three empty scans. This replicates a selected measurement check. It shares the source files and selection assumptions.

On the reserved day of December 21, 2026, 287 scans were available. The 18:45 UTC slot was missing. All 861 comparisons agreed with a fresh v2 run. The same zero-minimum contradiction appeared in all 274 nonempty power scans and disappeared in all 274 when the minimum was omitted. The remaining 13 had no eligible power readings. Temperature had 173 compatible, 86 unavailable and 28 empty cases. Area had 243 compatible, 12 unavailable, four count conflicts and 28 empty cases. No statistics from this day are pooled with the original windows.

### What Lean checks

[ExactFire.lean](../../../lean/ExactFire.lean) searches for a pixel witnessing each extremum. The witnesses can coincide. For a fixed pair, each pixel gets a lower and upper bound. The sum of the lower bounds and the sum of the upper bounds delimit every attainable integer total. The proof constructs a per-pixel assignment for any such total, and proves that a valid assignment must stay within those limits. Filtering impossible witnesses preserves the decision. There is no 2,000-pair fallback in this checker.

The checker_correct theorem concerns the executable Boolean decision over scaled integers. constrain_iff states the raw and witness inequalities. For real values inside the same scaled bounds, a feasible sum still requires the two closed intervals of possible and allowed sums to intersect. Integer endpoints ensure their intersection contains an integer. This last mathematical argument is separate from the machine-checked integer proof.

[FireBounds.lean](../../../lean/FireBounds.lean) proves conditional bounds for packing, clipping, two rounded measurements and accumulation errors. The caller must justify the supplied error bounds. The proof does not establish a provider’s floating-point implementation. NetCDF decoding, pixel eligibility, metadata, tolerance construction, scaling, text parsing and the compiler remain trusted. In particular, the provider’s adjacent-region condition cannot be reconstructed fully from the file. See [the v2 interpretation](../../FIRE_VERIFICATION.md).

Empty populations, count conflicts and unavailable statistics are reported separately. An empty set with a reported statistic contradicts the mathematical rule for an empty set. A provider might use a sentinel instead. Those cases are excluded from nonempty disagreement rates. The v2 comparison includes those verdicts.

## Source 412 rainfall

The December 18, 2026 GHCNh release contains 202,167,985 records in 12,581 station files. Fresh extraction of the four precipitation fields reproduced the original projection byte for byte. A multiset comparison matched the analysis ledger across all eleven projected columns. The unit is a field in a particular file and line of this release. These counts include 7,962,710 nominal, 37,242 three-hour, 1,780,772 daily and 4,962 fifteen-minute fields.

| Evidence | Fields |
|---|---:|
| Ordering pattern with a same-period numerical discrepancy | 52,253 |
| Ordering pattern with an unresolved reference | 113,041 |
| Other numerical discrepancy | 380,544 |
| Numerical agreement | 4,615,399 |
| Other unresolved field | 4,423,933 |
| Excluded by the comparison rules | 200,516 |
| **Total** | **9,785,686** |

Only 5,048,196 fields had usable numeric comparisons. Three-hour and fifteen-minute fields had none. Missing reporting periods, unsupported formats and conflicting identities prevent a source assignment. The six categories are mutually exclusive. The two pattern categories include 165,294 selected signatures. No category certifies a particular production failure. A source attribution requires complete candidate coverage under a specified rule and separate corroboration. We do not count signatures as confirmed transfers.

[RainRules.lean](../../../lean/RainRules.lean) proves properties of five-position indexing, station selection, a trailing window open at its start and closed at its end, additive totals and singleton candidate lists. These statements assume the supplied inputs. They do not prove that the candidate list is complete or that a nominal amount represents one hour. The archive comparison uses the [study’s reporting conventions](../../../research_notes/source-412/APPENDIX.md). The Lean model does not certify the SQL or the decoder.

### Testing the ordering explanation

With the original order, the five-position rule matched 38,362 of 38,365 comparable selected cases. Rotating candidate donors and periods together produced an average of 6,214.68 matches. The two-position rule matched 117,413 of 151,467 versus 9,152.42 under rotation. Both control tables reproduced. These selected comparisons include coincidences and cannot estimate a population error rate. The wider Mexican replay retains four numerical disagreements and five unavailable predictions.

The July archive comparison reproduced 285 keys at 28 stations. Of these, 281 had previously blank fields and four lacked the earlier timestamp. The latter could be delayed observations. The analysis covered 1,404 shared station files from partial releases.

### Consequences for daily and monthly records

| Daily threshold | Published only | Reference only | Both | Neither |
|---|---:|---:|---:|---:|
| 25 mm | 726 | 272 | 79 | 20,552 |
| 50 mm | 343 | 63 | 13 | 21,210 |
| 100 mm | 144 | 7 | 1 | 21,477 |
| 200 mm | 53 | 0 | 0 | 21,576 |

An independent implementation received the comparison CSV and threshold definitions with prior results withheld. It sealed its station-day decisions before reporting counts. Both reference columns yielded the same keyed decisions. This checks threshold arithmetic on shared inputs. Reconstructing the original completeness flag falls outside that check.

Only 21,629 of 807,679 nominal station-days qualified. At 50 mm the net difference is 280 days, or 12.95 per 1,000 selected days. The geographic and weekly sensitivity interval runs from −0.53 to 44.20 per 1,000. It includes zero. A global bias estimate would be unwarranted.

Osaka falls outside this complete-day sample. Replaying the separate Japanese station comparison gave 244 mm in September under three reporting windows versus 1,328 mm published. September 27 compares 19 mm with 329 mm. Four positive values match overlapping Kagoshima six-hour amounts. Replacing only the monthly value moves Osaka from first to fifth among 34 populated Septembers. This is a sensitivity calculation on the available history. The station evidence cannot establish the exact production code path or an operational impact.

### What happened on the reserved rainfall date?

The December 21 release contained 203,093,335 records in 12,581 files. Its latest date was December 21, but the four precipitation fields had **zero** Source 412 occurrences for that date. That leaves the withheld rainfall test pending. A later edition covering the same date could resolve it. We did not search for an alternative date that would produce a result.

### Other weather variables

In the December 18 baseline, 8,366,757 station records carried at least one of the four precipitation fields from Source 412. On those same records, the source code also appeared for temperature 6,727,549 times, wind speed 6,617,533 times and station pressure 6,310,723 times. These counts overlap. They establish shared source labels only. Testing a transfer of values for those variables would require separately defined observation and period rules.
