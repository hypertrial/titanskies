# Next Frontiers Full Investigation — Frozen Protocol (Phase 0)

Date frozen: 2026-12-19. Plan: Next Frontiers Full Investigation (investigation-only).

## Endpoint and scope (user-confirmed)

- Deliverable: evidence + exact claim designs + ranked implementation register
  in this bundle (`artifacts/next-frontiers-investigation/`). No production
  checker/contract/Lean/dashboard changes; tracked docs not edited
  (corrections are listed as recommendations in the synthesis report).
- All four lanes at full depth. Scout evidence in
  `artifacts/next-frontiers/evidence/{within-product,goes-l2plus,international,cross-file}/`
  is pilot data: confirmatory samples are drawn fresh or overlap is declared
  per file/key.

## Credential gate (checked 2026-12-19, presence only, no values read)

- `EARTHDATA_TOKEN`: absent. `CDSE_TOKEN` / `CDSE_PASSWORD`: absent.
- Consequence for Lane C: MODIS granule downloads and SLSTR `.SEN3`
  downloads are **deferred-credential** deliverables (CMR/OData metadata
  verification + claim designs + exact reopening tests). Himawari (anonymous
  S3) and Landsat 9 (anonymous Planetary Computer) proceed unconditionally.
- No credential values may be printed, logged, or written into the bundle.

## Artifact locations and write scopes

- Bundle root: `artifacts/next-frontiers-investigation/`
  (`protocol.md`, lane scripts, `evidence/{within,goes,intl,crossfile,verifier}/`,
  final `report.md`).
- Each lane writes ONLY its own evidence subdir. Production code under
  `ingest/`, `scripts/`, `shared/`, `lean/`, `docs/` is read-only.
- Download budgets: ≤60 MB full-file downloads per lane; Himawari via HDF5
  range-reads prioritized (350 MB objects). Boundary bisections stop at
  first sharp flip + one confirming pair per side.

## Claim register template (per candidate claim)

`id | product | population (verbatim cell_methods) | claim statement |
decidability class (exact-int / envelope / diagnostic-only / undecidable) |
tolerance model + derivation | Lean/SMT format sketch | sample frame
(eras, strata, n) | verdict (supported/falsified/undecidable/deferred) |
effect size if falsified | promotion prerequisites (withheld frame, gate)`

## Sampling frames (pre-registered)

- Era strata everywhere relevant: pre-DO.15 (≤2025-05-21 16:59Z G19 /
  17:00Z G18), boundary window (2025-05-21 ±7 d), current era (2026).
  Singleton/empty/degenerate strata explicit, never silently dropped.
- Lane A: FDCC systematic multi-era sample ≥100 files for outliers
  (fresh G19 downloads + existing caches declared), std sample ≥24 files
  with n>1 plus singleton/empty probes; RRQPE volume over all 672 local
  files + fresh boundary samples for the −999→NaN sub-era (2026 doy166→191
  gap); GLM energy/time envelope sample ≥3 files / ≥20k groups.
- Lane B: ACM/ACH/TPW-LAP era-stratified ≥12 files each incl. DO.15
  boundary pairs (last pre-17:01Z / first post-17:31Z G19 slots); census
  completion 1–3 files per remaining family; RRQPEF current-era listing
  recheck.
- Lane C: Himawari ≥10 files across years/transitions via range-reads;
  Landsat 9 ≥3 scenes anonymous; MODIS/SLSTR metadata-only (credential
  gate above); MTG/GK2A/FY-4 access attempts recorded verbatim.
- Lane D: pipeline regression must rediscover FDCC+RRQPE DO.15 flips
  unaided before any new-product diagnostics count as evidence;
  metadata-vs-PUG header audits era-pinned (PUG v2.5 vs v3.0 texts in
  `artifacts/goes19-power-minimum-investigation/evidence/external-docs/`);
  revision census expanded beyond scout's 3 days/1,159 objects.
- Lane assignments: four parallel Ember lanes (`muse-ember-1.1-high`,
  generalPurpose) + one reserved verifier lane for synthesis phase.
