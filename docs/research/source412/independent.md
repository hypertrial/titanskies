# Independent Packed-Wind Replay

`python -m research.station.sigma_independent ../titanskies-data/sigma412/world ../titanskies-data/sigma412/world/december-results` compares the raw packed wind speed and direction for eligible `wind=match` rows without importing ecCodes. It reads the original input container, verifies the container and BUFR frame SHA-256 digests, and checks the fixed header, subset roster, times, statistic markers, and final padding. It extracts the two fields bit by bit, rejects missing values, and checks the published scaled values. One original frame/subset can contribute to more than one edition row; both row and distinct-donor counts are reported.

The December inputs yielded 108 matching edition rows from 60 distinct frame/subset donors in five supported frames. The remaining 281 matching rows, in 131 frames, use unsupported layouts and are not independently validated by this replay. A rejected fixed-layout guard is counted as unsupported, not as evidence of agreement or disagreement. This analysis does not identify NOAA's source code or establish causality.

The decoder is deliberately limited to the exact 26-subset, uncompressed, edition-4, version-16 307096 Latvia profile previously used in `Sigma412.lean`. It assumes the published table interpretation and the fixed 2,597-bit subset layout, including replication structure, offsets and wind scales. The marker checks do not prove every intervening replication count, and the same layout assumptions underpin the earlier decoder: this replay independently executes packed-bit extraction but is not an independent derivation of that descriptor layout. Case selection, donor positions, observed values and edition associations come from the existing result files and are trusted; this check does not independently reconstruct those associations. SHA-256 checks bind the replay to the file digests supplied by the inventory, not to an independently authenticated source.

`lean/SigmaIndependent.lean` proves uniqueness and missing-value rejection for the stated scaling relation. It does not prove the byte decoder, descriptor interpretation, identity associations, or claims about production processing. The tests exercise unaligned extraction, guard mutations, value mutations, and container integrity failures using synthetic data.

## Variable Replication and Raw Byte Certificates

A second reader, `sigma_stream`, independently traverses the transmitted bits. It accepts two explicit edition-4 profiles, the Latvian WMO table version 16 sequence and the version 38 sequence with six descriptors in total. It expands Table D sequences, consumes delayed factors before repeating the specified number of raw descriptors, and tracks subset boundaries through the end of Section 4. It obtains donor positions from the actual wind occurrences, including mixed widths. It verifies both station IDs and times, code 9 and its reset, and compares the scaled pair with the predicted and published columns. It stops on unsupported layouts or disagreement. It shares the pinned WMO definitions distributed with ecCodes 2.48.0 but makes no library calls for decoding.

Across the twelve December containers, the reader reproduced 389 comparisons from 136 distinct frames. The 169 earlier-release comparisons overlap the 220 later-release station-minutes. All agreed. Selection still comes from the original case inventory and the published values still come from the original join. This is a second decoding of every comparable pair, not an independent search for overlooked cases.

The Lean kernel accepted 389 additional examples checking the two station-ID byte slices and the packed statistics block for each comparison. The checker extracts the label, reset, direction and speed and rejects missing encodings. The byte offsets, descriptor semantics, inventory, frame selection and association to GHCNh remain external inputs. The general `WorldSigma.address_unique` theorem proves that distinct valid subset and occurrence addresses cannot occupy the same flattened position. This result allows variable widths and repeated measurements. It does not imply a unique numerical donor when values tie.

### Reproduction

Set W to the study directory and OUT to the replay output. Export these four pinned definitions into the study directory before running the integrated replay. The paths assume the Python 3.12 wheel. Use fresh output names for the separate check.

```sh
E=.venv/lib/python3.12/site-packages/eccodeslib/bin/codes_export_resource
for name in element.table sequence.def; do
  "$E" -d "bufr/tables/0/wmo/16/$name" "$W/16-$name"
  "$E" -d "bufr/tables/0/wmo/38/$name" "$W/$name"
done
.venv/bin/python -m research.station.sigma_stream "$W" "$OUT" "$W/StreamReplay.lean"
FILE=$(realpath "$W/StreamReplay.lean")
(cd lean && lake env lean "$FILE")
```
