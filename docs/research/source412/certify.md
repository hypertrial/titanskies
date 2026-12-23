# Conditional Raw-Wind Certificates

This replay tests the selected `wind=match` rows in a frozen case inventory. It verifies container and frame digests, traverses the supported version 16 and 38 descriptor layouts using the pinned tables, and generates Lean examples from raw byte slices. The Lean kernel checks both station identity slices, the donor's statistics block and code 9, the prefix-sum address of the donor's second occurrence, and the published speed and direction. Where the named station has a complete primary pair, the kernel checks that pair is valid and whether it equals the published pair. Thus each differing complete pair falsifies that specific own-primary numerical explanation under the supplied slice and field interpretation; equal pairs would not distinguish explanations.

For the frozen `five.56kKAH` snapshot the generated examples cover **889 edition rows**. In **880** the named primary pair was complete and differed; nine had an incomplete named primary pair and receive no own-primary comparison. Rows and editions may overlap. These are selected comparisons, not independent stations or an archive-wide rate. An absent, unsupported, or disagreeing selected frame stops generation rather than being counted as agreement. The snapshot and generated certificates stay in the local data directory.

The proof is conditional: the table walker, offsets, framing, table interpretation, SHA-256 implementation, case selection, time and release joins, and the origin of the files are outside Lean's proof. The certificate uses byte slices supplied by the Python reader, not a Lean parser of the complete frame. It does not prove that the declared source code exists, identify NOAA's processing implementation, or establish that NOAA received the same message. A numerical equality does not prove a causal mechanism or a unique value match. The general address-uniqueness theorem in `WorldSigma` concerns addresses, not numerical uniqueness.

Reproduce using the existing snapshot, its four pinned local table files, and a fresh output directory. The generator rejects duplicate edition, frame and position keys and requires a fresh output directory. Set OUT to a new directory path.

```sh
W=../titanskies-data/sigma412/world/five.56kKAH
.venv/bin/python -m research.station.sigma_certify "$W" "$W/results" "$OUT"
(cd lean && lake build Source412Evidence)
FILE=$(realpath "$OUT/Evidence.lean")
(cd lean && lake env lean "$FILE")
.venv/bin/python -m pytest -q tests/research/test_sigma_certify.py
```

## General Primary-Position Constraints

`Source412Evidence.lean` also proves constraints independent of the selected wind examples. For a one-based donor index `j`, suppose each preceding subset has one or two occurrences and the donor's primary is at flattened position `t`. Then `j ≤ t ≤ 2j−1`. If every preceding subset has two occurrences, `t = 2j−1`. Conversely, every integer in that range can be realized by a prefix of one- and two-occurrence subsets. These are structural results about the stated model; they do not establish which widths actually occurred in any given frame.

For donors `j₁ ≤ j₂` in a common stream, their primary positions satisfy `j₂−j₁ ≤ t₂−t₁ ≤ 2(j₂−j₁)`. Individually admissible positions may therefore be incompatible jointly. The checked examples include a primary one position before the uniform-two position and show that a primary one position after it is impossible under these assumptions. In a two-station roster, a primary at `2j−1` inside the roster must have `j = t = 1`, excluding a cross-donor primary under that condition regardless of station ordering. This corollary is conditional on the model and does not itself validate the eight Brazilian cases.
