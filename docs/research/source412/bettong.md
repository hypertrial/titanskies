# Experimental Bettong 3 Comparisons

These retrospective checks compare retained Source 412 extracts. They cannot
establish complete acquisition, exhaustive candidate coverage, production cause
or independent attestation. Keep the existing [replay procedures](README.md)
and the project's pinned Bettong environment unchanged.

Run from the TitanSkies root with `PY` set to the absolute path of a separate
Python 3.12 interpreter containing the reviewed Bettong 3 development wheel and
PyArrow. Verify the wheel against a trusted digest first. Keep inputs and
outputs outside the checkout. The synthetic test needs no private data.

```sh
"$PY" -B -m unittest research.source412.test_bettong_witness
"$PY" -B -m research.source412.bettong_witness ../titanskies-data/station-audit
```

The second command requires the pinned July station file, packet.csv and
packet.tsv. Both parsers check the original tokens against the declared
conversions before comparing the two candidate reports. The three-field match
uses temperature, wind speed and station pressure. Sea-level pressure is a
separate control. Differences are published minus report in tenths of °C,
m/s and hPa. This frame alone cannot establish uniqueness across the archive.

## Other Private Diagnostics

Run each script with `"$PY" -I -B research/source412/SCRIPT.py` followed by
the arguments below. Use a private directory with a restrictive umask and new
output paths. Check the exit status before consuming stdout. Retain the source
pins and independently authenticate results before reuse.

| Script | Positional arguments and scope |
| --- | --- |
| bettong_triples | Source directory containing both triples-check projections, then a new JSONL path. Counts occurrences in the supplied pressure buckets. |
| bettong_order | Directory containing MANIFEST, weather files and weather.parquet, then the pinned reference.parquet cohort. Capture ordered JSONL from stdout. |
| bettong_daily | Directory containing selected.jsonl, days.parquet and reference.parquet, paper tables directory, ordered JSONL path and its independently trusted SHA-256. |
| bettong_editions | Directory with the two July prefix samples and their CSV projections, then a new receipt directory. Save the manifest printed to stdout. Coverage is one station. |
| bettong_latvia | New JSON output path. Requires the sibling titanskies-data and publications trees. |
| bettong_osaka | No arguments. Uses retained paper tables for conditional substitution and forecast comparisons. |

Agreement between two formats from one decoder leaves that decoder as a
shared dependency. Separate raw reconstruction and independent review remain
necessary. No command here promotes a finding or changes the published record.
