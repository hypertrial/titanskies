"""Diagnostic recount of the frozen same-minute pressure buckets.

The text and Parquet witnesses share one historical projection. Agreement
checks decoding and retention only. Reconcile separately with a new search.
"""

import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow.parquet as pq
from bettong.correspondence import compare

PINS = {
    "triples-check.parquet": "aff3f4ab393406c9dfdf16a14c74296e3098a38b3ecc7fc06cf9ee17b80aa28e",
    "triples-check.txt": "4a947272a6ed3f95ee24a47d4c156528b299f5d73c259b9945a058d54aeafa5f",
}


def require(condition):
    if not condition:
        raise ValueError("Invalid triple witness")


def read_candidate(text):
    words = text.split(" ")
    require(5 <= len(words) <= 4101 and len(words) % 4 == 1)
    nums = [int(w) for w in words]
    require(all(w == str(n) for n, w in zip(nums, words, strict=True)))
    rows = [("query", tuple(words[2:5]), tuple(nums[2:5]))]
    for i in range(5, len(words), 4):
        require(0 <= nums[i] <= 99999 and nums[i + 3] == nums[4])
        rows.append((f"{i}:{nums[i]}", tuple(words[i + 1 : i + 4]), tuple(nums[i + 1 : i + 4])))
    return nums[0], nums[1], rows


def parquet_rows(source):
    with pq.ParquetFile(source) as data:
        require(data.metadata.num_rows == 708786)
        for batch in data.iter_batches(4096):
            yield from batch.to_pylist()


def _write(folder, destination):
    digest = hashlib.sha256()
    counts = Counter()
    last = (-1, -1)
    with (folder / "triples-check.parquet").open("rb") as a, (folder / "triples-check.txt").open("rb") as b:

        def authenticate():
            for source, pin in zip((a, b), PINS.values(), strict=True):
                source.seek(0)
                require(hashlib.file_digest(source, "sha256").hexdigest() == pin)
                source.seek(0)

        authenticate()
        with destination.open("xb") as sink:
            for record, raw in zip(parquet_rows(a), b, strict=True):
                key = (record["file_no"], record["row_no"])
                require(key > last and raw == record["certificate"].encode("ascii") + b"\n")
                last = key
                expected, local, left = read_candidate(record["certificate"])
                # Separate tokenization of the text artifact. Keep every occurrence.
                tokens = raw[:-1].split(b" ")
                right = [("query", tuple(t.decode() for t in tokens[2:5]), tuple(map(int, tokens[2:5])))]
                for i in range(5, len(tokens), 4):
                    values = tokens[i + 1 : i + 4]
                    right.append((f"{i}:{tokens[i].decode()}", tuple(t.decode() for t in values), tuple(map(int, values))))
                result = compare(tuple(row[0] for row in left), left, right, fields=3, allow_empty=True)
                ids = sorted(int(m.split(":")[1]) for m in result.matches)
                donors = [n for n in ids if n != local]
                verdict = -1 if not donors else donors[0] if len(donors) == 1 else -2
                require(verdict == expected)
                counts["empty"] += len(left) == 1
                counts[("none", "one", "many")[min(2, len(donors))]] += 1
                line = [*key, record["stamp"], local, *left[0][2], donors]
                chunk = (json.dumps(line, separators=(",", ":")) + "\n").encode("ascii")
                sink.write(chunk)
                digest.update(chunk)
            sink.flush()
            os.fsync(sink.fileno())
        authenticate()
    with destination.open("rb") as data:
        require(hashlib.file_digest(data, "sha256").digest() == digest.digest())
        return {
            "scope": "conditional on supplied pressure buckets",
            "inputs": PINS,
            "counts": dict(counts),
            "results": digest.hexdigest(),
        }


def recount(folder, destination):
    with TemporaryDirectory(dir=destination.parent) as private:
        stage = Path(private) / "rows"
        receipt = _write(folder, stage)
        os.link(stage, destination)
    return receipt


if __name__ == "__main__":
    print(json.dumps(recount(Path(sys.argv[1]), Path(sys.argv[2])), sort_keys=True))
