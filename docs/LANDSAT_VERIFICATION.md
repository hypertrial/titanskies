# Landsat Verification: Guarantees, Model, and Limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions for the promoted Landsat product. It is the contract for interpreting every Landsat result.

**The single question.** Can the `CLOUD_COVER` percentage published in a Landsat Collection 2 scene's MTL metadata mathematically agree with the `QA_PIXEL` band in that same scene package? This checker is scoped to the versioned `landsat-qa-v1` interpretation in [`shared/landsat-contract-v1.json`](../shared/landsat-contract-v1.json). Agreement is internal to the scene package: it is not a claim about cloud-cover accuracy against the ground, and neither consistency nor a contradiction establishes anything about the sensor, the retrieval, or real-world cloudiness.

**Exact arithmetic.** The clear percentage is the exact rational `clear / usable * 100`. The reported percentage and the contract tolerance are exact `Fraction`s (the tolerance is stored in the contract as the string fraction `"1/2"`). No floating-point rounding decides a verdict. Z3 and the Lean checker independently decide the same concrete claim, and a missing Lean binary is an error, never a silent skip.

## The Model and the Claim

The `QA_PIXEL` bit definitions mirror the pilot diagnostics in `research/pilot/landsat.py`, pinned to the USGS Landsat Collection 2 `QA_PIXEL` guide as `landsat-qa-v1` version 1:

| Bit | Meaning | Role in this checker |
| --- | --- | --- |
| 0 | Fill | A pixel with bit 0 set is not usable; all other pixels are usable. |
| 1 | Dilated cloud | Counted, and part of the expected-clear condition below. |
| 3 | Cloud | Counted, and part of the expected-clear condition below. |
| 6 | Clear | A usable pixel with this bit set counts as clear. |

