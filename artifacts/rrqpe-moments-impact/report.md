# RRQPE Moments Redefinition — Full Impact Investigation

**Claim tested.** GOES-19 `ABI-L2-RRQPEF` stored mean/std/min silently changed
definition mid-archive (positive-rate pixels Jan–May 2025 → all good pixels
after; June 2025 mixed; no in-file discriminator), making it the most
impactful TitanSkies finding because mean rain rate is a primary,
actually-consumed field (`docs/RRQPE_VERIFICATION.md`, `docs/FINDINGS.md`).

**Verdict in one paragraph.** The definition change is real, enterprise-wide,
and quantitatively extreme — but it is not silent in the way claimed, June is
not mixed, in-file era markers do exist, and no downstream consumer of the
stored scalars was found. Realized impact is therefore **negligible
operational / low observed scientific**, exactly paralleling the FDCC
power-minimum scalar; the residual risk is **latent‑moderate** (a tempting
one‑line misuse with a ~55× mean error) and **archival low–moderate**. The
previous "most impactful finding" ranking does **not** survive the consumer
census: it assumed the field is consumed; it is not, as far as can be found.

Four parallel Ember lanes (scope/boundary + discriminator hunt, bias
quantification, downstream-consumer census, documentation/adversarial
recompute) produced the evidence cited below, all under `evidence/` in this
directory. No production code was edited.

## 1. What actually changed, and when (scope lane)

- **Definition change confirmed on all 672 local files** (Jan 2025–Oct 2026,
  GOES-19 RRQPEF M6): 144 files' stored mean+std match the *positive-only*
  population (0 < rate < 100 mm/h), 528 match *all-good* (<100 mm/h),
  0 neither, 0 indeterminate (`evidence/scope/local_classification.json`).
- **Sharp boundary at the DO.15 go-live, 2025-05-21** — the same deployment
  that introduced the FDCC zero-minimum defect: GOES-19 last positive slot
  17:30Z (truncated deployment-casualty file, still classifies positive),
  17:40 slot absent from S3, first all-good slot **17:50Z**; GOES-18 flips
  between its 17:00 (positive) and 17:10 (all-good) slots, matching its
  1701Z go-live. No interleaving (`evidence/scope/summary_scope.json`).
- **June 2025 is uniformly all-good** (32/32 local files) — the docs'
  "transition month (2025-06) is mixed" is wrong; **May** is the mixed month.
- **Enterprise-wide and long-standing:** GOES-18 samples Jan–May 2025 are
  positive-era, Jun–Jul 2025 all-good; GOES-16 samples from 2023/2024 are
  already positive-era. Positive-only moments are the *pre-DO.15 baseline
  across the series*, not a GOES-19 peculiarity. Only `ABI-L2-RRQPEF` exists
  (no RRQPEC CONUS variant in G16/G18/G19 buckets); all sampled files are M6.

## 2. There *are* in-file era markers (docs claim refuted, with caveats)

Exhaustive hunt over 338 candidate fields × 672 files
(`evidence/scope/discriminator_field_scores.json`):

- **Global `spatial_resolution`: perfect on 707/707 classified files** —
  `"2km at nadir"` in every positive-era file, `"2.0km at nadir"` in every
  all-good file (the same formatting flip seen across the FDCC DO.15 cut).
- **`total_rain_volume`: perfect empirical marker** — numeric pre-switch,
  `-999.0` post-switch, in 368/368 cached 2025 files and every transition
  sample (`evidence/docs/volume-scan-2025.json`).
- Everything semantic (version containers — still `v01r00` both sides —
  parm versions, `accounted_rainfall_rate*`, cell_methods, valid_ranges,
  scales, counts, outlier count) is **identical across eras**: no
  *designed* discriminator exists. Both markers are coincidental DO.15
  writer casualties (a reformatted string; a volume statistic that broke),
  empirically perfect in samples but not contract-safe to rely on: a future
  reformat could break the first, and the second is itself a defect.

So the docs' "no in-file variable discriminates the eras" is literally
false, but its spirit survives: no *documented, semantic* era flag exists.

## 3. Magnitude if misused (bias lane)

Exact Fraction recomputation over all 672 local files
(`evidence/bias/REPORT.md`, `per_file.csv`):

- Early-era stored means overstate the all-good scene mean by **median
  ×54.8 (range ×30.4–86.6)**; std by median ×6.16. The ratio is exactly
  `1/f` where `f` = positive-pixel fraction (median f = 1.8% of good pixels).
- A naive concatenated stored-mean series has a **−6.28 mm/h May→Jun 2025
  cliff, 99.8% of which is the definition switch** (consistent series moves
  −0.01 mm/h); the Jan–Jun 2025 trend slope flips sign (−0.770 vs +0.006
  mm/h/month); a sampled-2025 pooled mean is biased **+62%**.
