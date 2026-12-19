# RRQPE stored-moments bias quantification (BIAS lane)

**Scope.** Local data only: all 672 files in `.cache/rrqpe-audit/files`
(Jan 2025–Oct 2026 audit frames; 16 files in 2025-01, 32/month thereafter,
16 in 2026-10). No downloads, no production-code edits. Script:
`bias_quantification.py` (run via `scripts/run_python.sh` from repo root);
outputs `per_file.csv`, `monthly_summary.csv`, `aggregate_months.csv`,
`series_2025.csv`, `sample_month_distributions.csv`, `summary.json`, `run.log`.

## Definitions and method

From `ingest/rrqpe/reader.py` / `checker.py`: DN/DQF read unscaled;
`scale_factor` is one single value in all 672 files,
`scale = 0.0015260200016200542 mm/h per DN`, `add_offset = 0` in every file.
Good = `DQF==0 and DN!=65535`. Moments subset = good and
`DN < dn_outlier_min = ceil(100/scale) = 65530` (rate < 100 mm/h).
Positive subset = moments subset with `DN>0`. Rain (>1 mm/h) =
`DN >= floor(1/scale)+1 = 656` in every file.

Exact per file (DN histogram → Python-int sums; rates are exact Fractions
`rate = scale·DN` since offset = 0):

- `mean = scale·ΣDN/n`, `var_pop = scale²·(ΣDN²/n − (ΣDN/n)²)`, std = √var.
- Because DN = 0 pixels contribute 0 to ΣDN and ΣDN², with offset 0:
  **mean_pos/mean_all = 1/f exactly**, `f = n_pos/n_all_lt100`
  (verified: max |ratio·f − 1| = 2.2e−16 over all files).
- Stored-match test = checker packing envelope:
  `|stored − computed| ≤ step + float32_ulp(stored)`, step = scale
  (½-step quantization + ½-step provider slack + 1 ulp). Std uses the
  checker's variance-interval form (population; sample variant recorded).
- Monthly/pooled means are count-weighted exact pools:
  `pooled mean = Σ_files exact rate-sums / Σ_files counts`; pooled std from
  pooled exact sumsq. The "naive stored" monthly series is the literal
  `Σ(stored_mean_i·n_pop_i)/Σn_pop_i` with `n_pop` inferred per file
  (n_pos if the file classifies pos-only, else n_all). It agrees with the
  decoded definition-switch pool to <0.01% (see annual check below).
- Pixel-distribution quantiles for sample months are pooled DN histograms
  rebinned to 0.01 mm/h; reported as the left edge of the containing bin.

Classification result over all 672 files — **no file is ambiguous or
unmatched for mean or std**: 144 files are `pos_only`, 528 are `all_only`,
0 `both`, 0 `neither` (population and sample-envelope std classes agree
everywhere). The 144 pos-only files are exactly 2025-01…2025-05 sampled
days. In this frame set 2025-06 is uniformly all-only (32/32, mean and
std); the boundary in these frames is sharp between the May and June
sampled days — the exact switch day lies in the unsampled gap and cannot
be located from these frames alone.

## 1. Per-file results, early (positive) era: Jan–May 2025, n = 144 files

| quantity | min | p10 | median | p90 | max |
|---|---|---|---|---|---|
| ratio_mean = mean_pos/mean_all (=1/f) | 30.45 | 37.50 | **54.83** | 70.71 | 86.57 |
| ratio_std = std_pos/std_all (population) | 4.63 | 5.07 | **6.16** | 7.17 | 7.72 |
| f = n_pos/n_all_lt100 (positive fraction) | 0.0116 | 0.0141 | **0.0182** | 0.0267 | 0.0328 |
| (for ref) ratio mean_rain≥1/mean_all | — | 40.36 | 58.62 | 78.24 | 96.70 |

So a naive concatenation of stored means overstates the all-good-pixel
mean by **median ×54.8 (+5,383%), range ×30.4 to ×86.6 (+2,945% to
+8,457%)**, file by file; stored std overstates the all-pixel std by
median ×6.16 (range ×4.63–7.72). Only ~1.8% of good <100 mm/h pixels are
positive in a typical file — the stored early mean is a *wet-pixel
conditional mean*, not a scene mean. (Median f_rain≥1 = 1.69%: ~93% of
positive pixels are ≥1 mm/h.)

