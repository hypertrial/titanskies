# Lane A — Within-Product Unchecked Fields (FDCC std/outliers/fires/percent, RRQPE volume, GLM energies/times)

READ-ONLY re production code. All writes under this directory. Python via `scripts/run_python.sh`.
Protocol: `artifacts/next-frontiers-investigation/protocol.md` (frozen 2026-12-19).
Scout pilot: `artifacts/next-frontiers/evidence/within-product/REPORT.md` — overlap declared per section below.
Exact `Fraction` arithmetic throughout (float32 attrs via `Fraction(float(np.float32(x)))`, matching
`ingest/fire/decoder.py` / `ingest/rrqpe/reader.py` conventions).

## Sample frames and overlap declarations

| Task | Frame | n | Scout overlap |
|---|---|---|---|
| FDCC full recompute (`fdcc_full.py`) | fresh 2026 G19 pools `.cache/fire/fresh/*` (4 evenly spaced/pool dir, scout `may-2026/files` **excluded**), onset-hourly/narrow/onset G19+G18+G16 (`artifacts/goes19-power-minimum-investigation/evidence/`), external-sats/nc all | 185 files (59 fresh-2026, 88 boundary ±7d of DO.15, 32 pre-DO.15 incl. 2019/2021) | empty-probe 4 files only (declared) |
| FDCC scalar scan (`fdcc_scalar_scan.py`) | fresh stride-10 + all above pools, dedup by basename | 3,300 files | superset includes scout files; used only for encoding/nonzero searches |
| RRQPE local (`rrqpe_local.py`) | `.cache/rrqpe-audit/files` all scalar scan + 20 evenly spaced numeric-era full-DN tests | 672 + 20 | same cache as scout (declared overlap); definition picks are fresh evenly-spaced picks incl. files beyond scout's 6 numeric |
| RRQPE S3 boundary (`rrqpe_s3_boundary.py`) | noaa-goes19 listing + scalar probes, binary search day→slot in 2026 doy166–191 | 18 probes, 27.2 MB downloaded (≤60 MB budget) | fresh (no overlap) |
| GLM (`glm_full.py`) | `.cache/glm-audit/files` indices 0,50,100,150,200,250,349 | 7 files, 113,925 events / 50,742 groups / 2,209 flashes | indices 0/100/200 = scout files (declared); 50/150/250/349 fresh |
| FDCC percent joint (`fdcc_percent_joint.py`) | 8 targeted files (standard, M4×2, DQF255 discriminator, pre-DO.15, nonstandard-produced) | 8 files × 12 attrs | 3 files also in full sample (same frame, not scout) |

Decoder present/classification logic replicated from `ingest/fire/decoder.py` exactly:
Temp/Area packed present iff DN∈[0,65530] (fill 65535, invalid 65531–65534 excluded);
Power present iff finite, ≠−9 fill, ∈[0,200000]. Intervals: packed decoded±½step, DN-0
lower-clipped to `lo=0` (decoder lower-boundary branch), DN-65530 `hi=float32max`;
Power ±½ float32 ulp (valid-max → float32max). Contract populations are the
`fire-interpretation-v2` ones (Temp/Area Mask{10,30} DQF0; Power Mask{10,13,14,30,33,34} DQF0).

---

## 1. FDCC `standard_deviation_*` — population std; interval-box for Area; UNKNOWN at n≤1 / count mismatch

### Population vs sample (decisive)
Over count-consistent files with n>1 (stored per-quantity count == present count):

| Quantity | n files | stored vs population std | stored vs sample std |
|---|---|---|---|
| Temperature | 119 | median rel −7.5e-7, max |rel| 8.3e-4, max abs diff 0.022 K | median rel −5.1% |
| Area | 116 | median rel +0.34%, max |rel| 163% (decoded-point claim fails; see interval below) | median rel −2.6% |
| Power | 134 | median rel +2.2e-8, max |rel| 6.0e-7, max abs diff 4.4e-4 MW | median rel −4.7% |

Sample std is off by exactly the √(n/(n−1)) factor ⇒ **population std (÷n), full contract
population** (non-outlier-subset variant already falsified by scout; re-confirmed by the
population match here). Era split (consistent): pre-DO.15 / boundary / post all match at the
same scale (temp max rel 8.3e-4 / 6.2e-4 / 4.7e-4; power 7.8e-8 / 6.0e-7 / 5.0e-7). No DO.15 break.

