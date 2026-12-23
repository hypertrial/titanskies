# Rescanning Excluded Messages

`falsify_rescan` revisits the messages excluded by the exploratory alternatives search using the same frozen archive, raw inventory and December 21 census. It verifies the pinned manifest, each container digest, the census report and its row file. It records each previously excluded distinct payload by SHA-256, container, byte offset and original bulletin header, including any correction suffix. Repeated payloads are counted once, as in the earlier search; the logged location is the first encountered in sorted container order. The output summary hashes the message and candidate ledgers and the inputs.

For compressed messages, the reader accepts a scalar as constant across subsets or an array of exactly the subset count, and requires one identity, time and measurement occurrence per field. For uncompressed messages it examines subsets separately, allowing absent measurement fields but requiring unique identity and time keys. Both reject repeated measurement keys and statistical scopes rather than guess which fields belong together. Invalid or missing identity and time remain excluded. Every surviving station and observation minute is joined to the verified census; a candidate record includes its position, values, and quartet and wind comparison. A candidate is evidence for further review, not proof of receipt, version precedence, physical station identity or independence. Duplicate target identities within a message and other alternative interpretations require separate examination.

Message and subset exclusions are retained in the output, including reasons and counts. Therefore a negative result applies only to examined subsets and does not rule out a match in excluded material. This reader shares ecCodes and its tables with the previous reader and is not an independent decoder. Input corpus coverage remains incomplete. The search does not infer a time or station identity from the bulletin header, nor does it combine values across occurrences to manufacture a quartet.

Run from the repository root with a fresh output directory:

```sh
W=../titanskies-data/sigma412/world
S=$W/five.56kKAH
R=$W/falsify/review.atrYVw
.venv/bin/python -m research.station.falsify_rescan "$S" "$R/raw.jsonl" "$R/census" "$W/rescan-new"
.venv/bin/python -m pytest -q tests/research/test_falsify_rescan.py
```

## Retained Run

The retained `rescan-20261223b` run traversed all 15,015 previously excluded distinct messages and reproduced the earlier class counts: 7,882 compressed, 636 with measurement multiplicity, 3,825 with missing time and 2,672 with identity multiplicity. It examined 126,945 subsets in 10,953 messages. None joined a named station and observation minute in the December 21 census, so this restricted search found no new Brazilian-challenge or wind alternatives. This is a result for the examined subsets only.

The reader excluded 4,062 entire messages for identity multiplicity. In the remaining messages it excluded 592,407 subsets for identity multiplicity, 35,637 for missing time, 614 for invalid identity and 210 for measurement multiplicity or statistical scope. These exclusions leave substantial unresolved alternative material; they cannot support an exhaustive negative claim. The message ledger SHA-256 is `cae49e7d6c24e1acf46e22c52d8dee92349721f28fe33e2feab0017b6bed032b`. The candidate ledger is empty, with SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`. The summary records the pinned input hashes and both ledger hashes.

## Necessary Identity Components Across All Messages

A second pass inspected all 15,015 retained payloads, with 2,416,563 declared subsets. It took the distinct valid WMO block and station-number components reported by ecCodes for each message. This deliberately permits even unrelated subsets of a message to contribute separate components. Of the 15,015 messages, 6,732 lacked at least one of the two identity keys. An identity multiplicity exclusion in the first reader can mean zero occurrences as well as multiple occurrences.

The Lean kernel checked all 1,150 distinct pairs of component sets. None permit 86695 or 86971, even with arbitrary pairing. The theorem requires a valid local number below 1,000. Message-to-set extraction, the inventory and multiplicities remain external. Other identification schemes, other bulletin versions and missing containers remain outside this exclusion.

For all 5,012 census keys there were 35 messages allowing at least one loose combination of identity and timestamp components. All 35 were compressed. The subset-level pass examined all subsets in 23 of those messages and excluded only missing-time subsets in the other 12. None of the examined subsets had an exact key. No timestamp was supplied from a bulletin header. A second full run reproduced the same ledgers and summary.

Use `.venv/bin/python -m research.station.falsify_scope "$S" "$W/rescan-new/messages.jsonl" "$R/census" "$NEW"` after the rescan. Compile `$NEW/Scope.lean` as described in the [combined replay](precedence.md).
