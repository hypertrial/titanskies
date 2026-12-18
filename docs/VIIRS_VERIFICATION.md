# VIIRS Verification: Guarantees, Model, and Limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions for the VIIRS 375 m active-fire product. It is the contract for interpreting every VIIRS result.

## The Single Question

Can the fire-mask classes, fire records, and per-record fire radiative power published in one VIIRS granule mathematically agree with one another in that same granule? The scope is the NOAA/NASA Collection 2 375 m active-fire granules (`VNP14IMG`/`VJ114IMG`) under the versioned `viirs-af375-v1` interpretation in [`shared/viirs-contract-v1.json`](../shared/viirs-contract-v1.json), promoted from the pilot diagnostics in `research/pilot/viirs.py`.

**Not an alert service.** TitanSkies is not an alert, forecasting, smoke, or emergency service, and no result here should be read as one. A contradiction is an internal inconsistency in one granule — not a cause, not a NASA or NOAA root-cause finding, and not evidence about any real-world fire; consistency likewise does not establish that a real-world fire occurred.

**Contract content hash and Lean recheck.** Every evidence record (`validator.contractContentSha256`) carries a SHA-256 over the canonical sorted-key JSON of the contract content, computed in `load_contract` (`ingest/viirs/contract.py`), alongside the contract, interpretation, and rule-set versions, the git revision, and the source SHA-256 when known — so a record pins the exact policy bytes it was produced under. The pinned Lean checker in [`lean/ViirsMain.lean`](../lean/ViirsMain.lean) independently decides the same count-plus-FRP-sum equalities from the documented scaled-integer stdin format built by `ingest/viirs/lean.py`; a missing binary is an error, never a silent skip.

## The Grounded Claim

The claim is grounded only in fields the pilot reader actually parses:

- The active-fire mask is `fire_mask` (fallbacks `FireMask`, and `fire mask` — the name real LAADS/LPCLOUD VNP14IMG/VJ114IMG/VJ214IMG granules use); record indices are `FP_line`/`FP_sample`; per-record fire radiative power (FRP) is `FP_power`, the pilot's `viirs.power` field.
- **Per-class counts (exact integers).** The pilot treats mask classes 7, 8, and 9 as its fire classes (its `fire_class_7_9` diagnostic). For each of those classes separately — day/night and confidence classes are never merged — the number of mask pixels of that class must equal the number of records whose indices map to a pixel of that class.
- **FRP sum (exact arithmetic).** The exact sum of `FP_power` over all records must equal the exact sum over the records that map to active-fire pixels. `FP_power` is stored as float32, and `Fraction(float(np.float32(x)))` is exact for such values, so sums use exact `Fraction` arithmetic with no floating-point accumulation.
- **Diagnostic aggregates only.** Per-record FRP minimum, maximum, and mean are reported as aggregates mirroring the pilot diagnostics. They are not checked against any published statistic, because the pilot parses no published FRP minimum, maximum, mean, or sum variable from the granule; claiming agreement with such a statistic would invent a field. A caller-*supplied* reported FRP sum is the sole exception: when one is supplied, it is checked only inside a closed interval of half a float32 unit in the last place at the reported magnitude (`Fraction(1, 2**150)` at zero), and supplied reported counts must match exactly.

Z3 decides the claim and exports standalone SMT-LIB for replay. `SAT` means the equalities hold under the pinned interpretation; `UNSAT` means they cannot hold; `UNKNOWN`, `TIMEOUT`, and solver `ERROR` are first-class outcomes, never coerced to `SAT` or `UNSAT`.

## Validation Is Not Contradiction

Record index integrity is validation, not an UNSAT claim:

- The pilot leaves the record index base unconfirmed — it reports both 0-based and 1-based diagnostics and warns that the base and class mappings must be confirmed against the applicable collection guide. The checker therefore never guesses: the caller must pin `index_base` explicitly, and an unpinned base yields `UNKNOWN`.
- Missing mask or index fields, a non-two-dimensional mask, disagreeing record shapes, missing or size-mismatched or nonfinite `FP_power`, any out-of-bounds record index under the pinned base, and empty active-fire or record populations all yield `UNKNOWN`, never `UNSAT`. Only a decidable count or FRP-sum disagreement is `UNSAT`, and only after every record has mapped in bounds.

