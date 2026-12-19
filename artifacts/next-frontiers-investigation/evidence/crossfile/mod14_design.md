# MOD14 → MOD14A1 Aggregation Equation — Design Only (Lane D, Task 5)

Status: **deferred-credential design** (protocol credential gate: `EARTHDATA_TOKEN`
absent). No MODIS granules downloaded. Sources (web, 2026-12-19): MODIS Collection 6
Active Fire Product User's Guide (Giglio; LPDAAC/Earthdata copies), LAADS DAAC
product page + file spec for MOD14/MOD14A1, Giglio et al. 2016 (C6 algorithm paper).

## Exact claim statement (candidate, per tile-day)

For MODIS tile (H,V), calendar day d (UTC), let `L2(d)` be the set of MOD14 granules
whose pixels fall in the tile on day d, with per-pixel classes `c(p) ∈ {0..9}`
(Table: 0 not-processed/missing, 1 obsolete, 2 not-processed, 3 water non-fire,
4 cloud, 5 land non-fire, 6 unknown, 7/8/9 fire low/nominal/high confidence) and
fire-pixel table entries `(FP_lat, FP_lon, FP_power[MW], FP_sample, FP_confidence)`.
Let `cell(p)` be the 1-km sinusoidal cell `(i,j)` of pixel p under the PUG §5.2.6
forward mapping (R=6371007.181 m, T=1111950 m, w=926.62543305 m,
x=R·λ·cosφ, y=R·φ, H=⌊(x−xmin)/T⌋, i=⌊((ymax−y) mod T)/w⌋, j=⌊((x−xmin) mod T)/w⌋).

Then MOD14A1 day-plane d asserts, for every cell:

1. **FireMask(i,j,d) = max-composite** of `c(p)` over p ∈ L2(d) with cell(p)=(i,j),
   with the Collection-6 modification (PUG fn.3) that cloud-obscured water must not
   take precedence over cloud-free water.
2. **MaxFRP(i,j,d) = round(10 · max{FP_power(p) : c(p)∈{7,8,9}, cell(p)=(i,j)})**
   (int32, scale_factor 0.1 ⇒ ×0.1 → MW); fill where no fire pixel.
3. **sample(i,j,d) = FP_sample** of the attaining fire pixel (0 for non-fire cells).
4. **QA(i,j,d)** bits 0–1 = land/water/missing state, bit 2 = day(1)/night(0) of the
   attaining observation.
5. Tile metadata counts (FirePix/CloudPix/UnknownPix/MissingPix per day) equal the
   corresponding cell counts of the composed planes.

## Required fields

MOD14 (per granule): `fire mask` SDS; `algorithm QA` (land/water bits); fire-pixel
table SDSs `FP latitude`, `FP longitude` (float32 °), `FP power` (float32 MW),
`FP sample` (int16), `FP confidence` (uint8 %), `FP land`; granule
`time_coverage_start/end` (day assignment); RangeStartDate/EndDate.
MOD14A1 (per tile file): `FireMask` (8×1200×1200 uint8), `MaxFRP` (int32, ×0.1),
`QA` (uint8), `sample` (uint16, 0–1353), metadata counts + Horizontal/VerticalTileNumber.

## Decidability

- **MaxFRP given cell assignment: exact-int decidable** (max of float32 powers,
  ×10 rounded to int32 — rounding mode at .5 ties must be pinned by test).
- **Cell assignment `cell(p)`: envelope at boundaries.** The producer assigns
  pixels using internal geolocation; recomputation must use stored float32
  FP_lat/FP_lon. Pixels whose centres lie within float32-rounding distance of a
  cell edge can flip cell under recomputation — those cells are undecidable from
  the distributed files alone. Interior pixels are exact.
- **FireMask max-composite precedence: undecidable until the C6 water/cloud
  precedence rule is pinned exactly** (PUG states the modification qualitatively;
  the total order over classes 0–9 with the water exception must be extracted
  from the ATBD/file spec or inferred from a labelled tile-day — inference from
  one tile-day risks the fitted-tolerance trap; treat inferred order as a
  hypothesis to confirm on a second tile-day).
- **Completeness of L2(d):** decidable only relative to a CMR query inventory
  (all MOD14 granules intersecting tile-day); a missing granule silently changes
  maxima — the claim must be stated relative to the enumerated granule set.

## Reopening test (links Lane C)

When `EARTHDATA_TOKEN` is present: (1) pick one land tile-day with ≥1 fire
(e.g. h31v10-style active-fire tile); (2) CMR-query MOD14 granules overlapping
the tile that day, pin the inventory (granule IDs + SHA-256); (3) download the
single MOD14A1 file containing that day-plane; (4) recompute (1)–(5) under the
candidate precedence order; (5) report per-cell agreement stratified by
distance-to-cell-edge (interior vs boundary cells separately), MaxFRP exact
matches, and count-metadata agreement. Pass bar: 100% interior-cell agreement
on two independent tile-days; boundary cells reported as a rate, never fitted.
