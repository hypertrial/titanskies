# When repeated rainfall amounts agree

Two entries for the same duration can give one answer. A report containing two one-hour amounts of zero admits only zero for that period. It still contains two entries. Conversely, an observed pair of 968 and 5 mm admits two distinct answers. Keeping both avoids converting a large discrepancy into a presumed correction.

| Outcome among 4,536,974 unresolved fields | Fields |
|---|---:|
| Repeated amounts agree with one another and the publication | 57,518 |
| Repeated amounts agree with one another and differ from publication | 6,895 |
| Repeated amounts disagree with each other | 4 |
| Original source identity ambiguous | 4,044 |
| Remaining fields without a decisive numeric comparison | 4,468,513 |

The 64,413 single-valued comparisons include 62,435 nominal and 1,978 daily cases. The discrepancies include 6,891 nominal and four daily cases. All 6,895 lack measurement and quality codes. These are conditional numerical differences. The original source-ambiguous group remains separate even where a lookup returns a value. None of the 64,413 carried the two previously defined ordering signatures.

For 3,194,419 fields originally missing a unique period amount, a separate Python pass over NCEPLIBS output reproduced every candidate list and verdict. It found 64,417 fields with repeated values, including all four conflicts. Both passes share the original bulletin archive. The second pass sealed its output before comparison, but the author had seen the aggregate results.

None of 37,242 three-hour fields produced an eligible three-hour reference. In 16,721 cases another duration matched numerically. A duration change alters the measurement. The retained hourly descriptor cannot establish a fifteen-minute value for the 4,962 excluded fields. We preserved them as exclusions. Other report formats and hour 24 remain unsupported. No interpolation or inferred zero fills these gaps.

See transitions.csv and reconstructions.parquet for original reasons, reported values, full candidate lists and finite bounds. Amounts in that table are thousandths of a millimetre. Missing inputs leave physical rainfall unconstrained.