### Interval-box variance claim (the decidable form)
Per pixel interval [lo_i,hi_i] as above. Sound outer variance interval from independent
sum/sumsq ranges (exact Fractions):
`mean∈[Σlo/n,Σhi/n]`, `Σx²∈[Σmin_sq,Σmax_sq]` (per-pixel sq range over its interval),
`Var∈[max(0, Qmin/n − max(mean_lo²,mean_hi²)), Qmax/n − min_possible(mean²)]`.
An achievable (inner) bound was also computed by endpoint fixed-point iteration
(min-variance: x_i←clamp(μ); max-variance: x_i←farther endpoint; multiple starts).
Stored std is accepted iff `[stored−hul−acc, stored+hul+acc]` intersects
`[√Vlo,√Vhi]` (hul = ½ float32 ulp of stored; acc only needed for Power, below), checked in
exact rational arithmetic by squaring (no float sqrt in the decision).

Results (count-consistent, n>1): **Temp 119/119 in outer and in achievable; Area 116/116 in
both; Power 116/134 in outer with hul only**, the 18 misses being 1–10 extra half-ulps
(max needed 10 half-ulps ≈ 5 ulp ≈ 6e-7 relative). Power needs a float32-accumulation term:
with `u=2^-24`, `γ_{n-1}=(n-1)u/(1-(n-1)u)`, `ΔVar = 2·γ_{n-1}·(Var+E[x]²)` (float32 sequential
sumsq/mean accumulation; Ê[x²] from decoded values) covers all 134/134 with ≥1.5× margin on
the worst file. Temp/Area need no acc term (packing half-steps 0.027 K / 30.5 m² dominate).
DN-65530 contract pixels: **0 in all 185 files** (all quantities) — the `hi=float32max`
branch never fires; guard UNKNOWN if it ever does. Area DN-0 pixels occur in 97/185 files.

Worst decoded-point Area case (interval claim passes, point claim would not):
G16 2021 file, n=2, one DN-0 pixel: stored 2008.49, decoded-pop 762.25 (rel +163%),
achievable interval [731.76, 2777.49], outer [0, 4000.67]. This is the DN-0 clipped
interval [0, decoded+½step]=[0,4030.49] doing exactly the work scout predicted.

### Count-mismatch guard (sentinel populations) — 13/185 files
- **Area +1 sentinel (3 files):** stored area count = present+1; exactly one eligible
  (Mask10/30, DQF0) pixel has Area DN=65535 (encoded missing) while Temp/Power are present.
  The internal area value exists (producer-side −9-style sentinel population known from the
  power-minimum investigation) but is not encoded ⇒ stored std/outlier/count over a
  population one pixel larger than the encoded present set. Probe: `fdcc_probe.json`.
- **All-quantity −k (10 files, all in onset pools):** stored counts = present−k (k=1..5)
  for Temp, Area and Power simultaneously (same k in 9/10). No file-visible feature
  distinguishes the excluded pixels (checked: missing/invalid other quantities, DN-0,
  mask 30, edge, spatial isolation, value extremes — `fdcc_probe.py`). Internal population
  excludes k encoded-present pixels for reasons not in the file.
- ⇒ Guard (mirrors existing `incomplete_population_reason` in `ingest/fire/observations.py:170`):
  **UNKNOWN whenever stored count ≠ present count for that quantity** (either direction),
  for std and outlier claims alike. Under the guard the std claims above are 119/119,
  116/116, 134/134 (with acc term).

### Singleton/empty encodings per era (scalar scan n=3,300; `fdcc_summary.json`)
Std encoding at stored count 0 / 1, by era×satellite (all three quantities near-identical):

| Stratum | count=0 | count=1 |
|---|---|---|
| pre-DO.15 (G16/G17/G18/G19, 2019–2025-05) | fill −999 (6/6 temp) | 0.0 (6/6 temp; area/power same pattern) |
| boundary ±7d | fill −999 (10/10) | 0.0 except area 2 fill / 2 tiny-positive of 10 |
| post-DO.15 G19 fresh 2026 | **NaN 535** (first 2026-09-01) but −999 in 13 onset-pool files | **mixed: 0.0 ×384, tiny positive ×64, −999 ×15** (fresh stride sample) |
| post-DO.15 G18 | −999 | mixed 0.0 / −999 / tiny-positive |

Empty-file NaN sub-era is only bracketed by the sampling gap (last −999 empty in scan
2026-06-02, first NaN empty 2026-09-01 — pools have no Jun–Aug FDCC empties; doy252
empty-probe NaN files are scout-overlap). Singleton post-DO.15 encoding is **not uniform
within a single era** (0.0 vs −999 vs ~1e-5 positives e.g. scout regression temp std
7.63e-06=2^-17). ⇒ **n≤1 ⇒ UNKNOWN unconditionally** (also covers the NaN-fill ambiguity);
additionally UNKNOWN if stored std is −999/NaN/non-finite at any n.

