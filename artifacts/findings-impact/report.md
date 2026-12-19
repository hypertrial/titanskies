# Findings Impact Investigation — Synthesis (#2, #3, #6, #8)

**Question.** For four secondary findings, what are the operational and
scientific impacts — with both open flags ("check this one") resolved?
**Scope honored.** Investigation-only; full consumer censuses plus mechanism
adjudication (user-confirmed). No production or tracked-doc edits. Protocol:
[`protocol.md`](protocol.md). Lane evidence: `evidence/fdcf/`,
`evidence/outlier/`, `evidence/volume/`, `evidence/glm/`.

## Bottom line

**No demonstrated operational or scientific consumer exists for any of the four fields** (diagnostic/demo readers exist — TitanSkies itself, a toy Kafka demo, generic catalog copies — none operational or scientific).
Every impact below is latent (future bulk ingestion / naive use), not
observed. The two "check this one" flags resolve as: **#6 volume — moderate
only as a conditional** (if consumed; nobody found does), **#8 GLM offset —
a latent documentation trap, not a data defect** (the [0,20] range is
documented nowhere; the packing bound [−5,20] is exact and the PUG warns
stamps may precede the nominal period).

| # | Finding | Operational | Scientific | Archival | vs input estimate |
|---|---|---|---|---|---|
| #2 | FDCF zero minima | negligible observed | low latent | low–moderate | confirmed (independently verified, not inherited) |
| #3 | FDCC outlier counts | negligible demonstrated / low latent | low latent | low–moderate | downgraded: no consumer found; mechanism = documentation mismatch (temp/area), power supported |
| #6 | RRQPE total_rain_volume → −999/NaN | negligible demonstrated / low latent | negligible demonstrated / low–moderate latent | low demonstrated / moderate latent | **flag resolved: "moderate" only conditional on consumption** |
| #8 | GLM event_time_offset range | low latent | low latent (demonstrated ≈ none) | moderate latent | **flag resolved: latent trap, not data loss today** |

## #2 FDCF zero minima — inherits FDCC grade, verified independently

Authenticated GitHub census (exact-name files 10/13/7; 220-file `ABI-L2-FDCF`
population screened; grep.app/Sourcegraph failures logged honestly in
`evidence/fdcf/SEARCH_LOG.md`): Satpy exposes only pixel `Area/Temp/Power/
Mask` for FDCF; AWIPS `FDC.xml` pattern explicitly includes FDCF yet
configures only pixel grids; Earth Engine FDCF exposes 5 pixel bands;
Source.coop has no FDCF collection (its FDCC demo is entirely pre-boundary);
NCCF Sky Cover inputs contain no fire product (DO.15 notice fetched raw);
HMS/FIRMS/RAVE and full-disk literature are pixel-FRP based. Two FDCF-only
deltas, neither moving the grade: a self-described simulation demo reading
`minimum_fire_temperature` into Kafka with random locations (alerts on max
only), and generic virtual-Icechunk FDCF stores copying minima inline with
no consumer. Latent trap quantified: bulk concatenation across 2025‑05‑21
yields a permanent false sensitivity-floor drop to exactly zero (scout slots
16Z nonzero → 18Z all-zero, still zero Dec 2026).

## #3 FDCC outlier counts — documentation mismatch (temp/area), power supported; no consumers

**Adjudication.** PUG pins temperature [600,1200] K, yet the counter is 0 in
3,303/3,303 local files and 39/39 fresh S3 files (G16–G19, 2021–2026)
including scenes with <600 K pixels in all 39 and >1200 K pixels in 17
(max 2528.6 K). Dead counter vs parm limits ≥ packing range are
indistinguishable on present pixels; deciding evidence is any stored>0 file
(none found) or `Fire_Parameters.bin` contents (PUG §5.20.3 names the parm
category, publishes no values). Area: stored == count in 3,303/3,303 + 39/39;
smallest proven internal area is 227.48 m², so no file evidences the
[0.004, 4] m² internal range that would discriminate km²-bug from a literal
count defect — mechanism undecidable with deciding evidence named. Power vs
PUG [75,50000] confirmed 6/6 fresh G18 pre-DO.15 files (175/175 prior frame).

