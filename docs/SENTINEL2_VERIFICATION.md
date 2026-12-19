# Sentinel-2 Verification: Status, Model, and Audit Outcome

**Status: research-only — not promoted.** The checker in `ingest/sentinel2/` implements the claim below and passes its synthetic suite, but no real-data audit could be run in the working environment in December 2026 because it contains no Copernicus Data Space (CDSE) credentials, which satellite-data downloads require. This product is therefore **not** wired into `make nasa-check` or `make verify`, and no public-grade claim is made.

## The contracted claim (as frozen before the audit attempt)

For Sentinel-2 L2A tiles with processing baseline ≥ 02.12 (Sen2Cor ≥ 2.12 documentation, whose valid-pixel denominator is explicit): each `MTD_TL.xml` percentage for SCL classes 2–11 must equal `100 · (class pixel count) / (valid pixels)` within half the last printed decimal, where valid pixels exclude class 0 (no-data) and class 1 (saturated/defective). The ten percentages then sum to 100 within printing rounding. This is pinned in [`shared/sentinel2-contract-v1.json`](../shared/sentinel2-contract-v1.json) (`sentinel2-scl-v1`).

Explicitly **not** claimed:

- `CLOUDY_PIXEL_PERCENTAGE` equality with any SCL class combination — that field descends from the Level-1C cloud mask, not the SCL band (recorded as a diagnostic in evidence and audits only);
- anything for baselines below 02.12, whose denominator definition is not pinned in their documentation (UNKNOWN by contract);
- land-cover accuracy against the ground.

Copernicus Sentinel data is free and open with attribution ("Copernicus Sentinel data [Year]"), which permits evidence records.

## Audit attempt (December 2026) — gate failure: no credentials

[`scripts/audit_sentinel2.py`](../scripts/audit_sentinel2.py) sampled the frozen frame (340 items: months 2026-01…2026-10, 34 per month from the anonymous CDSE STAC metadata search) and then recorded every unit `unavailable` with failure kind `NoCredentials`: the environment carries no `CDSE_CLIENT_ID`/`CDSE_CLIENT_SECRET`, and CDSE asset downloads require an OAuth2 bearer token. **0 items were decided**, so the hard promotion gate (n ≥ 300 decided units, UNKNOWN/failure budgets, adjudicated contradictions) cannot pass. STAC metadata itself is anonymous and the sample frame, item IDs, and processing versions are recorded in the audit summary for a future run.

Two further pins remain open until a credentialed run:

1. **Element mapping.** The reader maps `MTD_TL.xml` percentage elements to SCL classes by class-keyword names, best-effort from the Sen2Cor IODD. A first real tile must confirm the exact element names (and that `SNOW_PIXEL_PERCENTAGE` is indeed the Level-1C field to exclude) before any verdict on real data is meaningful.
2. **Supplier checksum.** CDSE STAC assets do not currently expose a checksum this checker accepts under the Landsat-style provenance keys; until one is available, real-audit contradictions would be provenance-gated to UNKNOWN with arithmetic gaps as diagnostics.

## To promote this product

1. Supply CDSE client credentials via environment (`CDSE_CLIENT_ID`/`CDSE_CLIENT_SECRET`) in a credentialed environment; run `scripts/audit_sentinel2.py` unchanged.
2. Confirm/repair the element mapping on the first real tiles (pre-flight), freeze any mapping correction into the contract basis, then run the full ≥ 300-tile frame against the hard gate.
3. On gate pass only: wire `titanskies_sentinel2` suites into `make nasa-check` and update the product lists.

## Limitations (research checker)

- Within-package consistency only; no statement about classification correctness.
- The Lean executable (`titanskies_sentinel2`) is built by `make lean-build` so the synthetic suite runs, but the product is excluded from `make nasa-check` until promotion.
