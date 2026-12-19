# Cross-File / Archive-Level Formal Claims — Ranked Taxonomy + Spot Tests

Lane: archive-level claim families reusing TitanSkies machinery (exact `Fraction`
arithmetic, scaled-integer Lean format, supplier-provenance gate in
`ingest/verification/core.py` + per-product checkers). Read-only re production;
evidence only under this directory. Scripts: `spot_tests.py`, `s3_multi_day.py`
(run via `PYTHONPATH=. scripts/run_python.sh …`). Raw outputs:
`spot_results.json`, `s3_day_summary.json`, `s3_multi_day_summary.json`,
`s3_listing_FDCC_*.json`. Downloads this lane: **0 files** (no duplicate pair
existed to download; budget <50 MB unused).

Precedent quantified (from `artifacts/goes19-power-minimum-investigation/report.md`
and `artifacts/rrqpe-moments-impact/report.md`): one deployment (DO.15,
2025-05-21 17:01Z G18 / 17:31Z G19) flipped FDCC minima to 0 in **100% of
nonempty post-cut scans** (1,947/1,947 May 2026; 23,370/23,370 Sep–Nov 2026) and
redefined RRQPE moments (live stored-mean misuse = **median ×54.8**, range
×30.4–86.6; naive concatenated series shows a −6.28 mm/h May→Jun 2025 cliff,
99.8% artefact; sampled-2025 pooled mean biased +62%). Archive time-series
users are the victims; both defects sat in files with correct pixels.

## Ranked taxonomy

Ranking = decidability strength × demonstrated yield × S3 access cost ×
checker reuse × consumer impact. "Exact" = decidable with no tolerance
(bit/integer/rational equality). "Envelope" = decidable only inside a declared
interval. "Statistical" = no per-file decision procedure.

