# Verifier verdict — Next Frontiers Investigation bundle (adversarial, by execution)

Date: 2026-12-19. Repo: `/Volumes/Mac SSD/hypertrial/titanskies`.
Bundle: `artifacts/next-frontiers-investigation/` (synthesis `report.md` + lane evidence
`evidence/{within,goes,intl,crossfile}/`), protocol `protocol.md`.

Method: independent recomputation in scratch snippets under `/tmp` (`verifier_independent.py`,
`verifier2.py`–`verifier5.py`, run with `PYTHONDONTWRITEBYTECODE=1 scripts/run_python.sh`),
exact `Fraction` arithmetic for decoded FDCC/RRQPE values, SHA-256 hash checks of retained
bytes, and recounts from stored lane JSON. Lane scripts that write their JSON outputs in place
were **not** rerun in place. No report, lane evidence, or production file was edited; the only
repo write is this `verdict.md`.

## Overall: FAIL

Items 1, 2 and 5 pass (2 with stated limits). Item 3 fails on the FDCF trace and item 4 fails
because the synthesis contains one untraced headline claim (FDCF DO.15 minima), one stale
scout denominator (temperature outlier “25/27”), and two imprecise formulations (decoded-area
strictness and the FDCC percent denominator/“0 ulp” grouping). All other headline numbers
spot-checked below trace correctly.

| Item | Verdict |
|---|---|
| 1. Lane A spot reruns (FDCC std/outlier, RRQPE volume) | **PASS** (with caveats in §1) |
| 2. Lane D pipeline regression | **PASS** via alternative hash/oracle path, not a full rerun (see §2) |
| 3. Lane B/C headline traces (FDCF, Himawari, Landsat 9) | **FAIL** — 3a FDCF absent; 3b PASS; 3c PASS (traceability only) |
| 4. Synthesis traceability | **FAIL** — FDCF untraced, 25/27 stale, percent phrasing imprecise |
| 5. Clean tree | **PASS** |

---

## 1. Lane A spot reruns — PASS (caveats noted)

Decoder-eligible populations replicated independently: Temperature/Area present iff
DN∈[0,65530], contract Mask{10,30}∧DQF0; Power present iff finite, ≠−9, ∈[0,200000],
contract Mask{10,13,14,30,33,34}∧DQF0. Population std = ÷n over decoded points (plus the
lane’s interval-box check).

### 1a. FDCC population std (power + temperature)

**Regression file is a singleton — ineligible for a std test.**
`.cache/fire/may-2026/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc`:
n=1 for temperature, area and power alike; stored counts all 1; stored stds are
temperature `7.62939453125e-06` (=2⁻¹⁷), power `-999.0`, area `-999.0`. Under Lane A’s own
guard (n≤1 ⇒ UNKNOWN, within REPORT §1) this file cannot verify population std; anyone
citing it as a std PASS would be wrong. It is, however, a valid area-falsification probe (§1b).

**Eligible file 1 (fresh, from `fdcc_full.json` frame):**
`OR_ABI-L2-FDCC-M4_G19_s20261452250222_e20261452255023_c20261452255089.nc`
(count-consistent, mismatch 0/0):

- temperature: n=22, stored std `104.79170989990234`, recomputed population std
  `104.7971914`, rel diff `-5.231e-05`, abs diff `0.0054815` K; stored² inside outer
  interval (std outer `[104.499, 105.094]`) — **in envelope**.
- power: n=29, stored std `288.36083984375`, recomputed `288.3608677`, rel diff
  `-9.647e-08`, abs diff `2.78175e-05` MW; stored² is **outside** the raw outer interval
  and inside once the ½-ulp band is applied, and inside with Lane A’s float32-accumulation
  term (`γ₂₈=1.669e-06`, ΔVar=`0.680133`) — **in stated envelope** (hul-only miss is exactly
  the 18/134 phenomenon Lane A REPORT §1 describes).

**Eligible file 2 (largest consistent M6 in `fdcc_full.json`):**
`OR_ABI-L2-FDCC-M6_G19_s20251272001171_e20251272003544_c20251272004147.nc`
(`artifacts/goes19-power-minimum-investigation/evidence/onset-narrow/G19/`):

