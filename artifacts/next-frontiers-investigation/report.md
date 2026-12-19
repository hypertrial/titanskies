# Next Frontiers Full Investigation — Synthesis

**Scope honored.** Investigation-only (user-confirmed): audits, exact claim
designs, and a ranked implementation register. No production code, contract,
Lean, or tracked documentation was modified. Protocol:
[`protocol.md`](protocol.md). Credential gate at freeze: Earthdata/CDSE tokens
absent — MODIS/SLSTR download-dependent work therefore ends in recorded
deferrals with reopening tests, as designed.

Four parallel Ember lanes produced the evidence below (full registers in each
lane REPORT.md): Lane A within-product
(`evidence/within/REPORT.md`, claims A1–E4), Lane B GOES L2+
(`evidence/goes/REPORT.md`), Lane C international
(`evidence/intl/REPORT.md` + `claim-register.json`), Lane D cross-file
(`evidence/crossfile/REPORT.md`, claims D1–D11 + `mod14_design.md`).

## Executive verdicts

1. **The DO.15 casualty map is now nearly complete for GOES L2+ scalars.**
   Confirmed casualties: FDCC minima, FDCF minima (identical flip — scout-proven
   in `artifacts/next-frontiers/evidence/goes-l2plus/CENSUS.md` §FDCF pair
   400.76/1356.1/14.22 -> 0.0, corroborated by 2026 samples in the FDCC
   investigation external-sats bundle; Lane B did not independently pair FDCF),
   RRQPE moments + `total_rain_volume`. Clean on all tested
   claims (12 files/product + DO.15 boundary pairs): ACM, ACH family, TPW,
   DSI/LAP/LVMP/LVTP. Indeterminate: SST (header-only pair, writer touched),
   TPW semantics (candidate populations coincide). One pair per product
   cannot prove absence — the changepoint pipeline (Lane D) is the remedy.
2. **Three new certain falsifications in already-carried products**, all
   pre-DO.15 (not writer casualties): FDCC area outlier count equals the
   area count in 185/185 files and 3,300/3,300 scalar scans (documented
   [4000, 4×10⁶] m² range falsified; km²-vs-m² units bug fits 172/172 but is
   indistinguishable from a literal count-equality defect because decoded
   areas never fall below 4,000 m², attaining exactly 4000.0); FDCC temperature outlier ≡ 0 despite
   sub‑600 K pixels (documented [600,1200] falsified in 134/175
   count-consistent files, 41/175 match; stored ≡0 in 185/185 full and
   3300/3300 scalar files; feasible limits
   only bounded lo ≤400.11 K, hi ≥2695.47 K; no discriminator in 3,300
   files); ACH `cloud_pixels` is not an in-file count for ACHA2KM/ACHP2KM
   (0/12) or ACHT (0/4).
3. **Supported-and-ready claims found:** FDCC population std (interval-box,
   incl. DN‑0 clipping for area; UNKNOWN guards for n≤1 and count-mismatch
   sentinel files); FDCC power outlier vs PUG [75,50000] (175/175);
   `fires_detected` DQF0 population (171/172, ambiguity resolved by an
   in-sample DQF‑255 discriminator); `percent_*` attributes are *fractions*
   exact under pinned denominators (ACH/LAP at 0 ulp32: produced/non-fill and
   total grid points respectively; FDCC over the *internal* produced count
   3,702,838 on the standard grid — encoded produced count can differ, with
   UNKNOWN guards and a pre-DO.15 ±½·1e-7 grid tolerance); RRQPE
   `total_rain_volume` uncapped rate>1 sum (20/20, ≤5.0e-5) with a second
   sub-era pinpointed to **2026‑07‑09 14:40–17:00Z** (−999 → NaN flip;
   `spatial_resolution` does not mark it); GLM energy/time envelopes
   (50,742/50,742 groups, unsigned packed view required — production reader
   implication registered by both Lane A and Lane D);
   Himawari CMSK counts/clear-% (11/11, denominators pinned, range-read
   reader proven at 12.7–23.3 MB/file vs 227.9–366.7 MB objects); Landsat 9
   reserved-bits claim port-ready (4/4 SAT under the verbatim promoted
   claim, supplier Content-MD5 provenance).
4. **Falsified candidate claims (do not promote):** FDCC sample-std;
   GLM `event_time_offset` ∈ [0,20] subset (pooled 154,692 events: min
   −2.249 s, 2.7–7.6% negative; packing bound [−5,20] is exact) and its
   monotonicity; RRQPE volume capped/positive/any-DQF variants; ACHT TEMP
   minimum below the 180 K packing clip; DQF1–5 percent attrs in M4 FDCC.