`count_qa` in [`ingest/landsat/checker.py`](../ingest/landsat/checker.py) reports, over usable pixels, the clear count, the dilated-cloud and cloud counts, and the clear-bit mismatch count (usable pixels whose clear bit disagrees with "cloud and dilated cloud both unset", the pilot's consistency condition). The mismatch count is a diagnostic: the cloud-cover claim itself is decided by the clear-bit fraction, exactly as published, so a mismatch does not move the percentage.

The claim is feasibility inside a closed interval. With `clear` clear pixels among `usable` usable pixels, the result is SAT exactly when

```text
100 - reported - tolerance <= clear / usable * 100 <= 100 - reported + tolerance,
```

where `reported` is the MTL `CLOUD_COVER` percentage — a cloud fraction, so the expected clear percentage is `100 - reported` — and `tolerance` is the contract allowance in percentage points (currently `1/2`). This is a TitanSkies-defined allowance, deliberately wider than the printing rounding of `CLOUD_COVER` (hundredths of a percent): the metadata percentage and the QA clear-bit fraction are related but not identical quantities, so rounding alone does not bound their difference. Touching either boundary is SAT; falling outside by more than the tolerance is a contradiction. Two cases have no percentage to decide and are UNKNOWN, never coerced: `usable == 0`, and no reported percentage supplied.

The Z3 encoding introduces one real variable, `clear_percent`, constrained to equal the exact computed percentage and to lie in the claimed interval; SAT means a value exists, which for this concrete encoding is exactly the interval test. The solver's SMT-LIB string is exported on every decided result (`smtlib` in [`ingest/landsat/checker.py`](../ingest/landsat/checker.py)) so the claim can be replayed standalone, the same way the fire verifier exports its queries.

The Lean checker in [`lean/LandsatMain.lean`](../lean/LandsatMain.lean) decides the same interval test in scaled integers. Its stdin line is `LANDSAT1 <usable> <clear> <reportedScaled> <tolScaled> <scale>`, where `reportedScaled` carries the scaled *expected clear* percentage (`100 - CLOUD_COVER`), built by [`ingest/landsat/lean.py`](../ingest/landsat/lean.py) with `scale` the common denominator of the expected clear percentage and tolerance, with `usable` folded in so the clear percentage is integral at that scale. It prints SAT exactly when `|clear * 100 * scale - reportedScaled * usable| <= tolScaled * usable`, UNSAT otherwise, and UNKNOWN when `usable` is 0. Malformed lines print `error`.

## The Provenance Gate and Other Limits

A verified contradiction requires supplier lineage. The provenance mapping passed to `check_cloud_cover` must carry a non-empty string under one of these accepted supplier checksum keys: `supplier_checksum`, `supplier_checksum_sha256`, `supplier_sha256`, `supplier_digest`, `supplierSha256`, `landsatlook_checksum`, or `stac_checksum`. Without one, an arithmetic contradiction is forced to UNKNOWN with the gate named in the result detail (the exported SMT-LIB still encodes the contradiction). A locally computed hash establishes future identity only: it is not supplier provenance, and a bare `sha256` or `checksum` key is deliberately not accepted because the caller must name supplier lineage explicitly. This is the pilot rule, kept.

Beyond the gate, the limits of this checker are:

- **No ground truth.** Consistency says the metadata and the band can describe the same pixels. It says nothing about whether the cloud cover is accurate against the ground.
- **Preconditions are not re-decided here.** The pilot's matched-scene lineage and grid-identity checks (same scene, same product lineage, identical CRS/transform/shape between L1 and L2 bands) remain preconditions for interpreting a verdict; `count_qa` counts the array it is given and the reader returns one band. No resampling is performed or assumed.
- **Saturation is a separate claim on a separate band.** Saturation flags live in the `QA_RADSAT` band, not in `QA_PIXEL`; see the QA_RADSAT section below. `count_qa` mirrors the pilot `QA_PIXEL` bits only.
- **UNKNOWN is a first-class outcome.** Solver timeout, solver error, and solver unknown are reported as themselves and never coerced to SAT or UNSAT, and a gated contradiction is UNKNOWN rather than UNSAT.
- **Interpretation is pinned.** If the USGS guide's bit definitions change, bump `landsat-qa-v1`; old evidence remains interpretable under its recorded interpretation and contract content hash.

## Radiometric Saturation QA (QA_RADSAT)

USGS LSDS-1619 v6 §6.1.2 and Table 6-4 pin the `QA_RADSAT` bits: bits 0–6 saturation in bands 1–7, bit 8 saturation in band 9, bit 11 terrain occlusion, and bits 7, 9, 10, 12–15 unused. Saturation is a sensor-capture (Level-1) phenomenon — DN 65535 or rollover to the low end of the valid range — and it does **not** survive into surface-reflectance DNs as a fixed value: in the December 2026 pre-flight scene `LC08_L2SP_043034_20250731_02_T1`, 54 pixels carry saturation flags while **zero** SR pixels sit at DN 65535 (band maxima 48k–61k). Counting SR DN == 65535 pixels therefore does not decide saturation, and that claim form was rejected in pre-flight rather than shipped.

The promoted Level-2-internal claim is the guide-pinned reserved-bit discipline: `check_radsat_reserved` in [`ingest/landsat/checker.py`](../ingest/landsat/checker.py) decides SAT exactly when every reserved bit is 0 on every pixel (empty band UNKNOWN; UNSAT provenance-gated like the cloud-cover claim). The Lean checker decides the same claim via `RADSAT1 <total> <reservedNonzero>` lines. `count_radsat` also reports the per-band saturation counts and terrain-occlusion count as record fields, not verdicts.

A second, matched-Level-1 claim is implemented (`check_saturation_against_l1`): every Level-1 DN == 65535 pixel must carry its band's saturation bit on the same grid. It is one-directional because rollover-form saturation has no numeric low-end bound in the guide. It is synthetic-tested but **not yet promoted on real data**: no anonymous mirror carries Landsat 8/9 Collection 2 Level-1 bands (Planetary Computer's `landsat-c2-l1` ends in 2013), so a real audit needs LP DAAC/USGS access first.

[`scripts/audit_landsat_radsat.py`](../scripts/audit_landsat_radsat.py) audited 480 stratified real scenes (same frame as the cloud-cover audit; QA_RADSAT band only): **480 SAT, 0 UNKNOWN, 0 failures**, and zero reserved-bit violations even before the provenance gate. The sample carries 531,392 saturation-flagged pixels across 294 scenes (terrain occlusion: 0 pixels; band 9 saturation: 0), so the bands exercised real saturation content while the reserved-bit claim held everywhere. This is a zero-yield assurance result: it establishes that the delivered bit packing honours the guide's reserved bits on real scenes, and finds no contradictions to adjudicate. Sealed records use kind `landsat-radsat-evidence` via `build_radsat_evidence`.

