# RRQPE Verification: Status, Model, and Audit Outcome

**Status: research-only — not promoted.** The checker in `ingest/rrqpe/` implements the claim below and passes its synthetic suite, but the December 2026 real-data audit failed the pre-registered promotion gate for the moments sub-claims (provider definition change, adjudicated below). This product is therefore **not** wired into `make nasa-check` or `make verify`, and no public-grade claim is made. The counts and maximum sub-claims passed on every audited file and are candidates for a future promotion pass with a fresh withheld confirmation audit.

## The contracted claim (as frozen before the audit)

Over good-quality pixels (DQF=0, non-fill) in one GOES-19 `ABI-L2-RRQPEF` file:

- `total_pixels_with_successful_retrieval` equals the good-pixel count;
- `total_pixels_with_rain` equals good pixels with rainfall rate > 1 mm/h (DN ≥ 656 at the file packing scale);
- stored minimum/maximum/mean/standard-deviation describe good pixels with rate < 100 mm/h, compared against exact DN-derived rational statistics inside a one-packing-step envelope plus one float32 ulp (population or sample standard deviation).

`total_rain_volume` (stored NaN in pre-flight files) and `rainfall_rate_outlier_pixel_count` (no candidate definition matched) are diagnostics only and never enter a verdict.

## Real-Data Audit (December 2026) — gate failure, adjudicated

[`scripts/audit_rrqpe.py`](../scripts/audit_rrqpe.py) audited 352 real files (frozen frame: the 15th of each month 2025-01…2026-10, hours 00/06/12/18 UTC, four files per hour; the public GOES-19 RRQPEF stream ends at 2026 day 306), each decided with the S3 ETag as supplier provenance and cross-checked by the Lean checker (0 disagreements, 0 download failures):

- **262 SAT, 90 UNSAT.** By sub-claim: successful pixels 352/352 SAT, rain pixels 352/352 SAT, maximum 352/352 SAT; minimum 333/352 SAT; mean and standard deviation 272/352 SAT.
- **Adjudication — spec-definition change, not provider contradictions.** Every UNSAT file from 2025-01 through 2025-05 (16/16 each month) stores mean/standard-deviation over *positive-rate* good pixels (0 < rate < 100 mm/h: e.g. stored mean 8.444 vs all-good mean 0.124, matching the positive-only mean 8.44438), while files from mid-2025 onward store them over *all* good pixels below 100 mm/h. The contracted all-good definition is simply wrong for the early era, and no in-file variable (`algorithm_product_version_container` is a sentinel in both eras) discriminates the eras. The transition month (2025-06) is mixed.
- The 19 minimum failures (10 minimum-only, 9 with mean/std) follow the same pattern: the stored minimum is the smallest *positive float* rate, which is not DN-decidable (DN 0 mixes exact-zero and small-positive floats), and exceeds the computed all-good minimum (0) by more than one packing step in 19 files scattered through 2026 as well.

Under the gate's adjudication rule (≥ 80% of UNSAT must be true contradictions), these are definition mismatches, so the moments claim fails promotion. The counts and maximum sub-claims have no era dependence and passed everywhere; promoting them requires a rescoped contract plus a fresh withheld confirmation sample, which this pass deliberately does not do post-hoc.

## What would promote this product

1. Rescope the contract: promote successful/rain counts and maximum now (confirmation audit on a fresh frame); keep mean/standard-deviation era-scoped only if an in-file discriminator for the provider definition change is found in archived documentation.
2. Drop the minimum sub-claim or reformulate it one-sidedly (stored minimum ≥ 0 and ≤ smallest positive-DN rate + envelope), since the positive-float minimum is not DN-decidable.
3. Re-run the hard gate on withheld files only.

## Limitations (research checker)

- Within-file consistency only; no statement about rainfall accuracy against the ground.
- The checker and Lean executable (`titanskies_rrqpe`) are built by `make lean-build` so the synthetic suite runs, but the product is excluded from `make nasa-check` until re-promotion.