5. **Changepoint pipeline validated:** Lane D's listing+fingerprint+
   dual-semantics oracle rediscovers both DO.15 flips unaided and exactly
   (FDCC 17:26:17.3Z → 17:56:17.3Z; RRQPE 17:30:20.5Z → 17:50:20.5Z),
   two-signal PASS both. This converts DO.15 hunting from investigation to
   instrument. Archive-level statements remain sample-bounded conjunctions
   of per-file records (no archive-level Lean claim, by design).
6. **Metadata conformance:** FDCC power widening reproduced header-only
   (2019‑07‑25→29 vs PUG [75,50000] in both v2.5/v3.0); new find — 2019
   Temp/Area pixel `valid_range` int16 [0,−6] overflow (65530 wrapped,
   fixed by 2021); RRQPE attributes match PUG in both eras while its
   `cell_methods` "where rain" is falsified post-DO.15; ACM headers
   identical across eras. Time/gap: FDCC timestamps exact 0.0 s (8/8,
   2019→2026), sensing-time only interval-exact (+0.009…+0.080 s);
   DO.15-day FDCC gap is exactly {17:31–17:51} (283/288); revision census
   expanded: 0 duplicate sensing-starts (9 inventories), 573 longitudinal
   ETags unchanged.
7. **Deferred (credential/access), with reopening tests recorded:**
   MODIS MOD14/MOD35 (designs complete in `evidence/intl/modis/DESIGN.md`;
   CMR metadata verified, LPCLOUD checksum absent → S3-ETag-at-fetch plan;
   one MOD35 denominator anomaly left as a pin), SLSTR (summary existence
   unverified; CDSE token pre-flight specified), MTG FCI / GK2A AMI /
   FY-4 AGRI (portals reachable, no anonymous scalars obtained).

## Ranked implementation register (for a follow-up implementation plan)

Each entry: claim readiness and first implementation step. Effort classes
from lane reports.

1. **FDCF fire contract extension** — scout-proven casualty (see verdict 1;
   Lane B evidence/goes/ contains no FDCF pair), FDCC-identical
   claims; port decoder/checker/Lean by scene generalization. Effort S.
2. **FDCC power outlier (PUG [75,50000])** — supported 175/175, exact-int
   claim with straddle band; bundle with #3/#4 adjudication work. Effort S.
3. **FDCC area + temperature outlier falsification claims** — documented
   ranges falsified certainly, but promotion needs adjudication first
   (definition-mismatch vs provider defect), following the RRQPE v1→v2
   precedent: either a diagnostic-only scoped claim or an NOAA parm-limit
   confirmation. Do not promote as verdicts until adjudicated. Effort S
   (claim) + adjudication risk.
4. **FDCC std_deviation_\*** — population std supported under interval-box
   area formulation + float32-accumulation term for power + UNKNOWN guards
   (n≤1, count-mismatch). Effort M (Lean scaled-int variance format).
5. **RRQPE total_rain_volume numeric-era claim + era-fill claim** —
   supported 20/20 pre-DO.15; post-era fill/NaN exact-decidable as era
   marker. Effort S–M.
6. **ACM counts/percents** — exact 12/12 under pinned denominators;
   new product checker following rrqpe template. Effort M.
7. **ACH family envelope stats** — supported with carved-out exceptions
   (`cloud_pixels` falsified for 2KM variants — separate adjudication;
   ACHT TEMP floor). One reader, five prefixes. Effort M.
8. **Himawari CMSK** — supported 11/11; needs range-read production reader
   + multipart-ETag provenance decision (single-part MD5 only from 2025‑06).
   Effort M–L (I/O engineering, not claim risk).
9. **GLM energies + flash/group times** — envelope claims supported;
   prerequisite: unsigned packed-field reading in production reader
   (currently ID-only) — register as reader correction within the
   implementation plan, with differential tests. Effort M.
10. **Landsat 9 port** — claim already promoted for Landsat 8; 4/4 SAT.
    Effort S (contract/data-source registration).
11. **TPW/LAP + remaining GOES families** — clean on tested claims;
    implement per Lane B priorities (AOD/ADP/LST/DMW/FSC/ACTP next).
    Effort M each, shared reader.
12. **Standing instruments (diagnostic, never verdict):** changepoint
    pipeline over enrolled products; metadata-vs-PUG header audits per
    era; ETag longitudinal watch. Effort M to productize, S to run.

Deferred pending credentials: MODIS MOD14/MOD35 (+ MOD14→MOD14A1 pair),
SLSTR (pending summary-existence pre-flight), MTG/GK2A/FY-4 (pending
access). Reopening tests are written in `evidence/intl/modis/DESIGN.md` and `evidence/intl/slstr/DESIGN.md`.

## DO.15 casualty map (updated)

