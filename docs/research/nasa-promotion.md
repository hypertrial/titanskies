# NASA Promotion: Audit and Claim Specs

Status: Phase 0 audit for promoting IMERG, VIIRS fire, and Landsat from the local
eight-product pilot to public-grade verification. TEMPO is a future candidate
only (see the archived `hypertrial/titanskies-pipeline` warehouse); no other
NASA product is in scope.

Tier 1 follow-on pass (19 December 2026, five workstreams in one PR, each
gated as below): GOES-19 RRQPE counts+maximum promoted under contract v2
after a pre-registered withheld audit passed 320/320 SAT with 0 Lean
disagreements (moments/minimum diagnostic-only: provider definition change
mid-archive, minimum excludes exact-zero floats); Landsat CLOUD_COVER
verdict retired to diagnostic under contract v2 (480-scene audit measured a
quantity mismatch — CFMask full-scene percentage vs QA clear-bit fraction,
median gap 3.08pp — with no guide-derived allowance; QA_RADSAT remains the
sole verdict claim); IMERG daily claim widened under contract v2 by a
derived sequential-float32 accumulation-error bound (all 14,184 discovery
v1-UNSAT cells and all 4,579 withheld v1-UNSAT cells on 2025-03-15/2025-05-15
collapse to SAT, 0 survivors; monthly claim unchanged); supplier
provenance solved for Landsat (Planetary Computer Azure `Content-MD5`,
12/12 real assets) and Sentinel-2 (CDSE multihash-suffix SHA3-256 and S3
single-part ETag MD5, 6/6 real assets), so both provenance gates are now
satisfiable on verified matches only.

Tier 1 promotion pass (December 2026, sequential, each product gated by a
hard real-data audit before any public-grade claim): Landsat QA_RADSAT
reserved-bit claim promoted (480/480 SAT); GOES-19 GLM hierarchy claim
promoted (350/350 SAT, Lean-agreeing; `docs/GLM_VERIFICATION.md`). GOES-19
RRQPE failed its gate — the provider changed the moments subset definition
mid-archive and the minimum excludes exact-zero floats; counts and maximum
passed 352/352 but are not promoted post-hoc, so RRQPE is research-only
(`docs/RRQPE_VERIFICATION.md`). Sentinel-2 SCL was promoted in the same
pass after CDSE S3 keys were supplied: 339/340 SAT on the discovery frame
(1 empty tile UNKNOWN) and 340/340 SAT on a withheld 2025 frame under a
two-float32-ulp envelope (`docs/SENTINEL2_VERIFICATION.md`). Release-kit note from
that pass: every `scripts/verify_release.sh` node passed except
`containers`, which could not run because no Docker daemon was available
in the working environment (`/var/run/docker.sock` absent; recorded in
`artifacts/verify-logs/release/containers.log`) — unrelated to these
changes and to be re-run where Docker is available.

## Pilot-1 audit (this machine, 2026-12-18)

- The pilot-1 data volume is **not present** on this machine: neither
  `.cache/research/pilot-1/` in this checkout nor the external research volume
  (`/Volumes/Research/TitanSkies` in the pilot docs) exists here. No retained
  IMERG, VIIRS, or Landsat inputs, inventories, or receipts are available to
  reprocess.
- What promotion can reuse today is the committed pilot code
  ([`research/pilot/`](../../research/pilot): catalog, transfer, dual readers,
  sampling, findings) and the frozen study design in
  [`EIGHT_PRODUCT_PILOT.md`](EIGHT_PRODUCT_PILOT.md). New acquisition requires
  the existing budgets and a frozen plan amendment: 40 GiB pilot retention,
  48 GiB initial / 60 GiB total transfer caps, 40 GiB free-reserve rule.
- Build order is therefore synthetic-first, matching the pilot validation
  pattern: checkers, Z3 encodings, Lean modes, sealed evidence, and tests all
  run on synthetic inputs with no NASA or USGS account. Real-input runs stay
  possible later with environment-only tokens.