| # | Family | Formal claim (per sampled unit) | Class / tolerance | Yield evidence | Reuse / cost |
|---|--------|--------------------------------|-------------------|----------------|--------------|
| 1 | **(c) Processor-version changepoint audits** | For product P, era E: every sampled file's stored stats satisfy *exactly one* named semantics S_E (e.g. RRQPE positive-only vs all-good; FDCC min = pixel min), and metadata fingerprint F(file) is constant within E except declared CCRs. Archive claim = finite conjunction over samples + enumerated changepoints at slot resolution. | **Exact per file** (existing Z3 SAT/UNSAT under each candidate semantics); changepoint *localisation* by bisection on slots. No tolerance. | **Proven catastrophic**: DO.15 flipped FDCC + RRQPE simultaneously, both satellites, both FDCC/FDCF, M4+M6; `spatial_resolution` `"2km"`→`"2.0km"` separated RRQPE eras 707/707; FDCC dynamic-input containers flipped unresolved→concrete. | Full reuse (`ingest/fire`, `ingest/rrqpe` checkers as oracles); listing cheap, files ~0.5 MB. |
| 2 | **(e) Metadata-vs-PUG conformance** | `valid_range`, `_FillValue`, `cell_methods`, `flag_meanings`, `spatial_resolution` in file == values in PUG table T, PUG version pinned per file era. Equality of rationals/strings. | **Exact** (string/rational equality). FP risk is *which PUG edition governs*, not arithmetic. | Proven: FDCC power widened 75–50,000 → 0–200,000 MW between 2019-07-25 and 2019-07-29 while PUG Vol.5 still prints 75–50,000 (this is what lets stored 0.0 pass CF screening); RRQPE documented bounds [1,100] match *neither* era's population; `spatial_resolution` format flip. Header-only sampling. | Trivial reuse (decoder already reads `valid_range`); cheapest family — headers/metadata, no pixel pass. |
| 3 | **(d) Time/geolocation self-consistency + gap completeness** | (i) filename `_s…_e…_c…` == `time_coverage_start/end` == `date_created` to the encoded 0.1 s; `dataset_name` embeds the key. (ii) sensing `t` ∈ [start, end]. (iii) decoded lat/lon ∈ declared FOV bounds. (iv) Archive completeness: listed slots == cadence-expected slots minus an enumerated gap set. | (i) **Exact to 0.1 s** (spot-verified 0.0 s on 6/6 files). (ii) exact *inequality*; exact-midpoint is **false** (FDCC `t` is +0.075 s off midpoint in spot — envelope only). (iii) exact scaled-integer bounds (GLM spot: inside FOV). (iv) exact *relative to the S3 listing oracle*; the cadence contract (288/day M6) is external. GLM `event_time_offset` decoded range **[−0.997, 19.65] s over a [0,20] s window — exact subset claim is FALSE**; only a declared envelope (≈[−1,20]) fits, and fitting it post-hoc is the Landsat cloud-cover trap. | Gaps proven real: DO.15 day 2025-141 has 283/288 slots (hour 17 = 7 objects, the 17:30–17:53Z G19 outage); Sep–Nov 2026 missing 83 slots. Timestamps themselves spot-clean. | Reuse: `scan_start_from_key`/`creation_from_key` (`ingest/fire/download.py`) already parse tenths exactly; `validation.py` rule 3 already checks start≤sensing≤end. Listing-only for (iv) — cheapest oracle in the archive. |
| 4 | **(f) Provenance integrity** | For single-part objects: S3 `ETag` == MD5(bytes). Longitudinal form: ETag(key) constant across repeated listings unless a revision is declared (catches same-key overwrite, invisible to (a)). | **Exact** for single-part (32-hex, no `-`). Multipart ETags (`<md5>-<n>`) are *not* MD5 — must stay UNKNOWN, as existing gates do. | Spot: **all 859 listed FDCC ETags are 32-hex single-part** (288+288+283); local MD5 == listing ETag **3/3**. Yield unknown (no drift seen yet) but this is the only family that sees in-place replacement. | Reuse across products already: GLM/RRQPE `supplier_checksum` (len-32 gate), Sentinel-2/Landsat `supplier_s3_etag_md5`/`supplier_content_md5` (`ingest/landsat/checker.py:82`). Cost = full download to MD5 (cheap at 0.5 MB; expensive for Landsat scenes). |
| 5 | **(a) Revision consistency** | Same (product, satellite, sensing s–e), two keys/creations: pixel arrays bit-identical AND summary stats `Fraction`-equal, OR supersession declared. | **Exact** (bit equality on float32/packed ints; existing exact stats). No tolerance needed. | **Zero duplicates found**: 0 dup slots in 1,159 objects over 3 FDCC days (below). Expected yield for public FDCC bucket is low — S3 keys are content-addressed by sensing+creation, reprocessing more plausibly *overwrites the same key* (→ family f longitudinal) or never happens publicly. | Reuse: `list_prefix` (`ingest/fire/discovery.py`) groups by `_s…_e…`; download only on dup hits. Listing cost trivial. |
| 6 | **(b) Mode overlap (FDCC M3/M4/M6 coincident FRP)** | Coincident pixels agree on FRP. | **Not exact in general.** Spot says FDCC M4 and M6 share the identical 1500×2500 CONUS grid (same `x`/`y` scale/offset) — *if* same-slot co-occurrence existed, pixelwise equality would be exact. But it doesn't: on 2026-145, M4 files (2) **replace** M6 slots; 0 same-start multi-mode slots. M3 mesoscale sectors are different domains/timings/asynchronous scans; FRP is a subpixel retrieval, so cross-resolution agreement can only be **envelope/statistical** (e.g. coarse-cell aggregate), with tolerance-fit risk. | No co-occurrence to test; no precedent defect. | New reader/mapping work; weakest reuse. Do not promote beyond a diagnostic agreement statistic with a *pre-declared* (PUG-derived, not fitted) tolerance. |

Cross-cutting honesty notes:

- **(b) and Landsat-MTL corners** are the same trap: recomputing corner
  coordinates from a sensor model needs ephemeris/attitude/earth-model inputs
  not in the package → envelope at ~1-pixel scale only, never exact.
- **VIIRS time/geo spot-check was not possible**: no real VIIRS granule exists
  locally (`.cache/` has none; `tests/python/viirs/test_viirs.py` is synthetic
  and the production reader exposes only mask/line/sample/FRP). A VIIRS
  claim needs a new reader surface (granule begin/end attributes, per-pixel
  lat/lon if present) — design it as family (d) but it is unverified today.