**Verdicts (Task 1):** population-std identity **supported** all eras; interval-box envelope
claim **supported** conditioned on count-consistency guard (Temp 119/119, Area 116/116,
Power 134/134 with accumulation term); decoded-point std claim for Area **falsified**
(median |rel| 0.34%, p95 17.6%). Claim statements/tolerances in register A1–A3 below.

### Lean/SMT sketch (scaled-int variance, no sqrt/float)
For packed quantities every decoded value and interval endpoint is a dyadic-friendly rational
(scale/offset are float32 rationals). Choose common denominator `D` (power of 2 covering
scale, offset, and lo=0); scaled pixel ints `Y_i = D·x_i ∈ ℤ`, likewise interval endpoints.
Python computes exact integer ranges `S∈[Slo,Shi]`, `Q∈[Qmin,Qmax]` (ΣY, ΣY²) and the var
interval endpoints scaled by `L` (lcm of denominators of Vlo/Vhi/ΔVar/(s±hul)²). Lean line:
`FDCCSTD1 <n> <L·Vlo> <L·Vhi> <L·(s-hul-acc)²> <L·(s+hul+acc)²>` → SAT iff intervals overlap
(integer compare), UNKNOWN iff a −1 token (n≤1, mismatch, DN-65530, fill) present.
SMT: same four integers as Int variables with two inequalities. For Power, endpoints are
float32 rationals — same construction with D=2^149-safe Python Fractions, scaled to ints by L.

---

## 2. FDCC outlier counts — Power=PUG supported; Area=km²-bug/count falsified vs PUG; Temp undecidable mechanism

Stored counts read at `ingest/fire/decoder.py:330`, unchecked. Candidate match rates below are
over **count-consistent** files (Temp/Power 175, Area 172 of 185; mismatch files go UNKNOWN
under the same guard as §1 — notably stored area outlier == stored count in **185/185** files
including mismatch files, i.e. the counter runs over the *internal* population).

| Quantity | Candidate (contract present, decoded point) | Match |
|---|---|---|
| Power | PUG [75,50000] MW, outside strict (`<75 or >50000`) | **175/175** |
| Power | file valid_range [0,200000] | 34/175 (empty files only) |
| Power | PUG inclusive-boundary variant (`≤/≥`) | 175/175 (no boundary-equal pixels discriminate) |
| Area | fileVR/PUG [4000,4×10⁶] m² strict or inclusive | 32/172 (empty only) |
| Area | **km²-bug [0.004,4] applied to m² values** (point) | **172/172** |
| Area | km²-bug + sentinel-as-outlier (stored−present>0) | 175/185 overall (172 consistent + 3 sentinel) |
| Temp | fileVR/PUG [600,1200] K | 41/175 |
| Temp | variable valid_range decoded [400, 65530·scale+offset≈3999.9] | **175/175** (trivially: present DN∈[0,65530] by construction) |

Interval-envelope forms (`certain_out ≤ stored ≤ certain_out+straddle`, §1 intervals):
Power-PUG 175/175, Area-km²bug 172/172, Temp-varVR 175/175; vs fileVR/PUG ranges Area 32/172,
Temp 41/175 — the envelope does not rescue the PUG ranges.

**Population discrimination:** contract vs all-fire-DQF0 vs contract-anyDQF present-population
sizes are *identical* in all 175 consistent Temp/Power files (0 files differ): non-contract
fire classes carry no present Temp/Area/Power values in this sample (e.g. probe file: 59/152
fire pixels missing all three). Population choice for outliers is therefore **undecidable from
counts on present pixels** (and harmless where equivalent); the claim pins the contract
population via the variables' `cell_methods` text (verbatim in register).

**Area mechanism undecidable:** "km² limits [0.004,4] compared against m² internal values"
and "counter literally stores the population count" both predict stored==stored_count on every
observed file (all internal areas ≫4 m²; DN-0 internal values ∈[0,4030] never observed ≤4).
Decisive evidence would be a file whose internal area value ≤4 m² (encoded DN-0 pixel with
internal ≤4) — none in 185 full + 3,300 scalar (stored==count 3,300/3,300). Either way the
**PUG/fileVR-range claim is falsified** (effect: every nonempty file, stored = full count,
1–463,240 m² values all counted outliers).

