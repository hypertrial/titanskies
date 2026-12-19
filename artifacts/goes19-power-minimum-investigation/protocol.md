# GOES-19 Power-Minimum Investigation — Frozen Protocol (Phase 0)

Date frozen: 2026-12-19. Plan: GOES-19 Power Minimum Investigation (report-only).
Any deviation after this point is logged in `deviations` section of `report.md` with reason.

## Endpoint and scope

- Deliverable: root-cause report + machine-readable evidence bundle only.
- Non-deliverables: no change to `shared/fire-contract-v1.json`, `ingest/fire/`,
  dashboard copy, or `docs/FIRE_VERIFICATION.md`; no NOAA outreach sent.
- Evidence base (user-selected): fresh full re-download of May 2026 week and
  Sep-Nov 2026 window. Pre-existing sibling archive
  `../titanskies-data/goes19/` (13 weekly reports, 26,125 files, ~13 GB) is used
  (a) as integrity comparator (per-file SHA-256 vs fresh downloads) and
  (b) for raw-file forensics while fresh backfills run, with every forensic file
  re-verified by hash against its fresh counterpart or the sibling report row.

## Artifact locations

- Investigation bundle: `artifacts/goes19-power-minimum-investigation/`
  (this protocol, scripts, JSON/CSV evidence, final `report.md`).
- Fresh caches (gitignored): `.cache/fire/may-2026/` and
  `.cache/fire/sepnov-fresh/week-??/`, each with `report.json` + `backfill.jsonl`.
- No production code under `ingest/fire/` or `scripts/` is modified.

## Frozen definitions

- `comparable` (published): verification in (SAT, UNSAT) AND recomputedMinimum
  present AND reportedMinimum present (per `scripts/count_power_minima.py:49-58`).
- `nonempty_both` (verification-free, primary for this investigation):
  recomputedMinimum present AND reportedMinimum present, regardless of solver verdict.
- `empty`: recomputedMinimum is None (no eligible present pixels under contract).
- Rates are reported over `nonempty_both`, over covered slots, and with
  worst-case bounds treating every missing slot as a counterexample.
- Exact fractions only (`Fraction(str)`), mirroring existing counting scripts.

## Hypotheses and pre-registered falsifiers

- H1 producer placeholder: NOAA min accumulators 0-initialized/never updated (all quantities).
- H2 metadata exposure: power summary valid_range widened to 0-200000 MW (PUG 75-50000),
  placeholder survives CF screening only for power.
- H3 wrong/min-specific population (incl. zero-default broader buffer, adjacent-clear).
- H4 our decoder/scaling/eligibility defect (incl. unparsed cell_methods, unscaled summaries).
- H5 counting/selection artifact (SAT/UNSAT gate).
- H6 era/satellite/mode-specific regression.
- H7 documented 0-as-sentinel semantics.

Falsifiers (checked and reported either way): any nonempty scan anywhere with
reported power min nonzero == a recomputed population min (kills H1 universality);
any alt population coherently matching min+mean+max+count in >=90% of sampled
files while P0 fails (promotes H3); any cross-reader disagreement or summary
scaling in real metadata (reopens H4); verbatim cell_methods tokens differing
from contract (reopens H3/H4); real power-min valid_range excluding 0 (our
treatment wrong, not strict); material exact-reduction without-min UNSAT
(reopens generic breakage); sharp processor/satellite onset with clean controls (H6).

## Strata and thresholds (Phase 3 sample, ~35 full-grid files)

S0 pinned regression singleton (1); S1 singleton reported-count=1 (6, day/night);
S2 n=2-10 (8); S3 large-n >=500 (4); S4 empty count=0 (4);
S5 smallest recomputed minima (3); S6 saturated/boundary present (4);
S7 M4 vs matched M6 (3+3). Plus synthetic controls (true-0 singleton, {0,50}).
Population table P0 ours, P1 fire-masks DQF0, P2 DQF-any, P3 +saturated,
P4 whole-grid valid-present, P5 whole-grid incl. fill-as-0.
Acceptance: H1 supported iff reported power min == 0.0 in >=95% nonempty sampled
files AND no population P0-P5 has min 0 while mean/max/count match P0 in >=95%.
Three independent readers must agree exactly (production decoder, h5py raw,
fresh netCDF4 raw). `ncdump` unavailable locally — recorded limitation.

## Lane assignments (Ember, model muse-ember-1.1-high, read-only vs shared artifacts)

- Code/decoder lane: H4 audit incl. cell_methods + summary-scaling caveats.
- NOAA-semantics lane: PUG v3.0 verbatim power rows, ATBD, Read-Mes, H7.
- Data-forensics lane: inventory, scalar pre-pass, stratified capture, 3 readers.
- Statistics lane: verification-free recount, Queries A-G, invariant provenance.
- Verifier lane (Phase 6): independent rerun of recount + sample captures from
  fresh caches; traceability of every report number; no-production-change check.

## Sequencing and gates

Acquisition (regression -> May -> Sep-Nov weekly, resumable) -> integrity gate ->
recount -> forensics -> corpus invariants -> external/era -> adversarial
verification -> report. Gates: zero failed fresh rows; duplicate-slot audit clean;
reader disagreement pauses and reopens H4; sample-first before corpus solver runs.