- temperature: n=280, stored `213.15406799316406`, recomputed `213.1547456`,
  rel `-3.179e-06`, abs `0.000677655` K — matches the stored lane row to all printed digits.
- power: n=335, stored `58.61494064331055`, recomputed `58.61494111`, rel `-7.895e-09`,
  abs `4.62787e-07` MW; lane row records stored-in-outer and stored-in-achievable both True.

Population (÷n), not sample (÷n−1), std is confirmed on eligible files; the sample-std
candidate would be off by √(n/(n−1)) (≈2–5% at these n), far outside the envelopes above.

### 1b. FDCC area outlier falsification logic

- Regression singleton: stored area outlier `1` == stored area count `1`; sole decoded area
  `7658.79997253418` m² (scale `60.97999954223633`, offset `4000.0`) — **>4000**.
- Fresh M4 file above: stored area outlier `22` == stored area count `22`, but decoded areas
  range `4000.0 … 139985.398979187` m² with **3 DN-0 pixels decoded to exactly 4000.0**.
  So “all decoded areas **>4000**” is **false** there; “all **≥4000**” is true.
- Recount of stored `fdcc_full.json` (185 rows): stored area outlier == stored area count in
  **185/185**; minimum decoded area over the 153 rows with area values is exactly **`4000.0`**.
  Scalar scan recount: **3300/3300** files with area outlier == area count, and temperature
  outlier == 0 in 3300/3300.
- Denominators (all recounted from `fdcc_full.json`): count-consistent subset = 172 files for
  area / 175 for temperature+power (185 − 13 count-mismatch). On the consistent subset:
  km²-bug `[0.004,4]`-on-m² candidate matches stored in **172/172**; documented
  `[4000,4×10⁶]` matches in only **32/172** (empty files); power PUG `[75,50000]` matches in
  **175/175**; temperature `[600,1200]` matches in only **41/175** (see §4 — the synthesis’s
  “25/27” is not this number). The falsification logic holds: every decoded area is ≥4000 ≫ 4,
  so both the km²-bug and a literal “counter = population count” predict stored==count on
  every observed file; the documented-range claim is falsified either way (Lane A REPORT §2,
  register B1: **falsified**).

### 1c. RRQPE volume (pre-DO.15 local file)

Independent pick `.cache/rrqpe-audit/files/OR_ABI-L2-RRQPEF-M6_G19_s20250150000194_e20250150009502_c20250150009588.nc`
(2025-01-15, numeric era): RRQPE scale=`0.0015260200016200542`, offset=`0.0`, derived rain
threshold DN≥656 (656⇔rate>1). Sum over DQF0∧DN≥656 (uncapped), n=267,333:

- recomputed Σ = `2561501.2`, stored `total_rain_volume` = `2561486`,
  diff = `-15.2003`, **rel diff = `-5.934e-06` < 1e-4 — PASS**;
  |diff| /(n·scale/2) = `0.0745` (well inside the quantization bound).
- Matches the stored `rrqpe_local.json` definition row for this file exactly
  (rel `-5.9341325e-06`); worst |rel| over the lane’s 20 stored definition rows recounted as
  **`4.9704169e-05`** ≤ the claimed `5.0e-5`. Era scan in the same file: numeric 144
  (2025‑01‑15→2025‑05‑15), −999 fill 416 (2025‑06‑10→2026‑06‑15), NaN 112 — consistent with
  Lane A REPORT §4.

## 2. Lane D pipeline regression — PASS via hash/oracle path (full rerun NOT executed)

**What was executed:** `changepoint_pipeline.py --help` (confirms the `regression` entry
point and that probe bytes are resolved from local cache only on MD5==ETag, else downloaded
into the lane `downloads/`), verification of `changepoint_regression.json`, SHA-256 hashing
of retained download files, and an independent stored-minima read of the FDCC pair.
**What was not executed:** the full `regression` run — it performs network listing/downloads
and rewrites `changepoint_regression.json`/`downloads/` inside the lane evidence directory,
which would violate the verifier’s write-only-`verdict.md` constraint. The task’s OR-branch
(hash-check) was executed instead.

