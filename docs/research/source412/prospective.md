# Local Forecast Commitment for Two Pilots

Both retained input-only forecasts replay exactly with the current `make_forecasts`, including all competing predictions and missing values. The early pilot's original forecast records an older `sigma_blind.py`; the retained frozen copy has the recorded digest. The later pilot records the current version. The replay verifies both recorded model digests, their shared dependencies, each source digest, and the complete generated rows and counts. All 235 early envelope references and all 95 later references matched retained binary payloads by SHA-512. This identifies matching bytes; it does not authenticate the original sender or NOAA's receipt.

| Pilot | Observation times UTC, 23 December 2026 | Frames / excluded | Forecast slots / conflicting slots | Stations |
|---|---|---:|---:|---:|
| Early | 09, 10, 11 | 234 / 192 | 4,397 / 31 | 551 |
| Later | 15 | 95 / 55 | 3,016 / 1 | 377 |

The sets have 331 station IDs in common, but zero common station-minutes, forecast slots or payload digests. Both are in the same ISO week. The source captures are not a census of all transmission or publications; excluded frames and missing or unsupported profiles limit coverage. Slot counts are per variable and are not independent cases. Shared station IDs do not prove independent stations or bulletin families.

Among unique-variant slots, the shifted and named models disagree on 369 early and 297 later numeric pairs; shifted and donor-primary disagree on 182 and 160 respectively. The remaining comparable pairs tie, and missing values are counted separately in the commitment. These are **input-only model contrasts**, not accuracy measurements. They do not address joint identity, missingness and value outcomes required by the proposed primary endpoint.

The local RFC 3161 request commits to the source projections, forecasts, available model copies, dependencies, later capture index, protocol and this replay's code. A request is **not a timestamp response** and proves no date or independent registration. No request was transmitted and no outcome files were read in this replay. The existing protocol records prior outcome exposure. The pilots have no verified independent timestamp before a first-release cutoff, no verified blinded independent team, no 30 independent weeks or verified 30 independent bulletin families, and no demonstrated 90% power for the primary design. They receive no confirmatory credit. The [validation design](trace-validation.md) requires these and further gates before prospective inference.

To reproduce, use the retained `boundary412` directory and a fresh output directory outside Git:

```sh
.venv/bin/python -m research.station.sigma_prospective "$BOUNDARY" "$OUT"
openssl ts -query -in "$OUT/request.tsq" -text
.venv/bin/python -m pytest -q tests/research/test_sigma_prospective.py tests/research/test_sigma_blind.py
```

Compare the query's message imprint with the SHA-256 digest of `commitment.json`. The request uses a fresh nonce and therefore need not be byte-identical across replays. The commitment references local source data by digest; its receipt-time metadata and original binary provenance remain unverified. Any future independent timestamp submission, registration or outcome access needs separate authorization and cannot retroactively make these exposed pilots confirmatory.