This mirrors the promotion spec's caveat: alternative record-index interpretations stay exploratory until the archived User Guide version is verified and pinned. The contract pins the VIIRS C2 AF-375m User Guide 1.0 (the source pinned in the pilot study protocol), but the pinned-base requirement above remains part of the claim surface until that guide text is confirmed granule by granule.

## Overlap Is Not Evidence

Overlap between VIIRS fire centres and the GOES fixed grid (`research/pilot/overlap.py`) is a sensitivity diagnostic only. Footprint, obscuration, viewing-geometry, and retrieval differences between two sensors cannot establish a defect in either product, so overlap differences are never contradiction evidence here and play no part in any VIIRS verdict.

## Evidence Records and Replay

Each non-`SAT` VIIRS result can be sealed as a `viirs-evidence` record (`ingest/viirs/evidence.py`) with the source identity and hash when known, the contract content hash and versions, the exact mask and record counts, the exact FRP aggregates, the pinned index base and rounding assumptions, the exported SMT-LIB when a solver decided the claim, and an explanation. The record's digest covers the canonical JSON without the digest field (`verify_seal`); it detects changes but cannot authenticate the source.

To replay a finding, verify the seal, confirm the source file's SHA-256, and re-solve the recorded SMT-LIB under the recorded contract. A recorded `SAT` or `UNSAT` must reproduce exactly; `UNKNOWN`, `TIMEOUT`, and solver `ERROR` records make no mathematical claim, so a replay may legitimately return a different solver outcome.

## Real-Data Audit (December 2026)

[`scripts/audit_viirs.py`](../scripts/audit_viirs.py) pulled 144 real granules (48 each from VNP14IMG, VJ114IMG, and VJ214IMG; CONUS bounding box; four fire-season windows from June to September 2026) through NASA CMR with an Earthdata token and decided each with this checker under both candidate index bases. Two findings:

- Real LAADS/LPCLOUD granules name the mask variable `fire mask` (with a space), which the reader now accepts alongside the pilot's `fire_mask`/`FireMask` names. No granule failed to read.
- The index base is 0 for all three collections. Under base 0: 128 SAT, 16 UNKNOWN (granules with no fire records), **0 UNSAT**. Under base 1: 127 UNSAT, 17 UNKNOWN — the mirror image, exactly the false-contradiction pattern a wrong pin produces. Only one granule carried edge-unique range evidence on its own (a VJ114IMG granule whose indices force base 0, consistent with the aggregate separation over all 144 granules). Under the pinned base 0, no granule's class counts or exact FRP sums contradict its mask.

## Limitations

- TitanSkies is not an alert or emergency service. Consistency does not establish that a real-world fire occurred, and a contradiction does not establish that one did not; neither is a cause or a NASA/NOAA root-cause finding.
- Fire occurrence, missed detections, and sensor defect are not claimed. Agreement is internal to one granule: its mask, its records, and its `FP_power` values under the pinned interpretation.
- Interpretation `viirs-af375-v1` is an explicit, versioned assumption set. The active class set (7, 8, 9) is the pilot's `fire_class_7_9` diagnostic population, not a re-derivation of every AF375 day/night-confidence class meaning; if the User Guide confirms a different eligible population, bump the interpretation version and old evidence remains interpretable under its recorded version.
- Without a pinned record index base the claim is `UNKNOWN` by design. Duplicate records are not separately claimed: duplicates surface only through the count and FRP-sum equalities they disturb. The December 2026 real-data audit determined base 0 for VNP14IMG, VJ114IMG, and VJ214IMG empirically (see Real-Data Audit above); the checker still requires the caller to pin it explicitly.
- Exact arithmetic covers float32 `FP_power` representation and summation only. It does not model the provider's retrieval, geolocation, background estimation, or any calibration inside the granule.
- Solver timeouts (default 30 seconds from the contract) surface as `TIMEOUT`, never as a verdict.