- `changepoint_regression.json` brackets: FDCC
  `2025-05-21T17:26:17.3Z (A_pixelmin) → 17:56:17.3Z (B_zero-seeded)`,
  confirming 17:21/18:01; RRQPE `17:30:20.5Z (A_positive) → 17:50:20.5Z (B_all)`,
  confirming 17:20/18:00. Two-signal rule recorded **PASS** for both; slot-adjacent in the
  listing universe. These match the synthesis (“FDCC 17:26:17.3Z → 17:56:17.3Z; RRQPE
  17:30:20.5Z → 17:50:20.5Z”) exactly.
- FDCC boundary pair (in `evidence/crossfile/downloads/`, both **SHA match**):
  pre `…s20251411726173…` sha256 `be6a237b969e4cd3e9a128a60b4acd9c2e451b50fac89ab13678cb1f75f2fca8`;
  post `…s20251411756173…` sha256 `f4445a21edf4d0ec2cdad4f4476256df27d7826562977d76d529a043e4e7666e`;
  both `etag_eq_md5=true`, source `fresh-download`. Confirming pre (17:21) file also present
  and SHA-matching; confirming post (18:01) file is **not** retained in `downloads/`.
  Independent read of the pair: pre stored minima
  temperature `403.5993957519531`, area `1389.1541748046875`, power `12.183042526245117`
  (nonzero, `spatial_resolution` `2km at nadir`); post all three minima `0.0`
  (`2.0km at nadir`) — the flip is real on retained bytes, not only in JSON.
- RRQPE boundary and confirming pair files are **not** in `downloads/` (JSON source:
  `local-cache+etag-md5-verified`, `etag_eq_md5=true`, SHA-256 pins recorded for
  17:30 `9ef25636…` / 17:50 `acc372f1…`). Their SHA-256 values therefore could not be
  independently hash-checked from retained bytes in this bundle; the RRQPE bracket is
  trace-only from `changepoint_regression.json` + Lane D REPORT §1.1.

## 3. Lane B/C headline traces

### 3a. FDCF DO.15 pair — FAIL (no such evidence in Lane B)

`evidence/goes/reports/boundary_pairs.tsv` contains 11 product rows (ACHA, ACHA2KM, ACHP2KM,
ACHT, ACM, CTP, DSI, LVMP, LVTP, SST, TPW) and **no FDCF row**. Grep for `FDCF` over the
whole `evidence/goes/` tree (tsv, `data/boundary_pairs.json`, `data/analysis.json`, REPORT):
**0 occurrences**. Lane B REPORT §3’s verdict table likewise lists ACM/ACH/CTP/TPW/DSI/
LVMP/LVTP/SST — no FDCF, no FDCF minima test, no FDCF keys straddling 2025‑05‑21 17:31Z.
The only FDCF records anywhere in the bundle are Lane D’s 2019 conformance/timestamp samples
and a 2019‑07‑29 listing census (`audits_results.json`) — not a DO.15 boundary pair.

Therefore the requested verification (“entries for FDCF exist … minima 0.0 post vs nonzero
pre”) **cannot pass**: as stored, the claim is untraced. (Other products’ pairs do straddle
17:31Z as designed — e.g. mesoscale 17:00:55→17:54:25, CTP 16:56:17→17:56:17 — but none is
FDCF.)

### 3b. Himawari counts — PASS (internal consistency of stored records; no range-read rerun)

From `evidence/intl/himawari/sample_results.json` + `claim-register.json`
(`himawari-cmsk-counts-v1`, `himawari-cmsk-percents-v1`):

- 11 results (+2 recorded empty-prefix failures): for every file, class counts
  (0/1/2/3) sum to `23138460` == stored `TotalCloudMaskPixel` == `valid_0_3` == `not_fill`;
  `fill_-128 (7111540) + valid = grid 30250000`; `TotalPixel = 30250000 = 5500×5500` (11/11
  exact, grid semantics — the scout’s `TotalPixel==valid` alternative correctly recorded
  False in each file’s `exact` block).
- Percents recomputed from stored class counts over TCP: max |residual| over all 55 checks
  = **`3.115e-06` pp** (per-file maxima 1.27e‑06…3.12e‑06), inside ½ float32 ulp at 100 —
  denominators pinned as claimed.
- Totals reconcile: `total_range_bytes = 205773050` = Σ `fetched_union_bytes` = Σ
  `bytes_fetched_range`; requests `3144` = Σ per-file. Per-file fetched-union
  `12.648–23.327` MB; object sizes `227870122–366687110` bytes (see §4 minor correction).