## Real-Data Audit (December 2026)

[`scripts/audit_landsat.py`](../scripts/audit_landsat.py) pulled a stratified sample of 480 real Collection 2 Level-2 scenes (four cloud-cover bands × eight calendar quarters, 2025–2026, CONUS bounding box) from the Microsoft Planetary Computer mirror with TIFF-validated downloads, and decided each scene with this checker. No scene failed to download or process. The outcome:

- **131 SAT, 349 UNKNOWN — and every UNKNOWN is a provenance-gated arithmetic disagreement** (the exported SMT-LIB re-solves to UNSAT; the gate blocks a verified contradiction, by design).
- By cloud-cover band, SAT counts are 53/120 (0–10%), 0/120 (10–40%), 0/120 (40–70%), and 78/120 (70–100%).
- The median absolute gap between the QA clear percentage and `100 - CLOUD_COVER` is **3.08 percentage points** (349 of 480 scenes beyond the 0.5-point allowance; 25 beyond 10 points). Comparing the QA cloud-bit fraction against `CLOUD_COVER` directly gives the identical median, so the gap is not a formulation artefact.

Interpretation, stated plainly: the MTL `CLOUD_COVER` percentage and the QA_PIXEL clear-bit fraction are related but *different quantities* (a scene-level CFMask cloud percentage versus a clear-bit fraction over usable pixels, with dilated cloud, cirrus, and snow handled differently), and on real scenes they routinely differ by several percentage points. The 0.5-point contract allowance does not describe that real relationship, so these gated disagreements are **diagnostics about the claim's tolerance, not 349 contradictions**. Asserting real-data contradictions would require first re-scoping the claim (a wider, measured allowance or a redefined compared quantity) and satisfying the provenance gate — which no public mirror currently allows: Planetary Computer publishes no asset checksum, the USGS STAC `file:checksum` values match no standard hash of the served bytes, and direct LandsatLook downloads require a USGS login. All 480 scenes' arithmetic gaps and locally computed SHA-256 hashes are recorded in the audit summary for that re-scoping work.

## Evidence Records and Replay

Each check can be sealed as a `landsat-evidence` record by `build_evidence` in [`ingest/landsat/evidence.py`](../ingest/landsat/evidence.py). The record carries the source description as supplied, a `validator` sub-record (contract version, contract content SHA-256 over the canonical contract JSON, interpretation id and version, rule-set version, validator git revision), the result with its counts and percentages, the exported SMT-LIB under `constraint.smtlib`, the solver name/version/result, and the provenance fields with whether a supplier checksum verified. The record is sealed with the shared `seal_record` digest over its canonical JSON; `verify_seal` recomputes that digest. As with fire evidence, the digest detects changes but cannot authenticate the source.

To replay a finding, verify the seal, then re-solve the recorded SMT-LIB: SAT and UNSAT must reproduce exactly, while a recorded UNKNOWN (including a provenance-gated contradiction, whose SMT-LIB alone re-solves to UNSAT) makes no logical claim on its own and must be read together with the recorded provenance fields. A record with no SMT-LIB (zero usable pixels or no reported percentage) replays as digest-only.

## Running the Checks

The test suite is fully synthetic and offline. From the repository root:

```sh
uv run python -m pytest tests/python/landsat -q
```

The Lean differential tests need the `titanskies_landsat` executable built (the parent build step); until it exists they fail on the missing binary rather than skipping. The Lean logic itself can be exercised without building, by interpreting the single file:

```sh
printf '%s\n' 'LANDSAT1 4 3 75 1 1' 'LANDSAT1 4 3 76 1 1' 'LANDSAT1 4 3 90 1 1' 'LANDSAT1 0 0 50 1 1' 'LANDSAT1 4 3' | lake env lean --run lean/LandsatMain.lean
```

The expected output is `SAT`, `SAT`, `UNSAT`, `UNKNOWN`, `error`: three of four usable pixels clear is 75%, which touches the claimed interval `[75, 77]` at its boundary, falls outside `[89, 91]`, and is undefined over zero usable pixels.
