# Findings Impact Investigation — Frozen Protocol (Phase 0)

Date frozen: 2026-12-19. Plan: Findings Impact Investigation (#2, #3, #6, #8), investigation-only.

## Premises (settled by prior lanes; not re-litigated, impact-graded here)

- **#2 FDCF zero minima:** full-disk fire minima flip nonzero → 0.0 at DO.15
  2025-05-21 (scout pair: 400.76 K / 1356.1 m² / 14.22 MW → all 0.0 with
  117+ pixels; `artifacts/next-frontiers/evidence/goes-l2plus/CENSUS.md`).
  FDCC sibling already graded: operational negligible observed, scientific
  low latent, archival low–moderate, no consumer found.
- **#3 FDCC outlier counts:** area outlier == stored area count in 185/185
  full files + 3,300/3,300 scalar scans (documented [4000,4×10⁶] falsified;
  km²-bug fits 172/172 count-consistent, mechanism undecidable);
  temperature outlier ≡ 0 (documented [600,1200] falsified 134/175;
  feasible lo≤400.11 K, hi≥2695.47 K only); power outlier == PUG
  [75,50000] count 175/175. Settling evidence:
  `artifacts/next-frontiers-investigation/evidence/within/REPORT.md`.
- **#6 RRQPE total_rain_volume:** numeric pre-DO.15 (uncapped DQF0∧rate>1
  sum, ≤5.0e-5), −999 fill 2025-05-21→2026-07-09, NaN after (flip pinpointed
  2026-07-09 14:40–17:00Z). Consumer status unknown — the open flag.
- **#8 GLM event_time_offset:** exact [0,20] subset falsified (pooled
  154,692 events: min −2.249 s, 2.7–7.6% negative; packing bound [−5,20]
  exact); monotonicity also falsified (Lane A). Provenance of [0,20] unknown.

## Census protocol (all lanes)

- Exact variable names per finding (below). Surfaces: code search (GitHub
  exact-name — declare auth limits honestly; grep.app/Sourcegraph as
  available with failures logged), direct ecosystem inspection (Satpy YAMLs,
  AWIPS goesr configs fetched raw, goes2go, METplus), catalogs (Earth
  Engine, Planetary Computer, Source.coop, NCEI/CLASS, THREDDS), literature
  (web/scholarly), operational systems (AWIPS displays, NWS/NCEI chains,
  assimilation systems where documented).
- Every hit classified: operational-code / catalog-copy / literature-use /
  pixel-only / dead-demo / plausible-only. Grades FINDINGS-style:
  operational, scientific-literature, archival — each split
  demonstrated-observed vs latent-plausible. Absence claims must carry
  census scope (surfaces + dates + limits).
- Mechanism adjudication where the grade hinges on it (#3 definitions,
  #8 [0,20] provenance, #6 fill documentation), with deciding-evidence
  named if undecidable.

## Exact names

- #2: `minimum_fire_temperature`, `minimum_fire_area`,
  `minimum_fire_radiative_power` on `ABI-L2-FDCF` files (+ FDCC for contrast)
- #3: `fire_temperature_outlier_pixel_count`,
  `fire_area_outlier_pixel_count`, `fire_radiative_power_outlier_pixel_count`
- #6: `total_rain_volume`, `accounted_rainfall_rate`, `accounted_rainfall_rate_bounds`
- #8: `event_time_offset` (+ GLM flash/group time & energy fields for filter practices)

## Write scopes and budgets

- Bundle only: `artifacts/findings-impact/evidence/{fdcf,outlier,volume,glm,verifier}/`.
  Production read-only. Local caches first (`.cache/rrqpe-audit/files/`,
  `.cache/glm-audit/`, prior bundles); downloads ≤40 MB/lane, spot checks only.
- Lanes: 4 parallel Ember (`muse-ember-1.1-high`, generalPurpose) + reserved verifier.