**Consumers.** Exact-name census: only never-referenced NCAR lrose constants,
a MATLAB struct reader storing values with zero comparisons, catalog copies,
and a kerchunk demo. Satpy/goes2go/Earth Engine/Planetary Computer do not
read the counters; TitanSkies itself emits them diagnostic-only. (Synthesis table grade for #3 is the worst-quantity envelope across temp/area; power is supported with no falsification.) **No
`outlier_count > 0` drop-everything filter exists anywhere in census scope**
— the feared QA pattern (area count == pixel count would drop every file)
is not implemented by anyone found. Grades are therefore latent-only.

## #6 RRQPE total_rain_volume — moderate only if consumed; nobody found does

**Consumers.** Satpy exposes only pixel `RRQPE`; AWIPS/TOWR‑S samples
per-pixel; goes2go generic; METplus/MRMS validation gridded; Earth Engine
re-verified to have no RRQPE collection; Planetary Computer only
goes‑cmi/glm; literature (ATBD, Sun et al. 2021) pixel-based with zero
scalar-name occurrences. Sole reader found: TitanSkies' own guarded
diagnostic (`ingest/rrqpe/reader.py`, never a verdict). Census limits
declared (GitHub 401, grep.app 429, Sourcegraph backend-missing).

**Misuse quantification (the conditional).** The field is an *unweighted*
rate sum, not a volume: read as area-integrated it understates by 5.3–7.5×
(rain-weighted pixel areas 5.35–7.47 km²; ~1000× more as m³/h) — a trap even
in the numeric era. Era series (2025–2026, duration-weighted): 21.6%
numeric / 63.4% −999 / 15.1% NaN. Raw naive pandas mean over the 672-file
cache is biased −74.3%; default xarray masks −999→NaN (in-file `_FillValue`
present all eras), so skipna stacks **silently drop 78.6% of records** (528/672 cache files;
78.4% duration-weighted) with no error; numpy propagates NaN loudly. Provenance: PUG documents `_FillValue
−999.0` (no valid_range); in-file attrs identical all eras; the post‑2026‑07‑09
NaN-while-`_FillValue`-is−999 state is undocumented; DO.15/OSPO notices never
mention volume (re-grepped, 0 hits).

## #8 GLM event_time_offset — latent documentation trap; no [0,20] consumer

**Provenance.** [0,20] is documented *nowhere*: PUG v2.5/v3.0 give
`event_time_offset` only `_Unsigned`, scale 3.814756E‑4, offset −5.0 (packing
[−5, +20.0000034], no valid_range row for any time variable), and §5.32.5
warns stamps "may be prior to the nominally 20.5 second period". ATBD/guides
likewise state no [0,20]. TitanSkies itself never asserted it. So the
falsified claim was a plausible *user-side assumption*, not producer
documentation error — the data conform to their packing.

**Consumers.** None apply [0,20]: Earth2Studio reconstructs epoch+offset and
explicitly widens discovery 20 s below the window so leading-edge detections
"are not silently dropped"; glmtools no offset filter; Satpy/AWIPS/GSI‑EnKF
work on gridded/FED products with gross-QC, not offset ranges; LMA literature
filters on area/clustering. Sole latent path: uninspected producer-side GLMF
gridding.

**Loss if filtered anyway** (353 files, 5.67M events, unsigned decode;
observed range −2.858…+19.863 s): 3.57% of events, 3.59% of groups
(group-coherent negativity), **2.20% of flashes lost entirely**, 3.31%
event-energy / 1.63% flash-energy. Negatives are a soft leading tail (65% in
[−0.5,0)) from 1‑s clustering cadence, weak energy gradient, stable
2025≈2026. Reconciled invariant: packing bound [−5,20] exact; observed range
sample-bounded; not monotone (353/353 files). Register implication: future
GLM time claims must use the uint16 view + packing bound (production reader
is currently ID-only/signed — flagged, not edited here).

## What remains impactful

The archive fields themselves are permanent (wrong minima/outliers/volume
eras), but every demonstrated-consumer channel is empty. Residual risk is
concentrated in (1) future naive bulk ingestion of scalar fields, (2)
TitanSkies' own future claim design (packing bounds, adjudicated
definitions, unsigned views), and (3) documentation hygiene — the
RRQPE/FINDINGS corrections recorded in the prior investigation bundles plus,
from this one:
FDCC outlier definitions as documented are falsified for area/temperature
adjudication pending, and no [0,20] GLM offset claim should ever be promoted.

## Verification

Adversarial Ember verifier (`evidence/verifier/verdict.md`): overall FAIL
(minor) as first written — all execution recomputes PASS (RRQPE volume rel
diff +5.9e-06, post-era NaN vs −999 fill, GLM unsigned negatives with max ≤20,
FDCC area outlier == count / temperature outlier 0 on the regression file),
consumer traceability and grades PASS, clean tree PASS. Synthesis corrections
applied from its Item 3: 78.6% denominator clarified (528/672 cache files;
78.4% duration-weighted), "five corrections" untraced phrase removed,
bottom-line consumer claim scoped to operational/scientific consumers, and
the #3 table grade disclosed as the worst-quantity envelope. No headline
grade changed.

Consistency is not ground truth; grades speak to file-internal consistency
and downstream use, not weather/fire occurrence.
