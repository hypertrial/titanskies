# RRQPE Verification: Status, Model, and Audit Outcome

**Status: promoted (counts+maximum scope).** Contract v2
(`shared/rrqpe-contract-v2.json`, `rrqpe/v2`) claims only the
successful-pixel count, the rain-pixel count, and the maximum. The
pre-registered withheld confirmation audit passed its gate in full
(details below): counts+maximum SAT on every sampled file with 0 Lean
disagreements. The RRQPE suite now runs in `make nasa-check`. Minimum,
mean, and standard-deviation are diagnostic-only under v2 and never
enter a verdict; within-file consistency only, no statement about
rainfall accuracy against the ground.

## The contracted claim (v2)

Over good-quality pixels (DQF=0, non-fill) in one GOES-19 `ABI-L2-RRQPEF` file:

- `total_pixels_with_successful_retrieval` equals the good-pixel count (exact);
- `total_pixels_with_rain` equals good pixels with rainfall rate > 1 mm/h (DN ≥ 656 at the file packing scale; exact);
- stored maximum over good pixels with rate < 100 mm/h agrees with the exact DN-derived maximum inside a one-packing-step envelope plus one float32 ulp.

Counts are exact integers decidable from DN/DQF alone and carry no
tolerance. Only the maximum carries an envelope: stored statistics are
computed on unquantized float rates in the provider pipeline, DN values
are those rates quantized to the packing step (half-step quantization),
and pre-flight files showed provider float32 accumulation slack on top
(half-step), giving one full packing step each way plus one float32 ulp
of the stored maximum, stated a priori from the file's own
`scale_factor`.

Still reported, never verdict (diagnostics): stored minimum, mean, and
standard-deviation (population or sample) over the same < 100 mm/h
subset, compared inside the same envelope;
`total_rain_volume` (numeric before 2025-05-21 as an uncapped sum over
good pixels with rate >1 mm/h; stored −999 from DO.15, then NaN from
2026-07-09); and
`rainfall_rate_outlier_pixel_count` (no candidate definition matched).

Z3 remains the producer (exact rational counts and the maximum
envelope encoded in SMT-LIB, with the usual supplier-provenance gate:
an UNSAT verdict needs a supplier checksum field, e.g. the S3 ETag).
The Lean executable (`titanskies_rrqpe`, built by `make lean-build`)
re-decides the same counts+maximum claim from the `RRQPE2` line format
(counts exact, maximum in DN units); malformed lines return `error`,
and an empty subset / missing stored maximum is `UNKNOWN` when the
counts match. Sealed evidence records (`rrqpe-evidence`, schema 2) pin
the v2 contract hash and versions.

## Why v1 was rescoped (December 2026 discovery audit)

[`scripts/audit_rrqpe.py`](../scripts/audit_rrqpe.py) audited 352 real
files (discovery frame: the 15th of each month 2025-01…2026-10, hours
00/06/12/18 UTC, four files per hour; the public GOES-19 RRQPEF stream
ends at 2026 day 306), each decided with the S3 ETag as supplier
provenance and cross-checked by the Lean checker (0 disagreements, 0
download failures):

- **262 SAT, 90 UNSAT** under the v1 all-sub-claims contract. By
  sub-claim: successful pixels 352/352 SAT, rain pixels 352/352 SAT,
  maximum 352/352 SAT; minimum 333/352 SAT; mean and standard deviation
  272/352 SAT.
- **Adjudication — spec-definition change, not provider contradictions.**
  Every UNSAT file from 2025-01 through 2025-05 (16/16 each month)
  stores mean/standard-deviation over *positive-rate* good pixels
  (0 < rate < 100 mm/h: e.g. stored mean 8.444 vs all-good mean 0.124,
  matching the positive-only mean 8.44438), while files after
  2025-05-21 store them over *all* good pixels below 100 mm/h. Slot-level
  sampling pinpoints the switch to the GOES-R Ground System DO.15.00.00
  go-live on 2025-05-21 (GOES-19: last positive-only slot 17:30Z, first
  all-good slot 17:50Z, 17:40 slot absent; GOES-18 flips at its 1701Z
  go-live) — the same deployment that introduced the FDCC zero-minimum
  writer behavior. June 2025 files are uniformly all-good; May is the
mixed month. No *documented, semantic* in-file variable discriminates
the eras, but two undocumented DO.15 casualties separate them
empirically: the `spatial_resolution` string ("2km at nadir" →
"2.0km at nadir"; perfect on 707/707 classified files) and
`total_rain_volume` (numeric → −999 fill at DO.15, perfect on 368/368
cached 2025 files and every transition sample; the later flip to NaN
in 2026 — pinpointed to 2026-07-09 14:40–17:00Z — is not marked by the
format string). The 19
  minimum failures do not cleanly follow the switch: the stored minimum
  behaves as the smallest *positive float* rate in the early era, which
  is not DN-decidable (DN 0 mixes exact-zero and small-positive floats),
  and post-switch minima still fail in both directions.

Under the discovery gate's adjudication rule these are definition
mismatches, so the v1 moments claim was not promoted post-hoc. Contract
v2 rescopes the verdict to the sub-claims that passed everywhere
(counts + maximum) and demotes minimum/mean/standard-deviation to
diagnostics; promotion required a fresh withheld confirmation audit.

## Withheld confirmation audit (contract v2) — gate passed

Frame (pre-registered, disjoint from discovery): the **10th of each
month 2025-02…2026-09, hours 03/09/15/21 UTC, up to four evenly-spaced
files per hour** from the public `noaa-goes19` bucket (20 months ×
4 hours × 4 files = 320 files), run with
`scripts/audit_rrqpe.py --frame withheld` (the old discovery frame
remains selectable as `--frame discovery`). Gate: **counts+maximum SAT
on every file and 0 Lean disagreements.**

Outcome of the December 2026 withheld run: **320/320 files SAT** —
successful pixels 320/320, rain pixels 320/320, maximum 320/320 — with
**0 Lean disagreements, 0 download/listing failures**, and the gate
passed (exit 0). Consistently with the rescoping, the diagnostic-only
moments still mismatch on the early-era files (mean/standard-deviation
diagnostic UNSAT on 64 files, the Feb–May 2025 positive-rate era;
minimum diagnostic UNSAT on 18 files) without affecting any verdict.

## Limitations

- Within-file consistency only; no statement about rainfall accuracy
  against the ground.
- The maximum sub-claim is over good pixels with rate < 100 mm/h (the
  provider's statistics subset); pixels at or above 100 mm/h enter only
  the rain count.
- Mean/standard-deviation era-scoping would require a *documented* in-file
  discriminator for the provider definition change. Empirical markers
  exist (above) but are undocumented DO.15 casualties, so the moments
  remain diagnostics; era-scoping on those markers is not promoted.
