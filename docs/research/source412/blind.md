# Frozen prospective field comparison

This procedure freezes predictions from captured WIS2 bulletins before inspecting the corresponding GHCNh release. It compares three specified field-level models: the occurrence at the target's position in the flattened field stream, the target station's own primary value, and the flattened occurrence's donor station's primary value. Each uses the gateway decoder’s order and scale. For unequal positive subset widths the forecast recomputes the full flattened field stream. The models can tie; a tie does not distinguish them. This is a proposed test, not a result or proof of a NOAA implementation.

## Freeze

First capture and verify WIS2 envelopes and produce `ordered.jsonl` using `boundary_fetch` and `boundary_order`. Save the capture and its receipts, including failures, outside Git. Before examining GHCNh for these station-hours, run the following with a new filename; it refuses to overwrite an existing commitment:

```sh
P=.venv/bin/python
$P -m research.station.sigma_blind freeze "$W/ordered.jsonl" "$W/blind-forecast.json"
```

Record the printed SHA-256 independently and timestamp or otherwise publish it before obtaining outcomes. Preserve the exact input and forecast bytes. The local timestamp in the forecast does **not** prove when it was created or that outcomes were unseen. Without an independently verifiable commitment predating availability or inspection of outcomes, describe the exercise as a retrospective replay. Do not select or alter slots based on the results.

The forecast includes all supported field predictions from decoded multi-station, single-time, unique-ID frames at exact hours. It records every distinct candidate for a station-hour-variable, including null values and donor/occurrence. A changed donor or occurrence makes a conflict even when values coincide. Multiple identical frames collapse to one candidate. Unsupported and single-station frames, non-hourly times and frames with ambiguous rosters are outside the comparison. The forecast binds the ordered input and relevant code hashes; it does not itself preserve or validate the original capture chain. Retain `index.csv`, notification and bulletin bytes to audit that chain.

## Score later

Save the later GHCNh by-year PSV station files into a separate directory. Record when and how they were obtained. Use complete, unmodified files; file hashes appear in the output. Supply the previously committed digest, not a digest copied from an altered file:

```sh
$P -m research.station.sigma_blind score "$W/blind-forecast.json" "$COMMITMENT" "$PUBLICATION_DIR" "$W/blind-score.json"
```

The scorer reads PSV files directly in the supplied directory, identifies station-hours through WMO IDs in their field metadata and requires a unique publication row. Each numeric field requires Source 412, FM94_1, the exact WMO ID, clean flags and an exact thousandth-unit value. Only blank fields with matching source metadata count as missing. Unattributed blanks, flagged, other-source, invalid, duplicate, and unidentifiable records remain unresolved. A row with no identifying WMO field cannot be linked and is reported as `no_identified_row`, so that category is not proof that the publication lacks a row. Scores preserve model ties, null predictions, missing outputs, numeric equalities and disagreements separately. Conflicting candidate forecasts are excluded from model scoring and counted explicitly. Counts are by station-hour-variable, not independent stations or independent bulletins.

This scorer makes no inference about the age of a publication or whether a source field is scientifically comparable to a particular repeated BUFR occurrence. Examine capture completeness, release coverage, field semantics, corrections and overlapping cases before interpreting counts. In particular, precipitation and statistical fields can carry different time periods or meanings even if values match. A match is numerical correspondence, not evidence of production code or the location of any transformation.

## December Pilot

Before inspecting corresponding outcomes, we froze 4,397 station-hour-variable slots from 234 frames captured earlier on December 23, 2026. Of these, 31 have conflicting predictions. The input combines ordered files from the five 10 and 11 UTC capture directories. The local SHA-256 commitment is `943f597b74507738f81afbcdde0ad6b8ced3bfa53b251a8b77bd355d35a36401`. The original module is retained next to that forecast. A later scorer fix counts and excludes unrelated 24:00:00 rows, consistent with the historical projection. Preserve this distinction when reproducing the pilot.

For this pilot, report exact numerical wins over both alternatives separately for wind speed and direction on unique second occurrences where the models differ, with the full missingness and conflict counts. Report ties separately. Do not treat repeated fields or overlapping editions as independent trials. No outcome was used to choose between candidate versions. This remains exploratory pending independent timestamping, release coverage, actual scoring and independent replication.