**Temperature mechanism undecidable (no discriminator exists in sample):** stored temp outlier
is **0 in 185/185 full files and 3,300/3,300 scalar-scan files** (fresh stride-10 of 31,545 +
all pre pools; zero nonzero anywhere). Threshold-grid search over contract values
(3,972 values, global span [400.11, 2695.47] K): any range with `lo≤400.11, hi≥2695.47` fits
175/175 (e.g. [0,4000], [400,4000], [0,10000]); [500,·] fits only 67/175, [600,1200] 41/175.
Feasible region is exactly `lo ≤ 400.11 ∧ hi ≥ 2695.47` (for stored=0 files). Candidates
varVR-decoded range / wider parm limits / dead counter remain indistinguishable; decisive
evidence = any file with stored temp outlier >0 (none found; would need S3-wide scalar scan
beyond local pools) or a contract temp pixel outside varVR-decoded range (impossible for
present DN). **PUG [600,1200] temp claim falsified** (134/175 consistent files have pixels
outside it, stored still 0).

**Verdicts (Task 2):** Power PUG claim **supported** (exact, 175/175; B3). Area vs
[4000,4×10⁶] **falsified** (B1); km²-bug/count mechanism **undecidable** between the two
mechanisms, both falsify PUG. Temp vs [600,1200] **falsified** (B2); positive definition
**undecidable** (feasible region above). Promotion form per scout §4#1 stands, with ranges:
Area R=[4000,4×10⁶] and Temp R=[600,1200] as the *stated assumption being tested* (expected
UNSAT), Power R=[75,50000]; guard UNKNOWN on count mismatch.

---

## 3. FDCC `fires_detected` + `percent_*` attributes