Worst cases (all 2025-01): ratio 86.57×, file
`s20250151230197…` (mean_all 0.0515, mean_pos/stored 4.458 mm/h,
f = 0.01155). Best (least-biased) early case: 30.45×, 2025-03-10 file
`s20250692100203…` (mean_all 0.2958, mean_pos 9.005, f = 0.0328). Absolute
per-file error stored − mean_all reaches 13.61 mm/h at its maximum
(8.32 mm/h in the docs example file below) — i.e. the error is of the
order of the wet-pixel mean itself (~5–14 mm/h), while the true scene
mean is ~0.05–0.30 mm/h.

Monthly (per-file median ratio_mean / ratio_std / f; pooled = count-weighted):

| month | files | pos-only | med ratio_mean | med ratio_std | med f | pooled mean_all | pooled mean_pos | pooled ratio |
|---|---|---|---|---|---|---|---|---|
| 2025-01 | 16 | 16 | 76.86 | 7.39 | 0.0131 | 0.0896 | 6.222 | 69.4 |
| 2025-02 | 32 | 32 | 54.72 | 5.67 | 0.0183 | 0.1241 | 5.970 | 48.1 |
| 2025-03 | 32 | 32 | 61.26 | 6.48 | 0.0163 | 0.1453 | 7.639 | 52.6 |
| 2025-04 | 32 | 32 | 64.46 | 6.64 | 0.0155 | 0.1725 | 9.921 | 57.5 |
| 2025-05 | 32 | 32 | 52.75 | 5.95 | 0.0190 | 0.1303 | 6.401 | 49.1 |
| 2025-06 | 32 | 0 | 53.48 | 6.11 | 0.0187 | 0.1186 | 6.363* | 53.6* |
| 2025-07 | 32 | 0 | 48.16 | 5.90 | 0.0208 | 0.1427 | 6.934* | 48.6* |
| 2025-08 | 32 | 0 | 53.84 | 5.90 | 0.0186 | 0.1248 | 6.664* | 53.4* |
| 2025-09 | 32 | 0 | 42.34 | 5.37 | 0.0236 | 0.1654 | 6.635* | 40.1* |

\* counterfactual positive-only pool (what stored *would* have been under
the old definition); from Jun 2025 on stored = all-good. Full 2025-01…
2026-10 table in `monthly_summary.csv`. Note the counterfactual ratio
stays ~40–95× in every later month too (all-files ratio_mean range
30.4–95.9): the *definition effect* is present in all eras of the pixel
data; only the stored field changes.

## 2. Aggregate impact: the artificial May→June 2025 step

Sampled-month pools (count-weighted):

| month | pooled mean_all | pooled mean_pos | ratio | pooled std_all | pooled std_pos | ratio_std | pooled f |
|---|---|---|---|---|---|---|---|
| 2025-02 | 0.1241 | 5.970 | 48.1 | 1.506 | 8.614 | 5.72 | 0.0208 |
| 2025-04 | 0.1725 | 9.921 | 57.5 | 2.451 | 15.774 | 6.43 | 0.0174 |
| 2025-07 | 0.1427 | 6.934 | 48.6 | 1.831 | 10.763 | 5.88 | 0.0206 |
| 2025-10 | 0.2200 | 9.188 | 41.8 | 2.636 | 14.413 | 5.47 | 0.0239 |

Synthetic Jan–Jun 2025 monthly series — (a) naive literal stored means vs
(b) consistent all-good pooled means (mm/h):

| month | (a) naive stored | (b) consistent all-good | naive error |
|---|---|---|---|
| 2025-01 | 6.2216 | 0.0896 | +6,843% |
| 2025-02 | 5.9697 | 0.1241 | +4,710% |
| 2025-03 | 7.6392 | 0.1453 | +5,157% |
| 2025-04 | 9.9206 | 0.1725 | +5,650% |
| 2025-05 | 6.4014 | 0.1303 | +4,813% |
| 2025-06 | 0.1186 | 0.1186 | ~0% |