### 3c. Landsat 9 — PASS as traceability only (no rerun, as instructed)

`evidence/intl/landsat9/port_audit.json` lists 4 scenes, each
`checker_status = SAT`, `reserved_nonzero = 0`, `provenance_verified = true`
(`supplier_content_md5`): LC09_L2SR_084082_20220730 (total 60,933,011),
LC09_L2SP_081244_20240730 (65,625,801), LC09_L2SP_091091_20251230 (60,699,681),
LC09_L2SR_059122_20261217 (66,518,311). `claim-register.json` entry
`landsat9-qa-v2-port` verdict “supported 4/4 SAT — PORT-READY” matches. Labelled
**traceability only**: QA_RADSAT bytes were deleted by Lane C after counting, so this
verifier did not (and from retained evidence cannot) rerun the checker.

## 4. Synthesis traceability — FAIL (specific corrections below)

Read `report.md` Executive verdicts + Register against the four lane REPORTs/JSON.
Correctly traced (spot-checked by execution above or by recount of stored records):
FDCC area 185/185 & 3300/3300 with consistent-subset 172 denominator; power outlier
175/175; `fires_detected` DQF0 171/172 (recount: sole exception M4
`s20261452250222`, stored 71 vs encoded DQF0-fire 70 — the same file used in §1a);
RRQPE volume 20/20 ≤5.0e‑5; the **2026‑07‑09** −999→NaN flip (last −999 slot
2026‑07‑09 14:40:20Z `s20261901440207`, first NaN 17:00:20Z `s20261901700207`, listing gap
hours 15–16 = 0 objects; `spatial_resolution` is `2.0km at nadir` on both sides in the
18 S3 probes — does not mark the sub-era); GLM **50,742/50,742** groups (recount:
8589+6766+3897+7601+10078+6781+7030 = 50742; 113,925 events, 2,209 flashes in Lane A’s
7-file frame); Lane D’s separate pooled GLM frame 154,692 events (recount of
`audits_results.json`: 6×2026 files + 1 fresh 2025‑05‑21 file; per-file minima down to
`-2.249179408478085`, frac<0 `2.71–7.61%` — synthesis “min −2.249 s, 2.7–7.6% negative”
correct, and correctly a different sample from 50,742); FDCC DO.15-day gap 283/288 with
missing slots {17:31,17:36,17:41,17:46,17:51}; ETag census 573 = 288+283 overlap keys
(0 changed) + 2 RRQPE sample keys; FDCC filename↔coverage↔creation 0.0 s on 8/8.

### Untraced / mismatched claims, with exact corrections

1. **FDCF DO.15 minima flip — untraced in this bundle.**
   Synthesis verdict 1: “Confirmed casualties: FDCC minima, **FDCF minima (identical flip,
   boundary pair in Lane B)**”; casualty map cites
   `evidence/goes/reports/boundary_pairs.tsv`; Register item 1 promotes an
   “FDCF fire contract extension — proven casualty”.
   **Correct value / status:** that TSV (and all of `evidence/goes/`) contains no FDCF row,
   key, or minima test (§3a). The FDCF casualty is **unsupported by the cited Lane B
   artifact**; it should be downgraded to “untraced — Lane B DO.15 pair evidence not in
   bundle” (or the missing pair records added by Lane B) before any “proven casualty”
   wording or register promotion relies on it.
2. **Temperature outlier “falsified 25/27” — stale scout denominator.**
   Synthesis verdict 2: “documented [600,1200] falsified **25/27**”.
   **Correct value:** Lane A’s confirmatory frame (185 full files) gives stored temperature
   outlier ≡ 0 in **185/185** full and **3300/3300** scalar files, with the documented
   `[600,1200]` candidate matching stored in only **41/175** count-consistent files, i.e.
   falsified in **134/175** (recounted by this verifier from `fdcc_full.json`, §1b).
   “25/27” occurs only in the scout pilot (`artifacts/next-frontiers/…`), superseded here.
   (Feasible-limits clause `lo ≤400.11 K, hi ≥2695.47 K` is correct as stated in Lane A §2.)