| Product | Writer fingerprint flip | Scalar casualty | Evidence |
|---|---|---|---|
| FDCC (M6 CONUS) | yes (`2km`→`2.0km`) | minima → 0.0 (known) | prior investigation |
| FDCF (full disk) | yes | minima → 0.0 (scout pair: 400.76/1356.1/14.22 → 0.0) | `artifacts/next-frontiers/evidence/goes-l2plus/CENSUS.md` FDCF §; 2026 samples in FDCC-investigation external-sats bundle |
| RRQPEF | yes | moments redefined; volume → −999 | prior investigation + Lane A |
| ACM / ACH family / TPW | dyn-null collapse; sr already 2.0km (ACM) | none on tested claims (12 files/product) | Lane B deep audits |
| DSI/LAP/LVMP/LVTP | yes | none (semantics stable all-good) | Lane B + Lane D diagnostics |
| SST | yes | indeterminate (header-only pair) | Lane B §boundary, Lane D deferred |
| CMIP/MCMIP/RadC | no (writer untouched; site WCDAS→RBU only) | none suspected; pct attrs exact 5/5 | Lane B census |

## Deviations and limits (declared by lanes, carried into synthesis)

- Lane B budget: data bytes 59.20 MB ≤60 MB cap on that meter; listing XML
  18.13 MB separate (all-network 77.33 MB) — ledger in `evidence/goes/data/`.
- Lane C budget: Himawari exact-count sampling inherently exceeds a literal
  60 MB network cap (~206 MB range-read for 11 files = ~6% of object bytes;
  zero full downloads). Recorded, not hidden.
- Lane B limits: phase-1 decoder bug effects on ACM/LV pixel tests, ACHT
  n=4 reread, empty doy-090 stratum — see its REPORT §6. Lane D diagnostics
  on DSI/TPW/SST ran in-lane (Lane B dir empty at D start) and are labelled
  research-only; SST verdict deferred.
- Lane A: temperature-outlier mechanism undecidable from files (feasible
  bounds only); area mechanism (units bug vs literal count) undecidable
  because decoded areas never approach either candidate threshold closely
  enough to separate them. GLM pre-2026 era untested (scales constant over
  350 local 2026 files).
- Lane C: MODIS/SLSTR/MTG/GK2A/FY-4 verdicts are metadata-level only;
  Himawari-9 AWS archive starts 2023‑08 (continuity gap vs Himawari‑8
  recorded, not bridged).
- One-pair DO.15 verdicts are sample-bounded everywhere; the changepoint
  pipeline is the standing remedy before any "clean forever" reading.

## Corrections implied for tracked docs (not edited here)

- `docs/RRQPE_VERIFICATION.md`: transition is 2025‑05‑21 ~17:40Z (DO.15),
  not "June mixed"; empirical era markers exist (§2 of rrqpe report);
  minimum does not follow the switch cleanly; add `total_rain_volume`
  sub-era (numeric → −999 at DO.15 → NaN at 2026‑07‑09).
- `docs/FIRE_VERIFICATION.md`: add FDCF to the DO.15 casualty scope;
  outlier-count definitions for area/temperature are falsified as
  documented (adjudication pending); std is population std.
- `docs/FINDINGS.md`: RRQPE row date/"mixed" wording and GOES row's
  best-guess cause can now cite the DO.15 deployment evidence in both
  investigation bundles.

## Reproduction

```sh
# Lane A headline reruns
scripts/run_python.sh artifacts/next-frontiers-investigation/evidence/within/<script>.py  # see evidence/within/REPORT.md
# Lane D pipeline regression (FDCC + RRQPE boundary rediscovery)
scripts/run_python.sh artifacts/next-frontiers-investigation/evidence/crossfile/changepoint_pipeline.py --help
# Lane B/C evidence indexes
cat artifacts/next-frontiers-investigation/evidence/goes/REPORT.md
cat artifacts/next-frontiers-investigation/evidence/intl/REPORT.md
cat artifacts/next-frontiers-investigation/evidence/crossfile/REPORT.md
```

Consistency is not ground truth; nothing here speaks to real-world rainfall,
cloud, or fire occurrence.

## Verification

Adversarial Ember verifier (`evidence/verifier/verdict.md`): overall FAIL
as first written — Lane A execution items PASS (independent FDCC std/outlier
and RRQPE volume recomputation), Lane D FDCC bracket PASS on retained hashed
bytes (RRQPE pair trace-only: bytes not retained in bundle), Himawari/Landsat 9
traces PASS, clean tree PASS. Synthesis corrections applied from its findings:
FDCF citation repointed to the scout bundle (Lane B contains no FDCF pair),
temperature-outlier denominator corrected to 134/175 falsified, decoded-area
≥4000.0 wording, FDCC percent denominator/tolerance qualifier, Himawari object
range 227.9–366.7 MB. No headline verdict changed.