**Step decomposition, May→June 2025:** naive series falls
6.4014 → 0.1186, i.e. **−6.283 mm/h (−98.1% of the naive May value;
−4,822% of the consistent May mean)**. The consistent all-good series
falls only 0.1303 → 0.1186 (**−0.0117 mm/h, −9.0%**). The artificial
component is **−6.271 mm/h — 99.8% of the apparent drop** — equal (to
within the real month-to-month change) to May's definition effect
(pooled pos − all = 6.271 mm/h; June's counterfactual effect is
6.244 mm/h). Anyone plotting stored monthly means across mid-2025 sees a
cliff that is entirely a bookkeeping change.

**Trend distortion:** least-squares slope Jan–Jun 2025 is
**−0.770 mm/h/month (naive) vs +0.0055 mm/h/month (consistent)** — sign
flipped and ~140× larger. Jan–Dec 2025: −0.835 vs +0.0042 mm/h/month.
The wettest sampled month is 2025-04 under both series, but under the
naive series every Jan–May month looks ~50× wetter than every Jul–Dec
month.

**Sampled-2025 pooled bias:** over the 368 sampled 2025 files, pooled
all-good mean = 0.14546 mm/h; naive stored-literal pooled mean =
0.23603 mm/h → **+62.3% bias** (decoded definition-switch pool 0.23604,
+62.3% — the two naive constructions agree). Mechanism: rate-sums are
identical (zero pixels add nothing); only the early-era denominators
shrink from n_all to n_pos. This "annual" number is over audit-frame
files (10th/15th days), not a continuous-archive climatology.

**Distribution/extreme distortion (pooled pixels, sample months):**
interpreting stored early moments as all-pixel moments also corrupts the
implied distribution. All-pixel median rate is 0 (98% zeros) vs
positive-conditional median 3.3–3.7 mm/h; all-pixel p90 = 0 vs
conditional p90 10.8–32.4 mm/h. Fraction of pixels ≥1 mm/h: 1.6–2.2% of
all-good pixels vs 91–93% of positive pixels; ≥10 mm/h: 0.22–0.45% vs
10.5–20.2%. Wet-pixel conditional statistics are legitimate quantities —
the bias is in *labelling* them as scene statistics for Jan–May 2025 and
then concatenating with the all-pixel statistics that follow.

## 3. DN=0 ambiguity (float>0 vs DN>0 producer population)

DN=0 mixes exact-zero floats with small positives below half a packing
step, `(0, step/2) = (0, 0.000763)` mm/h under the checker's rounding
model. Two bounds, very different in kind:

- **A priori (counts only):** if *every* DN=0 pixel hid a positive float,
  the float>0 mean would collapse toward `mean_pos·f` (hidden pixels add
  ≤ step/2 each to the sum — ≤0.6% of the positive sum in the example —
  but inflate the denominator up to 68×). Worst-case downward discrepancy
  = `mean_pos·(1−f)`: median 6.78 mm/h, range 4.26–13.61 mm/h over the
  144 early files. This bound is formally valid but empirically vacuous.
- **Realised (from stored-mean matching):** docs worked example file
  `s20250150000194…` (2025-01-15 00 UTC): n_all = 20,275,810,
  n_pos = 297,212, n_zero = 19,978,598, f = 0.01466; decoded
  mean_all = 0.12378, **mean_pos = 8.444381**, stored mean = 8.444230 —
  residual **−0.000151 mm/h = −0.099 packing steps** (absolute error vs
  mean_all: +8.320 mm/h). Across all 144 early files the residual
  stored − mean_pos(DN>0) has median +0.006 steps, p10 −0.098, p90
  +0.187, range [−0.167, +0.441] steps. Solving for the largest hidden
  count h whose maximum achievable float>0 mean still reaches
  `stored − tol` (tol = 1 step + 1 ulp): **h ≤ 86 pixels** in the example
  (≤0.029% of n_pos; ≤4.3×10⁻⁶ of n_zero); over early files
  h_max/n_pos median 0.034%, max 0.053%. Point estimate (hidden floats at
  step/4 average): h_est = 5.3 pixels in the example; median h_est/n_pos
  ≈ −1×10⁻⁶ over early files (i.e. ~0, noise-dominated), max 4×10⁻⁵.