3. **Decoded-area strictness wording.**
   Synthesis verdict 2: “…indistinguishable … because decoded areas **never fall below
   4,000 m²**”. As a `≥` statement this is true; read strictly (`>4000`) it is false.
   **Correct value:** minimum decoded area is exactly **`4000.0` m²** (DN‑0, offset);
   3 such pixels in the §1a fresh file; global minimum over stored rows `4000.0`.
   The km²-bug-vs-count indistinguishability survives (all decoded ≫4 m²), but the precise
   statement is “never below 4000, attaining 4000.0”, and the 185/185 (all files) vs
   172/172 (count-consistent only, km² candidate) vs 32/172 (documented range) denominators
   must not be interchanged — the synthesis’s 185/185 and 172/172 uses are themselves correct.
4. **Percent-attribute sentence overgeneralises FDCC.**
   Synthesis verdict 3: “`percent_*` attributes are *fractions* **exact at 0 ulp32** under
   pinned denominators (**FDCC produced-pixel count 3,702,838**; ACH produced/non-fill;
   LAP total grid points)”.
   **Correct value:** for ACH/LAP the 0‑ulp statement is Lane B’s (0 ulp observed). For FDCC,
   Lane A §3 pins the denominator as the **internal** produced count (3,702,838 on the
   standard 1500×2500 grid), which the *encoded* produced count can differ from (M4 file:
   encoded 3,703,308 vs internal 3,702,838; another file 316,250 pixels encoded −99), with
   UNKNOWN guards; and pre‑DO.15 FDCC attrs carry a ±½·1e‑7 grid tolerance plus ½ ulp, not
   universal 0 ulp. The synthesis sentence needs that FDCC guard/tolerance qualifier.
5. **Minor: Himawari object-size range.**
   Synthesis verdict 3 / Lane C: “228–363 MB objects”.
   **Correct value from stored records:** `227,870,122–366,687,110` bytes =
   **227.9–366.7 MB** (decimal); the 363 MB upper end understates the largest sampled
   object (H9 2023‑10‑15, 366,687,110 B). The fetched range 12.7–23.3 MB/file is an
   acceptable 1‑dp rendering of 12.648–23.327 MB.

### Items checked and found absent / not claims of this synthesis

- “**707/707 `spatial_resolution`**”: no such string/claim exists in this bundle’s
  synthesis (grep: zero hits for `707/707`; numeric hits are unrelated floats in Lane B
  records). The only spatial-resolution claim in the synthesis — that it does **not** mark
  the 2026‑07‑09 volume sub‑era — is traced (§4 preamble). A 707/707 figure from the earlier
  RRQPE investigation is simply not imported here; nothing to trace or correct in `report.md`.
- “**3404-style numbers**”: no `3,404` claim exists in the synthesis (hits are unrelated
  float values, e.g. a cloud-top-height std, in Lane B deep records). Nothing to trace.
- “27/27” does not appear in the synthesis; the area denominator in the synthesis is the
  correct 185/185 (see correction 2 for where a stale 27‑denominator *does* survive, in the
  temperature clause).

## 5. Clean tree — PASS

At verification time (before writing this verdict): `git status --porcelain` in
`/Volumes/Mac SSD/hypertrial/titanskies` was **empty** and `git diff --stat` was **empty** —
no production files modified. The bundle is gitignored (`git check-ignore` →
`.gitignore:163: artifacts/`), so this `verdict.md` creation does not dirty the tree.
All verifier scratch output lives outside the repo (`/tmp/verifier*.py`, `/tmp/verifier*.txt`);
lane scripts were run only via `scripts/run_python.sh` with `PYTHONDONTWRITEBYTECODE=1`,
and `--help`/read-only checks only — no lane JSON or download was regenerated in place.

---

## Bottom line

Execution confirms Lane A’s FDCC population-std envelope, area/temperature outlier
falsifications (with the denominator corrections above), RRQPE uncapped volume, Lane D’s
FDCC bracket on retained hashed bytes, Himawari’s internal consistency, and a clean tree.
The bundle’s synthesis nevertheless **fails verification as written**: its FDCF DO.15
casualty (verdict 1, casualty map, Register item 1) cites Lane B evidence that does not
exist in the bundle, and its temperature-outlier “25/27” denominator is the superseded
scout pilot number (correct: falsified 134/175). Fix those two lines (and the §4.3–4.5
wordings) — do not promote FDCF or quote 25/27 — and the remaining headline claims stand.
