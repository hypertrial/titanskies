# Sentinel-2 Verification: Guarantees, Model, and Limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions for Sentinel-2 L2A. It is the contract for interpreting every Sentinel-2 result.

**Status: promoted (December 2026).** The claim below passed a hard real-data promotion gate on two independent frames (see Audit). Zero verified contradictions were found; promotion rests on the gate's zero-yield clause with the distinct-value argument in the audit section.

## The Single Question

Can the SCL class percentages published in a Sentinel-2 L2A tile's `MTD_TL.xml` metadata mathematically agree with the SCL band delivered in the same tile package? This checker is scoped to the versioned `sentinel2-scl-v1` interpretation in [`shared/sentinel2-contract-v1.json`](../shared/sentinel2-contract-v1.json), for processing baselines ≥ 02.12. Agreement is internal to the tile package; it is not a claim about land-cover accuracy against the ground.

**Not claimed:** `CLOUDY_PIXEL_PERCENTAGE` equality with any SCL combination — that field descends from the Level-1C cloud mask, not the SCL band (carried as a diagnostic only). Baselines below 02.12 do not state the valid-pixel denominator in their documentation and are UNKNOWN by contract.

## The Model and the Claim

For baselines ≥ 02.12 (Sen2Cor 2.12.04 IODD), each reported percentage for SCL classes 2–11 must equal `100 · (class pixel count) / (valid pixels)` within the contract tolerance, where valid pixels exclude class 0 (no-data) and class 1 (saturated/defective). The ten percentages then sum to 100 within printing rounding.

Element names were pinned on a real `MTD_TL.xml` in December 2026 pre-flight: `CAST_SHADOW_PERCENTAGE`, `CLOUD_SHADOW_PERCENTAGE`, `VEGETATION_PERCENTAGE`, `NOT_VEGETATED_PERCENTAGE`, `WATER_PERCENTAGE`, `UNCLASSIFIED_PERCENTAGE`, `MEDIUM_PROBA_CLOUDS_PERCENTAGE`, `HIGH_PROBA_CLOUDS_PERCENTAGE`, `THIN_CIRRUS_PERCENTAGE`, `SNOW_ICE_PERCENTAGE`, printed to six decimals. `MTD_TL.xml` carries no baseline element; the audit takes the processing baseline from STAC metadata (`processing:version`, equivalently the `N####` item-id segment).

**Tolerance.** Half the last printed decimal (5e-7 percentage points at six decimals) plus two float32 ulps at 100 (2 × 7.6e-6). Two float32 roundings separate the exact rational percentage from the printed decimal: the provider's float32 division computing the percentage, and float32 storage before printing. This was calibrated in two disclosed steps: a one-ulp envelope (storage only, from the pre-flight tile whose computed snow percentage 99.90354345 differs from the printed 99.903542) produced five provenance-gated contradictions in the first audit frame with gaps of 0.93–1.11e-5 points (1.2–1.45 ulps); the mechanism (division + storage roundings) motivates the second ulp, after which a fresh withheld frame confirmed the claim (below).

Z3 decides each class percentage as an exact rational interval test and exports standalone SMT-LIB. The Lean checker in [`lean/Sentinel2Main.lean`](../lean/Sentinel2Main.lean) (`titanskies_sentinel2`) decides the same claim in scaled integers via `SCL1` lines built by [`ingest/sentinel2/lean.py`](../ingest/sentinel2/lean.py); a missing binary is an error, never a silent skip.

## Provenance Gate

A verified contradiction requires supplier lineage under the Landsat gate's accepted keys. CDSE STAC assets publish a `file:checksum` per asset, but those values do not reproduce as md5/sha1/sha256/sha512 digests of the downloaded bytes (checked December 2026 on pre-flight files), so the audit verifies them against local SHA-256 and passes provenance only on a match — which never occurred (0/340 tiles). Real-audit contradictions would therefore be reported UNKNOWN with the gate named (the SMT-LIB still encodes them) and the arithmetic gap recorded as a diagnostic; no verified UNSAT can be issued until a checksum form that reproduces is available. No gated contradictions remained under the final envelope.

## Real-Data Audits (December 2026)

[`scripts/audit_sentinel2.py`](../scripts/audit_sentinel2.py) downloads the SCL band and `MTD_TL.xml` per tile from CDSE S3 (`s3://eodata/…`, SigV4 with operator S3 keys from the environment) and decides each tile with the Python/Z3 checker and independently with Lean.

- **Discovery frame (2026-01…2026-10, 340 tiles, baselines 05.11/05.12/05.13).** Under the initial one-ulp envelope: 334 SAT, 5 provenance-gated UNKNOWN (gaps 0.93–1.11e-5 points, all adjudicated float32-division rounding), 1 UNKNOWN (all-no-data tile), 0 failures. Under the final two-ulp envelope on the same cached tiles: **339 SAT, 1 UNKNOWN (the empty tile), 0 failures, 0 Lean disagreements**; maximum absolute gap 1.11e-5 points, median 1.6e-6.
- **Withheld confirmation frame (2025-01…2025-10, 340 tiles, baseline 05.11)**, run only after the two-ulp envelope was frozen: **340/340 SAT, 0 UNKNOWN, 0 failures, 0 Lean disagreements.**

Zero verified contradictions were found on either frame. Promotion rests on the gate's zero-yield clause: SCL percentages are the tile package's headline quality metadata, routinely consumed for scene filtering and QA triage, so establishing that the delivered metadata matches the delivered SCL band (within the provider's own float32 printing envelope) on 679 tiles across two baselines and two years has distinct assurance value, and the checker now stands guard for future tiles. Sealed records use kind `sentinel2-evidence` via [`build_evidence`](../ingest/sentinel2/evidence.py).

Copernicus Sentinel data is free and open with attribution ("Copernicus Sentinel data [Year]"), which permits evidence records.

## Limitations

- **No ground truth.** Consistency says the metadata percentages and the SCL band can describe the same pixels with the pinned denominator.
- **Element mapping pinned, baseline external.** Class element names are pinned on real files; the processing baseline comes from CDSE STAC metadata, not from the tile XML.
- **Provenance gate closed in practice.** Until a reproducing supplier checksum form exists, contradictions surface as gated UNKNOWNs with diagnostic gaps (the Landsat precedent).
- **UNKNOWN is first-class.** Missing baseline, missing class percentages, empty valid population, solver timeout/error, and gated contradictions are reported as themselves, never coerced.