**Decidable:** the realised float>0-vs-DN>0 mean discrepancy is
≤0.44 steps ≈ 0.0007 mm/h (≲0.01% of the wet mean) — five orders of
magnitude below the ×30–87 definition bias. DN0 hidden pixels **cannot**
explain the early-era stored means. Also decidable: in 101/144 early
files `stored_min < step/2`, which (under rounding) proves at least one
DN=0 pixel carried a positive float — so the producer's *minimum* was
taken over float>0, including sub-step DN=0 values (example:
stored_min = 0.000259 mm/h = 0.170 steps, while decoded min_pos = 1 step
= 0.001526 mm/h).

**Not decidable from quantized data:** whether the producer's mean/std
subset was coded as `float>0` or as `DN>0`. Both predict the same stored
mean within ≪1 step given the realised h ≈ 0; a split pipeline
(DN>0 for mean/std, float>0 for min) cannot be excluded from the archived
DN alone, though it would be a bizarre implementation. The exact hidden
count h, their summed rate, and the true float>0 mean beyond the ±tol
envelope interval are unrecoverable. If packing were truncation rather
than rounding, all half-step bounds above double; no conclusion changes.

## 4. Minimum field

Decoded facts (all 672 files): every file has DN=0 pixels in the <100
subset, so **decoded min_all = 0 in 672/672 files**; decoded min_pos =
smallest positive DN × step (DN = 1 in 582 files, 2 in 59, ≥3 in 31).

Stored behaviour by era:

| era | n | stored_min = 0 | stored_min < step/2 | stored_min < step | median stored_min | max |
|---|---|---|---|---|---|---|
| Jan–May 2025 (pos) | 144 | **0 (0%)** | 101 (70%) | 130 (90%) | 0.000288 mm/h (0.189 step) | 0.00304 (1.99 steps) |
| Jun 2025 | 32 | 11 (34%) | 24 (75%) | 28 (88%) | 0.000152 | 0.00279 |
| Jul 2025 onward | 496 | 269 (54%) | 431 (87%) | 477 (96%) | 0 (nonzero subset median 0.000354) | 0.00587 (3.85 steps) |

Within-envelope min classification is mostly `both` (early 123/144,
late 419/496) because 0 and 1 step lie within one envelope-step of each
other — per-file min definition is **not** DN-decidable. The aggregate
behaviour is nevertheless clear: early stored_min is never 0 and is
usually sub-step (smallest *positive float*, including DN0-hidden
values); from Jun 2025 it is exactly 0 in about half of files (smallest
float overall, zero whenever an exact-zero float exists; tiny positive
otherwise). **Usable signal: essentially none, in either era.** All
stored mins are ≤0.0059 mm/h — under 0.6% of the 1 mm/h rain threshold
and ~3 orders below scene means. Early min measures a sub-quantization
detection artifact (the smallest positive float among ~20M floats);
late min mostly encodes presence/absence of an exact-zero float.
Concatenating stored mins across the switch manufactures an apparent
drop of ~0.0003 mm/h (100% in relative terms, negligible absolutely).

## Bottom line

> Stored Jan–May 2025 RRQPEF means are wet-pixel (rate > 0) conditional
> means and overstate the all-good-pixel scene mean rain rate by **a
> median factor of ~55× (range 30×–87× per file; pooled monthly
> +4,700% to +6,800%)**, and stored std by ~6.2× (4.6×–7.7×). Plotting
> stored monthly means across mid-2025 invents a −6.28 mm/h cliff
> (−98%) of which −6.27 mm/h (99.8%) is pure definition change, flips
> the Jan–Jun 2025 trend from +0.005 to −0.77 mm/h/month, and biases a
> sampled-2025 pooled mean by +62%. The DN=0 sub-step ambiguity
> contributes ≤0.44 packing steps (≤0.0007 mm/h) — negligible against
> this. Stored minima carry no usable rainfall signal in either era.

Correction for any concatenated use: recompute mean/std/min from DN over
DQF=0, <100 mm/h pixels (all-good definition) for Jan–May 2025 files —
equivalently `mean_all = stored_mean × f` with
`f = n_pos/n_all` from DN counts — or restrict stored-field analyses to
Jun 2025 onward. Per-file corrected inputs are in `per_file.csv`.