### fires_detected — DQF0 vs any-DQF RESOLVED (DQF0), one +1 exception
`cell_methods`: "good quality fire pixels only" (verbatim in register). Candidates over
Mask∈10–15,30–35: DQF0 count matches stored in 174/185 files; any-DQF in 173/185.
**Discriminator found in-sample** (no S3 needed):
`OR_ABI-L2-FDCC-M6_G19_s20251512001170...` (onset-narrow pool) has 93 fire-class pixels with
DQF=255 (DQF fill): stored=23 = DQF0 count, any-DQF=116. ⇒ **DQF0-only confirmed**; the
any-DQF definition is falsified by this file. (DQF255, not 1–5, is the discriminating class;
no file in sample has fire pixels with DQF∈1..5 — DQF0-vs-any-among-valid remains text-pinned.)
Conditioned on per-quantity count consistency (172 files): DQF0 matches **171/172**. The sole
exception is one M4 file (`s20261452250222`, may-a pool): stored 71 vs encoded DQF0-fire 70
(+1 internal pixel not encoded as a fire class; probe found no distinguishing encoded pixel;
the same file's DQF0 percent attr also implies 71). The other 10 mismatches are exactly the
−k count-mismatch files (§1) → UNKNOWN under the guard. Verdict: **supported 171/172 decidable
(1 UNSAT, effect size 1 pixel, M4 mode); DQF0-vs-any resolved by discriminator.** Exact-int
claim, no tolerance. Evidence would strengthen: M4-mode census (6 M4 files in sample: 1 mismatch).

### percent_* Mask/DQF attributes — fractions over internal produced count; numerators DQF0-restricted
Adjudicated model (8-file joint Mask×DQF probe, `fdcc_percent_joint.py`, + 185-file marginals):
- Values are **fractions** (factor 1, not ×100): e.g. standard file Mask good-fire attr
  3.5108205e-06 = 13/3,702,838 exactly.
- Denominator D = **internal produced count** = 3,702,838 for the standard 1500×2500 grid
  (= grid − internal off-earth 47,162), *not* always the encoded #(Mask≠40): in the M4 file
  #(Mask≠40)=3,703,308 and #(Mask∉{40,−99})=3,702,838 (470 off-earth pixels encoded −99);
  in the s20251482001180 file #(Mask≠40)=3,702,838 while #(Mask∉{40,−99})=3,386,588
  (316,250 produced pixels encoded −99) — attrs use 3,702,838 in both. D_enc equals internal
  D only when fill/off-earth encoding is lossless. (3 files in full sample have 5424×5424
  grids — D differs there; guard on shape.)
- Mask attr numerators: `#{Mask∈pair ∧ DQF=0}` (pairs 10/30, 11/31, 12/32, 13/33, 14/34,
  15/35). Discriminator file: good-fire attr implies 10 = DQF0-restricted count, not 53 total
  Mask10/30 (43 carry DQF255).
- DQF attr numerators: `percent_good_quality_fire_pixel_qf` = `#{DQF0 ∧ fire-class}`;
  `..._fire_free_land...` and invalid/bad/algorithm attrs = `#{DQF=k}` (k=1..5), all internal.
  Discriminator file (DQF255=345,000): all 12 attrs match this model exactly.
- Era tolerance: pre-DO.15 writer quantizes attrs to a 1e-7 absolute grid (%.7f):
  full-sample pre stratum Mask attrs within half-grid (±5e-8) 192/192 (using D_enc=D there);
  allowance = half grid + ½ float32 ulp (DQF large attrs: 150/160 within half-grid alone,
  residual ≤5.8e-8 consistent with float32 rounding after grid rounding). Post-DO.15: full
  float32 (½ ulp).
- **M4 anomaly:** in both M4 joint-probe files, DQF attrs for k=1,2,3,5 mismatch encoded DQF
  counts badly (e.g. dqf3 attr 0.9047 vs encoded fraction 0.5676; implied numerator
  3,349,975 vs encoded 2,101,824) while Mask attrs and DQF0 attr match. M6 files (6/6 probed)
  match all 12. ⇒ DQF1–5 percent attrs in M4 mode are **falsified as encoded** (internal-stage
  values); claim must UNKNOWN-guard M4 files for those attrs (mode is in filename/dataset_name).

**Verdicts (Task 3):** fires_detected DQF0 exact claim **supported** (171/172 decidable, 1 M4
exception). Percent model (internal-D denominator, DQF0-restricted Mask numerators,
DQF0∧fire numerator, fraction factor 1) **supported** for Mask×6 + DQF0 (joint probe 8/8
files, both eras with era tolerance) and for DQF1–5 in M6 (6/6); DQF1–5 in M4 **falsified**
(0/2). Promotion prerequisites: guard UNKNOWN when encoded fill/off-earth counts make D_enc≠D
ambiguous (Mask −99 or DQF 255 present and shape≠standard), when shape≠1500×2500 (D unknown),
and M4 mode for DQF1–5.

---

## 4. RRQPE `total_rain_volume` — uncapped good-rain sum; two era flips pinned

Long name: "sum of rainfall rate for good quality pixels where it is raining (>1 mm h⁻¹)"
(DQ0, DN≥656 at scale 0.00152602 — DN656 ⇔ rate>1 exactly; DN655 ⇔ 0.9995).

### Era classification (all 672 local files, scalar scan — scout cache, declared overlap)
| Class | n | Sensing span (first→last in cache) |
|---|---|---|
| numeric | 144 | 2025-01-15T00:00:19Z → 2025-05-15T18:30:21Z |
| −999 fill | 416 | 2025-06-10T03:00:21Z → 2026-06-15T18:30:22Z |
| NaN | 112 | 2026-07-10T03:00:20Z → 2026-10-15T18:30:20Z |

Local-cache transition gaps are 608.5 h and 584.5 h (≈25 days; cache is a 15th-day frame).
Numeric→−999 gap is consistent with the DO.15 switch (~2025-05-21) pinned by prior
investigations; **not re-bisected here** (sampling gap declared: exact flip inside
2025-05-15T18:30Z–2025-06-10T03:00Z window).

### −999 → NaN pinpoint (fresh S3, `rrqpe_s3_boundary.py`, 27.2 MB)
Binary search day→hour→slot over `ABI-L2-RRQPEF/2026/{166..191}` stopped at the protocol rule
(first flip + confirming pair):
- Last −999 slot: **2026 doy190 14:40:20Z** (`s20261901440207`), confirming 14:30 −999.
- Hours 15–16 on doy190 have **zero objects** (listing gap, `rrqpe_s3_listing_gap.json`).
- First NaN slot: **2026 doy190 17:00:20Z** (`s20261901700207`), confirming 17:10 NaN.
⇒ Writer change occurred inside the 2026-07-09 14:40Z–17:00Z outage window; adjacent existing
slots bracket it as tightly as the archive allows.
Era-marker reliability: `spatial_resolution` is "2.0km at nadir" on **both** sides (all S3
probes) — does **not** mark this sub-era (it marks DO.15 only, per scout). Corroborating marker
at the same boundary (S3 probes): `minimum_rainfall_rate` flips 0.0 (−999 side) → tiny positive
float (NaN side). The volume class itself remains the only certain marker; do not infer era
from resolution or from neighbouring scalars without the volume read.

### Numeric-era definition test (20 pre-DO.15 files, exact DN-histogram sums; `rrqpe_local.py`)
| Candidate | max |rel diff| vs stored | median |rel| | max |diff|/(n·step/2) |
|---|---|---|---|
| **uncapped good (DQF0) ∧ DN≥656** | **4.97e-5** | 8.3e-6 | **0.82** |
| capped good ∧ rate<100 (DN<dn100_min) | 23.5% | 1.14% | 4246× |
| positive good ∧ DN>0 | 2.13% | 1.19% | 163× |
| any-DQF ∧ DN≥656 | 35.3% | 19.2% | 2883× |
| good ∧ DN≥655 (≥0.9995) | 0.38% | 0.24% | 32× |

Envelope: `|stored − Σ_decoded| ≤ n·scale/2` (quantization) + float32 accumulation term
(IMERG-style over partial sums — not needed to pass this sample since worst ratio is 0.82 of
the quantization bound alone, but a production claim should carry the accumulation term as in
the existing RRQPE maximum envelope). DN≥65530 clipped pixels are included uncapped (their
decoded rate is a lower bound; internal values ≥ decoded — the observed diffs remain inside
the bound, so clipping was not binding in these 20 files; note as a guard consideration).

**Verdicts (Task 4):** uncapped definition **supported** (envelope, 20/20, max rel 5.0e-5);
capped/positive/any-DQF variants **falsified**. Era claims: numeric→−999 **supported as
bracket** (local gap, DO.15-consistent, exact flip not re-bisected); −999→NaN **supported to
the outage window** 2026-07-09 14:40–17:00Z. Fill/NaN eras ⇒ volume claim UNKNOWN (era defect
reported separately, as scout recommended).

---

## 5. GLM energies/times — envelopes supported with unsigned packed reading

Reader facts (`ingest/glm/reader.py`): production reader reads **only IDs/parents/scalar
counts**, casting to signed int64. Energies/times are not read at all. Packed energy/time
variables are int16 storage with `_Unsigned=true` (fill −1 signed = 65535 unsigned) — they
**must be viewed as uint16**: in file 1, 9,714/19,041 events have u16>32767 (signed-negative);
signed reading manufactures false misses (scout). ID matching is unaffected (both sides share
the encoding). Scales are **constant across all 350 local 2026 files**: event_energy
1.9024e-17, group_energy 9.9988e-17, flash_energy 9.99996e-16 (float32 attrs), all offsets
equal 2.8515e-16; time scale 0.0003814756 s/step at all levels. No energy fill/clip in sample:
event/group raw u16 = 0 count 0, =65535 count 0 in all 7 files (group max raw ≤23,268).

### Energy envelope (exact Fraction decoded sums, 7 files)
`bound_group = n_events·esc/2 + gsc/2`; `bound_flash = n_groups·gsc/2 + fsc/2`
(via stored group energies; via events `n_events·esc/2+fsc/2` also computed).

| Level | Pass | Worst |diff|/bound |
|---|---|---|
| group vs Σ decoded events | **50,742/50,742** | 0.996 |
| flash vs Σ decoded groups | **2,209/2,209** | 0.864 |
| flash vs Σ decoded events | 2,209/2,209 | 0.976 |

Median |rel| event→group 0.21–0.85% (scout files). Envelope is tight (worst ratios ≈1) ⇒
round-to-nearest packing of internal sums; claim is falsifiable and passes. Guard UNKNOWN if
any constituent raw u16 ∈ {0?,65535} clip/fill (65535=fill; 0 never observed — treat 0 as
clipped-interval widening or UNKNOWN; see register).

### Times (unsigned packed steps)
- Flash first/last: stored − min/max(constituent event packed) ∈ **{0,+1}** (first) and
  **{−1,0}** (last) for all 2,209 flashes — exact-packed matches ~99%, all misses exactly
  1 step, one-sided. Symmetric ±1-step claim **supported** (one-sided refinement also
  supported in sample; recommend ±1 for robustness).
- Group mean time: |stored − mean(event packed)| ≤ **3/4 step** in all 50,742 groups
  (median ≤½ step in 6/7 files; file 6 max exactly ½). ±1-step envelope **supported**.
- `event_time_offset` invariant characterization: NOT monotone in array order
  (124–702 decreases/file, max decrease 2,940–7,071 steps — events are parent-grouped, not
  time-sorted; **do not claim sortedness**). Range per file: u16 min 9,209–11,553,
  max 63,925–65,101 (decoded ≈ −1.5 s…+19.8 s against per-file midnight units with −5 s
  offset; 20-s L2 windows). No fill (65535) values in 113,925 events. Era dependence:
  none observable — all 350 local files are 2026 (doy015–353) with identical scales;
  pre-2026 behaviour untested (no local/S3 pre-2026 GLM samples taken; declared gap).

**Verdicts (Task 5):** group/flash energy envelopes **supported**; flash first/last ±1 step
**supported**; group mean ±1 step **supported**; monotonicity **falsified** (characterization
only). Consumer impact medium–high (primary science data) — highest-value promotions in Lane A.

---

## 6. Claim register (protocol template)

Template: `id | product | population (verbatim cell_methods) | claim | decidability | tolerance+derivation | Lean/SMT sketch | sample frame | verdict | effect if falsified | prerequisites`

**A1 | GOES FDCC temp std** | Temp std cell_methods: "area: standard_deviation (… good quality fire pixels with fire mask values of good_fire_pixel or temporally_filtered_good_fire_pixel only) where fire over land"; DQF0 via "good quality" | stored == population std (÷n) over contract present intervals | envelope | var-interval (§1) + stored ½ulp f32; temp packed half-step 0.0275 K dominates acc | `FDCCSTD1` scaled-int var line (§1) | 119 consistent n>1 (fresh+onset+external, all eras) + 3,300 scalar encodings | **supported** | ≤0.022 K diffs would falsify | UNKNOWN guard: n≤1, count mismatch, fill/NaN std |
**A2 | GOES FDCC area std** | as A1 (Area var) | stored population std over interval-box [DN-0: 0..dec+½step] | envelope | outer(achievable) var interval from Σ/Σ² ranges; DN-65530→UNKNOWN | `FDCCSTD1` (DN-space ints ×D) | 116 consistent n>1; 97 files with DN-0 | **supported** (point claim falsified: median |rel|0.34%) | up to 163% rel on n=2 DN-0 file if interval ignored | same guard + sentinel +1 files UNKNOWN |
**A3 | GOES FDCC power std** | Power std cell_methods adds mask 13/14/33/34 + adjacent-clear assumption | population std over contract present ±½ulp intervals | envelope | var interval + ΔVar=2γ_{n-1}(Var+E[x]²), γ from f32 accumulation (max needed 10 half-ulps) | `FDCCSTD1` with ΔVar scaled in | 134 consistent n>1 | **supported** | ~6e-7 rel slack needed beyond pixel intervals | same guard; acc term versioned |
**B1 | FDCC area outlier** | Outlier cell_methods: "…good_fire_pixel or temporally_filtered_good_fire_pixel whose values are outside valid measurement range only" | stored ∈[certain_out, certain+straddle] vs R=[4000,4×10⁶] m² | envelope-exact (int) | straddle band only; DN-0 interval straddles 4000 | `FDCCOUT1 certain straddle stored` | 172 consistent + 3,300 scalar (stored==count 3,300/3,300) | **falsified** (32/172; stored==stored_count everywhere) | every nonempty file UNSAT under PUG R — provider km²/count defect sealed | guard UNKNOWN on count mismatch (3 sentinel files would pass km²bug form) |
**B2 | FDCC temp outlier** | as B1 (Temp var) | stored ∈[certain,certain+straddle] vs R=[600,1200] K | envelope-exact | straddle vs [600,1200]; feasible positive-form region lo≤400.11,hi≥2695.47 | `FDCCOUT1` | 175 consistent; 3,300 scalar all-zero | **falsified vs [600,1200]** (41/175); positive definition **undecidable** (varVR/wide-parm/dead-counter) | 134/175 files UNSAT under PUG R | discriminator = any stored>0 file (none in 3,300) |
**B3 | FDCC power outlier** | as B1 (Power var, mask set + adjacent test) | stored == #{present contract outside [75,50000] MW} | exact-int (±½ulp boundary pixels in straddle band) | envelope form [certain,possible] vs [75,50000] also 175/175 | `FDCCOUT1` | 175 consistent | **supported** | — | guard UNKNOWN on mismatch; boundary-equal pixels counted in straddle |
**C1 | FDCC fires_detected** | "area: sum (… good quality fire pixels only) where fire over land" | stored == #{DQF0 ∧ Mask∈10–15,30–35} | exact-int | none | `FDCCFIRE1 stored count` int equality | 185 full (171/172 decidable match; discriminator DQF255 file; 10 guard-UNKNOWN; 1 M4 +1 UNSAT) | **supported** (DQF0 resolved) | 1-pixel UNSAT in 1/172 | guard UNKNOWN on any per-q count mismatch; M4 census desirable |
**C2 | FDCC Mask percent_* (×6)** | variable attrs (no cell_methods); Mask flag_meanings pairs | attr == #{Mask∈pair∧DQF0}/D_internal, fraction | envelope-exact | post: ½ulp f32; pre-DO.15: ½·1e-7 grid + ½ulp | scaled-int: `num·10^7 vs attr·D·10^7` ≤ tol·D·10^7 | joint probe 8 files 48/48; pre stratum 192/192 grid | **supported** | M4/off-earth-encoding files would UNSAT without D guard | UNKNOWN if Mask−99/DQF255 make D_enc≠D ambiguous or shape≠1500×2500 |
**C3 | FDCC DQF percent_* (×6)** | DQF flag_meanings | dqf0 attr=#{DQF0∧fire}/D; dqf1–5=#{DQF=k}/D | envelope-exact | as C2 | as C2 | joint 8 files: M6 6/6 all attrs; M4 dqf1–5 fail 2/2 | **supported (M6); falsified (M4 dqf1–5)** | dqf3 attr 0.905 vs 0.568 encoded in M4 | UNKNOWN-guard M4 for dqf1–5; D guard as C2 |
**D1 | RRQPE total_rain_volume (numeric era)** | "area: sum (… good quality pixels only) where rain"; long_name ">1 mm h⁻¹" | stored ≈ Σ rate over DQF0∧DN≥656 (uncapped) | envelope | ±n·scale/2 quantization (worst obs 0.82×) + f32 accumulation term | scaled DN ints: `|stored·L − (ΣDN·σ_L+n·ω_L)| ≤ n·σ_L/2+acc_L` | 20 pre-DO.15 files (max rel 5.0e-5); 672-file era scan | **supported** | capped variant off up to 23.5% (falsified separately) | UNKNOWN in −999/NaN eras (528/672 cached files); DN≥65530 clip note |
**D2 | RRQPE volume era marker** | — (scalar class) | numeric ≤2025-05-15T18:30Z (cache bracket); −999→NaN flip in 2026-07-09 14:40–17:00Z outage (last −999 slot 14:40:20, first NaN 17:00:20) | diagnostic-only (era classification) | slot-adjacent brackets; doy190 h15–16 zero objects | n/a (classification rule on stored scalar) | 672 local + 18 S3 probes 27.2 MB | **supported** (brackets as stated) | using spatial_resolution as marker would misclassify the −999/NaN sub-era | exact numeric→−999 flip needs S3 bisection in 2025 gap (not done; 608 h bracket) |
**E1 | GLM group/flash energies** | group_energy cell_methods "sum"; flash likewise (constituent sums) | |stored_group−Σdecoded_events| ≤ n·esc/2+gsc/2 (resp. flash via groups) | envelope | triangle bound on round-to-nearest packing, exact Fraction (u16 view!) | scaled-int per aggregate: diff_L ≤ bound_L | 7 files: 50,742 groups, 2,209 flashes (worst ratios 0.996/0.864) | **supported** | worst ratio ≈1 ⇒ tight; signed reading falsifies spuriously | UNKNOWN if constituent raw u16=65535 (fill) or group raw clip; reader must add u16 view |
**E2 | GLM flash first/last times** | flash_time_offset_of_first/last_event long_names | stored ∈ [min−1, min+1] steps (obs {0,+1}/{−1,0}) | envelope | ±1 packed step (3.814756e-4 s), unsigned | int diff ≤1 | 2,209 flashes, 7 files | **supported** | 1-step misses ~1% if exact claim used | u16 view; guard fill |
**E3 | GLM group mean time** | group_time_offset cell_methods "mean (times of occurrence of group's constituent events)" | |stored − mean(event packed)| ≤1 step | envelope | ±1 step (obs max 0.75) | int: |n·stored−Σ| ≤ n | 50,742 groups | **supported** | — | u16 view |
**E4 | GLM event_time_offset array** | event_time_offset (point times) | characterization only: u16 range/min/max per file, no fill; **not monotone** | diagnostic-only | — | — | 113,925 events / 7 files; scales const ×350 files | **falsified if claimed monotone** (124–702 decreases/file) | sortedness assumption would UNSAT | pre-2026 era untested (declared gap) |

## Evidence index (this directory)
- `fdcc_full.json` (185-file full recompute), `fdcc_full.py`; `fdcc_summary.json/.txt`, `fdcc_summarize.py`
- `fdcc_scalar_scan.json` (3,300 files), `fdcc_scalar_scan.py`; `fdcc_probe.json/.py` (mismatch/sentinel/discriminator pixels)
- `fdcc_percent_joint.json/.py` (8-file joint Mask×DQF), `percent_summary.json`, `fdcc_percent_fix.py`
- `rrqpe_local.json/.py` (672 scan + 20 definition tests); `rrqpe_s3_boundary.json/.py` (18 probes), `rrqpe_s3_listing_gap.json`
- `glm_full.json/.py` (7 files exact envelopes/times)