- **GLM packed fields are `_Unsigned=true` int16** (`event_lat/lon/time_offset`):
  a signed decode gives lat −129°, lon −208° nonsense; the exact claim must
  pin the unsigned view (verified against netCDF auto-decode). This is a
  concrete false-positive control for any GLM time/geo checker.

## Spot-test results

### (i) FDCC revision duplicates — S3 listing, 3 days, 0 duplicates

`noaa-goes19`, prefixes `ABI-L2-FDCC/2026/145/` (2026-05-25),
`ABI-L2-FDCC/2025/140/`, `ABI-L2-FDCC/2025/141/` (DO.15 day), grouped by
(sensing-start, sensing-end):

| Day | Objects | Slots | Modes (filename) | Dup slots (distinct creation) | ETags 32-hex |
|---|---|---|---|---|---|
| 2026-145 | 288 | 288 | M6 286, M4 2 | **0** | 288/288 |
| 2025-140 | 288 | 288 | M6 288 | **0** | 288/288 |
| 2025-141 | 283 | 283 | M6 283 | **0** | 283/283 |

No pair met the download criterion, so **0 pairs diffed** (budget intact).
2026-145 is cadence-complete (288 = 24×12; every hour = 12). 2025-141 hour 17
has 7 objects — the DO.15 G19 outage slots are simply absent, confirming (d-iv)
gap enumeration works from listing alone. Caveat: a one-shot listing cannot
see same-key overwrite; that needs repeated listings (family f).

### (ii) FDCC timestamp self-consistency — exact to 0.1 s on 4/4 local files

Files: pinned regression file + 2 from `.cache/fire/may-2026/files` + 1
pre-DO.15 file (`evidence/onset-hourly/G19`, 2025-05-21 00:01Z).

- filename `_s` − `time_coverage_start` = **0.0 s**, `_e` − `time_coverage_end`
  = **0.0 s**, `_c` − `date_created` = **0.0 s** — all files, tenths included.
- `t` (sensing_time, J2000 seconds): inside [start, end] in all files, but
  **not** the exact midpoint: e.g. regression file start 09:36:18.3, end
  09:38:55.6, midpoint 09:36:36.95, `t` = 09:37:37.025 → **+0.075 s** off
  midpoint (same +0.07–0.08 s pattern in the other three). Exact claim =
  interval membership only (already `validation.py` rule 3); midpoint =
  envelope ≈±0.1 s. Do not over-claim.
- Regression file still shows the DO.15 signature in the same read:
  min-power/temp/area all 0.0 while max=min=65.22 MW on its singleton pixel;
  the pre-DO.15 file has correct nonzero minima (10.59 MW) and
  `spatial_resolution="2km at nadir"` vs post-cut `"2.0km at nadir"`.

### (iii) GLM local fixtures — timestamp exact, event times envelope-only

Two real files from `.cache/glm-audit/files/` (Jan 2026). Tests in
`tests/python/glm/` are synthetic (no time/geo variables at all — the GLM
reader reads only IDs/counts), so these cache files are the first real
time/geo evidence:

- filename s/e/c vs `time_coverage_start/end`/`date_created`: **0.0 s**;
  `product_time` (J2000) − filename s = **0.0 s** (2/2).
- Decoded (unsigned-view) `event_lat` ∈ [−46.56, 34.97] / [−53.26, 34.97],
  `event_lon` ∈ [−115.81, −28.57] / [−106.20, −22.51] — inside declared FOV
  bounds lat [−57.6, 57.6], lon [−139.4, −11.0] (2/2 files, exact scaled ints).
- `event_time_offset` decoded range **[−0.997, 19.65] s** and **[−0.804, 19.77] s**
  against the [0, 20] s coverage window: events leak ~1 s before window start.
  An exact-subset claim would be UNSAT on clean operational files → family (d)
  for GLM event times is envelope-class, and the envelope must come from the
  GLM product documents (frame timing), not be fitted to these two files.

### Provenance spot (f)

Local MD5 == S3 listing ETag for 3/3 sampled may-2026 FDCC files
(e.g. `df6f6aa1…`); all 859 ETags across the three listed days are single-part
32-hex (0 multipart). FDCC file sizes 0.40–0.52 MB → a full MD5 audit day
costs ~140 MB transfer, or ~1 MB per sampled file.