- Source registry is already complete and needs no new hosts:
  [`research/pilot/transfer.py`](../../research/pilot/transfer.py) registers
  `cmr.earthdata.nasa.gov` and `landsatlook.usgs.gov` as public hosts, and the
  LAADS, LPDAAC, GES DISC, and OPeNDAP Earthdata hosts plus USGS hosts as
  token hosts. `EARTHDATA_TOKEN` and `USGS_TOKEN` live in the environment
  only; auth redirects stay blocked; a failed access check pauses that
  product stage.

## Promotion standard

A product is public-grade only when all of these hold (the GOES fire pattern):

1. One claim spec naming the published statistic, the pixels it must agree
   with, and every rounding, clipping, or calibration allowance.
2. Exact arithmetic on the claim (scaled integers or `Fraction`); the pilot's
   2^-20 float diagnostics do not carry over.
3. An independent Z3 encoding that re-solves contradictions and exports
   standalone SMT-LIB for replay.
4. An executable Lean checker deciding the same concrete claim; a missing
   binary fails, never skips.
5. Sealed evidence records: source SHA-256, contract content hash, contract
   and rule-set versions, validator git revision.
6. Synthetic offline replay under `make verify`, with no account and no
   private study data.
7. A frozen protocol (contract JSON plus content hash) whose discovery and
   confirmation populations are named before outcomes are inspected.

## Landsat (USGS Collection 2)

- **Statistic:** `CLOUD_COVER` percentage in the MTL metadata.
- **Pixels:** `QA_PIXEL` band counts in the same scene — clear bits and the
  saturation bit — over usable pixels, with no resampling and grid identity
  preserved between L1 and L2 products.
- **Claim:** the fraction of usable pixels with the clear bit set agrees with
  the metadata cloud cover inside the rounding allowance the contract states
  (percentage points, closed interval). Saturation-flag logic is checked
  against the QA band bits directly.
- **Provenance gate:** a verified contradiction requires supplier lineage —
  a LandsatLook/STAC checksum or supplier digest. A locally computed hash
  establishes future identity only and precludes a verified contradiction
  (pilot rule, kept). The Collection 2 QA guide version the bit definitions
  depend on is pinned in the contract.
- **Not claimed:** cloud-cover accuracy against the ground. Agreement is
  internal to the scene package.

## VIIRS fire (NOAA/NASA C2 375 m active fire)

- **Statistics:** fire-mask class counts and FRP minimum, maximum, and mean
  as published in the granule.
- **Pixels:** `fire_mask` classes (day/night, confidence classes kept as
  separate populations) and per-record FRP values, with `FP_line` /
  `FP_sample` record-index integrity checked against the mask.
- **Claim:** class counts and FRP statistics agree with the mask pixels
  inside the rounding allowances the contract states — the GOES fire Layer B
  claim on a polar-orbiting sensor. Alternative record-index interpretations
  stay exploratory until the archived User Guide version is verified and
  pinned in the contract.
- **Overlap is not evidence:** matched GOES/VIIRS differences stay a
  sensitivity diagnostic. Footprint, obscuration, and retrieval differences
  cannot establish a defect in either product.
- **Not claimed:** fire occurrence, missed detections, or sensor defect.

## IMERG (NASA GPM Final Run V07)

- **Daily claim:** daily accumulation fields against the sum of the 48
  half-hourly `precipitationCal` values for the same day and grid —
  exact after scaled-integer encoding of the float32 rates. Missing or
  nonfinite half-hours make the day unavailable, never zero.
- **Monthly claim (interval only):** monthly accumulations are
  gauge-calibration adjusted, so the claim is feasibility inside the
  documented calibration ratio bounds (0.2 to 3), never exact equality.
  The contract states this the way the fire contract states its aggregate
  relaxation.
- **Population discipline:** embedded CF times must fall inside the named
  granule intervals; negative and nonfinite values are excluded and counted,
  not silently dropped.
- **Not claimed:** rainfall accuracy. Agreement is between the provider's
  own granules under the stated allowances.

## Non-goals

- No new catalog (MODIS, PACE, NISAR, SWOT), no TEMPO checker in this pass.
- No bulk re-acquisition; inventoried pilot inputs are reused when present.
- No hosted-CI changes; local `make verify` is the gate.
- No dashboard section for a product before its promotion checklist passes.