- DN=0 hidden-positive ambiguity is negligible (realised ≤0.44 packing
  steps; ≤86 hidden pixels in the docs example) and cannot explain the bias.
  Stored minima carry no usable signal in either era (≤0.0059 mm/h).
- Correction for any concatenated use: recompute moments from DN over
  DQF=0, <100 mm/h for pre-2025-05-21 files, or restrict stored-field
  analyses to post-switch files (era identifiable per §2 markers).

## 4. Who consumes the scalars? (consumer lane)

**Nobody found.** Direct inspection (weaker census than FINDINGS' FDCC
investigation — GitHub code search was auth-blocked; compensated by reading
every named ecosystem raw): Satpy exposes only the `RRQPE` pixel grid; AWIPS
goesr configs (legacy + Enterprise, fetched raw) configure only variable
`RRQPE` + DQF mask; goes2go usage selects `["RRQPE"]`; METplus has no RRQPE
scalar use; Google Earth Engine has **no RRQPE collection at all** (unlike
FDCC, no catalog mirrors the scalars as bands); literature found (Tang 2021,
FNO papers incl. the July-2025 Texas flood study, TUPANN) is uniformly
pixel-based. The only known scalar reader is TitanSkies itself
(diagnostic-only under v2). 37 hits classified in
`evidence/consumers/hits-table.csv`; search log and limitations in
`evidence/consumers/REPORT.md`.

## 5. Documentation and provenance (docs/adversarial lane)

- PUG Vol.5 §5.17.1 (v2.5 and v3.0, word-identical): statistics over good
  pixels with rate "**between 0 and 100 mm/h (exclusive)**" — prose that
  legitimately supports the *old* positive-only reading; the table metadata
  (`accounted_rainfall_rate=1.0`, bounds/valid_range [1,100]) matches
  *neither* era. The documented definition never changed (v3.0 CCR-03895 is
  unspecified); ATBDs define no moments population.
- **Announced nowhere:** OSPO announced DO.15 three times (AP/PP
  implementation only, no RRQPE item); no Read-Me/ATBD/PUG revision mentions
  a moments change. "Silent" is therefore fair for the *change*, while the
  *deployment* was announced — precisely parallel to the FDCC minima defect
  from the same build.
- Adversarial recompute confirms adjudication robustness (positive-only
  mean matches stored to ≤0.1× envelope; all-good off by ~5,450×; rain>1
  population ruled out at ~566×). One docs oversimplification: the stored
  **minimum** does not cleanly follow the switch (fails in both eras;
  DN-decidability limits), contrary to a tidy two-era story.

## 6. Impact grades (mirroring FINDINGS.md style)

- **Operational: negligible observed.** No operational system reads the
  scalars; AWIPS/operational displays use pixel rain rates.
- **Scientific literature: low observed, moderate latent.** No scalar-based
  use found; but `ds["mean_rainfall_rate"]` is a tempting one-liner with a
  median 55× early-era error and a spurious −98% June-2025 step for anyone
  who concatenates across 2025-05-21 without recomputing from pixels.
- **Archival integrity: low–moderate.** Pre-DO.15 moments (the entire
  pre-2025-05-21 archive, going back years on G16/G18) use the old
  definition permanently; era is empirically identifiable (§2 markers) but
  not semantically flagged, and pixels/counts/max remain intact and
  recomputable — the same profile as the FDCC scalar, one notch higher only
  because the *magnitude* of misuse, if it occurs, is far larger.

## 7. Corrections this implies for the tracked docs

`docs/RRQPE_VERIFICATION.md` (lines 59–73, 100–103) and the FINDINGS.md
RRQPE row should be amended when next touched (not edited here —
investigation scope):

1. Transition is **2025-05-21 ~17:40Z** (DO.15 go-live), enterprise-wide;
   June 2025 is uniformly all-good, May is the mixed month.
2. Replace "no in-file variable discriminates" with the two empirical
   markers (`spatial_resolution` format; `total_rain_volume` fill), flagged
   as undocumented DO.15 casualties, not semantic era flags.
3. Qualify the minimum: it does not follow the mean/std switch cleanly.
4. Record that the change aligns the code with the other reading of the
   unchanged PUG prose; no announcement exists.

## 8. Bottom line vs the original claim

The redefinition is real and its *latent* magnitude is the largest misuse
hazard in the archive (median 55× on a primary-looking field). But "most
impactful finding" does not survive contact with the consumer census: like
the FDCC minimum, the RRQPE scalars appear to have **no downstream
consumers**, so realized impact is negligible-to-low and the residual risk
is archival + latent. The honest headline is narrower and stranger: **one
deployment (DO.15, 2025-05-21 ~17:01/17:31Z) simultaneously broke the FDCC
minima, redefined RRQPE moments, flipped a metadata format string, and
killed `total_rain_volume` — a single writer/framework regression with
multiple silent casualties, none of them consumed downstream as far as can
be found.**

Consistency is not ground truth; nothing here speaks to rainfall accuracy
against the ground.