## Pipeline sketch for #1 — changepoint audits (family c)

**Sampling design.** Per (product, satellite): (1) pull the S3 listing grid
(monthly prefixes) — the slot universe and gap oracle; (2) stratify by
*metadata fingerprint* first: download a systematic every-Nth-slot sample
(e.g. every 100th slot ≈ 86 files/product/month at FDCC cadence, ~45 MB) plus
every file whose fingerprint hash differs from its neighbours; (3) prefer
nonempty files (pixel-count scalar can be read from a header/range pass or
the sample itself — empties are indeterminate and must not count as evidence
of either semantics).

**Oracle.** Existing exact checkers run under *each candidate semantics*:
RRQPE checker with positive-only vs all-good populations; FDCC checker with
minimum included (exact `Fraction` mean/max/min/count). A file *classifies*
era E iff SAT under S_E and UNSAT under the rival — both verdicts exact, no
tolerance anywhere. Fingerprint = canonical hash (`contract_content_sha256`
style) over whitelisted fields only: algorithm/parm version containers,
`spatial_resolution`, summary `valid_range`/`_FillValue`/`cell_methods`,
variable set + shapes. Volatile fields (ids, timestamps, container concrete
filenames) are excluded by whitelist, not by diff-and-eyeball.

**Changepoint localisation.** When consecutive classified samples disagree,
bisect the slot interval against the listing (download only bisect probes,
~log2(N) files) to the exact slot — the DO.15 precedent localised to
17:01Z/17:31Z this way. Declare a changepoint only when *both* signals fire:
semantics classification flips **and** fingerprint flips (DO.15: both did;
`spatial_resolution` alone separated 707/707 RRQPE files, but a format string
is a causal accident, not a contract — require the checker flip as primary).

**False-positive controls.**
1. *Indeterminate strata excluded, not counted*: empty files; RRQPE files
   where positive fraction f≈1 (populations coincide → both SAT); FDCC
   count==1 for min/max discrimination (min≡max≡mean by construction);
   files where rival semantics differ by < packing tolerance.
2. *Declared-change allowlist*: OSPO/CCR notices per product-era — a flip
   coinciding with a declared CCR is a *registration*, not a finding.
3. *Two-signal rule* above (semantics + fingerprint), plus holdout:
   re-download the boundary pair fresh and pin SHA-256 before publishing
   (the FDCC investigation's fresh-download recount is the template).
4. *Era-constant claim is sample-bounded*: publish as "semantics S_E on
   sampled slots {…}, changepoints at slots {…}, max unsampled run N slots"
   — never as a universal archive claim. Density is the confidence knob.

**Lean/Z3 role.** Z3 per file (existing checkers) is the decision procedure;
Lean re-decides the same scaled-integer line per file (existing pattern).
At archive level Lean adds nothing new: the archive claim is a finite
conjunction of sealed per-file records plus a manifest (file SHA-256 +
verdict-pair + fingerprint per sampled slot, hash-chained via `seal_record`).
If a batch Lean format is wanted, a one-line-per-era counts manifest
(`CP1 n_sat_E1 n_unsat_E1 …` in the GLM1 style) is auditable — but the honest
statement is that archive-level formality = exact per-file verdicts +
explicit sampling bounds, not a new proof.

**Generalisation.** The same loop covers every promoted product (GLM
hierarchy counts, VIIRS counts/FRP, Landsat QA counts, IMERG, Sentinel-2)
by swapping the checker oracle and fingerprint whitelist; products whose
checker is UNKNOWN on empty/indeterminate strata need their stratum declared
*before* scanning (as in control 1), or the scan manufactures changepoints
out of weather.

## Bottom line

Exact archive-level formality is available today for **changepoint audits,
metadata-vs-PUG conformance, timestamp/gap completeness, provenance, and
revision equality** — in that order of proven yield. The two proven
catastrophes (FDCC 100%, RRQPE ×55) are both family-(c) events a monthly
sampled scan would have caught at the slot it happened. Mode-overlap FRP
agreement and Landsat corner recomputation are envelope/statistical and
should stay diagnostics with pre-declared tolerances.
