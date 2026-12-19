# Execution Verification Verdict — Amended GOES-19 Power-Minimum Report

**Scope executed:** Items 1–5 as assigned. All reruns were executed fresh in this
session (`scripts/run_python.sh …`, output to `/tmp/v-*.json`); stored artifacts
were compared byte-for-byte where applicable. No report/evidence/production file
was edited by this verifier. Scratch outputs: `/tmp/v-may.json`, `/tmp/v-sep.json`,
`/tmp/v-count.json`, `/tmp/v-audit.json`, `/tmp/v-reg.json`, `/tmp/v-synth.json`,
`/tmp/v-s8.json`, `/tmp/v_trace.py`.

## Per-item verdicts

| Item | Verdict |
|---|---|
| 1. Fresh recounts + count_power_minima + audit_goes_window reruns | **PASS** |
| 2. Capture spot-checks by execution (regression, synthetic, S8) | **PASS** |
| 3. Amended claims vs `traceability.json` (independently recomputed) | **PASS** |
| 4. `git status --porcelain` clean | **PASS** |
| 5. Remaining untraced claims / internal inconsistencies in full `report.md` | **FAIL (minor, non-material exceptions only — see §5)** |
| **Overall** | **PASS** — every execution-checked number in amended §§1, 3, 4 (including the three amended items: 5 area disagreements, ≥99.646% / ≤0.354% bounds, 306 capture records) reproduces exactly. Item 5 exceptions are wording-scope issues that do not change any headline number or hypothesis verdict. |

---

## Item 1 — Reruns: PASS

Commands executed:

```sh
scripts/run_python.sh artifacts/goes19-power-minimum-investigation/recount.py \
  --start 2026-05-25T00:00:00Z --end 2026-05-31T23:59:59Z --out /tmp/v-may.json \
  artifacts/goes19-power-minimum-investigation/evidence/fresh-may-merged-report.json
scripts/run_python.sh artifacts/goes19-power-minimum-investigation/recount.py \
  --start 2026-09-01T00:00:00Z --end 2026-11-30T23:59:59Z --out /tmp/v-sep.json \
  artifacts/goes19-power-minimum-investigation/evidence/fresh-sepnov-merged-report.json
scripts/run_python.sh scripts/count_power_minima.py \
  artifacts/goes19-power-minimum-investigation/evidence/fresh-may-merged-report.json
scripts/run_python.sh scripts/audit_goes_window.py \
  --start 2026-09-01T00:00:00Z --end 2026-11-30T23:59:59Z --out /tmp/v-audit.json \
  artifacts/goes19-power-minimum-investigation/evidence/fresh-sepnov-merged-report.json
```

Both fresh recount outputs are **byte-identical** to the stored
`evidence/recount-may-fresh.json` / `evidence/recount-sepnov-fresh.json`
(`diff` empty), the count output is identical to
`evidence/count-power-minima-fresh-may.json`, and the audit output is identical
to `evidence/audit-goes-window-fresh-sepnov.json`.

### May 2026 (fresh) — recomputed vs report §1

- Slots: expected 2016, covered 2016, missing 0, duplicateSlots 0,
  keyScanStartMismatches 0; inputs discovered/usable 2016, errorRows 0.
- **Power:** nonemptyBoth **1947**, reportedZero **1947**, calculatedZero **0**;
  empty 69 (emptyReportedDistribution `{"0": 69}`, raw `{"0.0": 69}`);
  rawMinimaWhenNonempty `{"0.0": 1947}`; recomputed minima
  min **12.77951717376709**, median **24.3780517578125**, max **134.75164794921875**
  MW (report: 12.78–134.75, median 24.38 ✓).
- **Temperature:** nonemptyBoth 0, reportedZero 0, calculatedZero 0 (reported
  minima excluded as out-of-range, hence absent); missingReportedNonempty 1904;
  empty 112 (raw `{"0.0": 112}`); rawMinimaWhenNonempty `{"0.0": 1904}`
  (report: 1,904 nonempty, raw all `0.0` ✓).
- **Area:** nonemptyBoth 0, reportedZero 0, calculatedZero 0;
  missingReportedNonempty 1904; empty 112 (raw `{"0.0": 112}`);
  rawMinimaWhenNonempty `{"0.0": 1858, "-9.0": 46}` (report ✓ exactly).
- Mode split (power): M4_G19 nonempty_both 2 / reported_zero 2 / calc_zero 0
  (rows 2); M6_G19 1945 / 1945 / 0 (rows 2014). Sum 1947 ✓.
- `count_power_minima.py` rerun: `{"scans": 2016, "withoutEligibleReadings": 69,
  "unavailableOrInconclusive": 0, "comparable": 1947, "reportedZeroMinima": 1947,
  "calculatedZeroMinima": 0}` — identical to stored artifact and to report §1.
  Power crosstab contains only UNSAT rows (1947 present/present + 69 absent/present),
  so comparable ≡ nonempty_both (gate inertness ✓).

### Sep–Nov 2026 (fresh) — recomputed vs report §1

- Slots: expected 26208, covered 26125, missing **83**, duplicateSlots 0,
  keyScanStartMismatches 0; inputs discovered/usable 26125, errorRows 0.
- **Power:** nonemptyBoth **23370**, reportedZero **23370**, calculatedZero **0**;
  empty 2755 (reported `{"0": 2755}`, raw `{"0.0": 2755}`);
  recomputed minima min **12.023538589477539**, median **27.687923431396484**,
  max **1304.5697021484375** MW (report: 12.02–1,304.57, median 27.69 ✓;
  no recomputed zero, smallest >> ±ULP tolerance ✓).
- **Temperature:** nonemptyBoth 0 / reportedZero 0 / calculatedZero 0;
  missingReportedNonempty 21204; empty 4921 (raw `{"0.0": 4921}`);
  rawMinimaWhenNonempty `{"0.0": 21204}` (report: `0.0` in 21,204/21,204 ✓).
- **Area:** nonemptyBoth 0 / reportedZero 0 / calculatedZero 0;
  missingReportedNonempty 21194; empty 4931 (raw `{"0.0": 4921, "-9.0": 10}`);
  rawMinimaWhenNonempty `{"0.0": 20925, "-9.0": 269}` (report ✓ exactly).
  (Cross-check on the merged report rows: 279 raw-`-9.0` area rows total =
  269 nonempty + 10 empty, all verification UNKNOWN.)
- Mode split (power): M4_G19 nonempty_both **4** / reported_zero **4** /
  calc_zero 0 (rows 7); M6_G19 **23366 / 23366 / 0** (rows 26118).
  Report (“M4 mode: 4/4 nonempty reported-zero; M6: 23,366/23,366”) ✓.
- Worst-case bounds over the 83 missing slots, recomputed:
  reported-zero lower bound = 23370/23453 = 0.9964610071… = **99.6461%**;
  calculated-zero upper bound (all 83 missing assumed nonempty calculated-zero)
  = 83/23453 = 0.00353899… = **0.3539%**. Amended report text
  (“reported-zero ≥ 99.646% and calculated-zero ≤ 0.354%”, §1; “≥ 99.646%”, §7 H5)
  is correct at the quoted precision ✓.
- `audit_goes_window.py` rerun is byte-identical to stored artifact and matches
  report §1 exactly: temperature compatible 16218 / contradictory 0 /
  inconclusive 4986 / noEligibleReadings 4921; area 20113 / 0 / 1081 / 4931;
  power 0 / 23370 / 0 / 2755; coveredSlots 26125, missingSlots 83, failedRows 0 ✓.

No discrepancy found in Item 1.

## Item 2 — Capture spot-checks by execution: PASS

### 2a. Regression file (fresh May download)

`forensics.py sample .cache/fire/may-2026/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc`

- sha256 `63b8c63e315f15def5ba14592ec51e400de6d2cc161908edf168e4a587bdeb01`
  (matches report §1/§2 pinned `63b8c63e…b01` and `evidence/regression-sample.json`).
- Power: reported minimum **`0`**, recomputed minimum **`4274433/65536`**
  (= 65.22267150878906 MW), reported count 1 / recomputed count 1,
  verification **UNSAT** (reduction `aggregate`), `excludedStatistics` {} ✓.
- Power `withoutMinimum`: **SAT / witness-pairs**, checkedStats [mean, maximum] ✓.
- `reader_agreement`: all true for temperature, area, power
  (`counts_agree: true`, `reported_counts_agree: true`; prod and independent
  minima identical Fractions, e.g. power `4274433/65536` both) ✓.
- Temperature/area reported minima are null with excluded raw `0.0`
  (out_of_range); recomputed 649.3026074022055 K / 7658.79997253418 m², as in §2.
- Fresh run is **exactly equal** (`==`) to stored `evidence/regression-sample.json` ✓.

### 2b. Synthetic true-zero singleton

`forensics.py sample evidence/synthetic/synthetic-truezero-singleton.nc`

- Power: reported minimum `0`, recomputed minimum **`0`**, count 1/1,
  verification **SAT / witness-pairs**, withoutMinimum SAT ✓ (genuine zero passes).
- `reader_agreement` all true ✓.

### 2c. S8 file (`…s20262442336171…`, area raw −9)

Fresh counterpart located by execution at
`.cache/fire/fresh/week-01/files/OR_ABI-L2-FDCC-M6_G19_s20262442336171_e20262442338544_c20262442339139.nc`
(sole match under `.cache/fire/fresh/week-*/files/`).

- sha256 (shell `shasum -a 256`):
  - fresh `.cache/fire/fresh/week-01/files/…` =
    `993c312ae43b7a0110b60dbe47ee7994ce57462a5e5856daa93635306bf52565`
  - sibling `../titanskies-data/goes19/week-01-2026-09-01/files/…` = **identical** `993c312a…52565`
  - `evidence/sample-captures.jsonl` entry for this name (stratum `S8_area_raw_minus9`):
    `sha256_report_row` and `capture.sha256` = **identical** `993c312a…52565` ✓✓
- `forensics.py sample` rerun **on the fresh path**:
  - Area: reported count **6** vs recomputed count **5**; area raw minimum
    **`-9.0`** in `excludedStatistics` (reason out_of_range, range 4000–4000000) ✓
    (matches report §3/§4 “5 of 306” entry and traceability list).
  - Power: reported minimum `0`, recomputed `5667339/262144` (21.619182586669922 MW),
    verification UNSAT/aggregate, `withoutMinimum` **SAT / witness-pairs** ✓.
  - `reader_agreement` all true (area prod count 5 = independent count 5;
    reported counts 6 = 6) ✓.
- Fresh-path `prod` vs stored sibling-path capture `prod`: all quantitative
  fields identical; the only differences are the source URL path
  (`.cache/fire/fresh/week-01/…` vs `../titanskies-data/…`) and the path-derived
  `evidenceDigests`. No quantitative discrepancy.

## Item 3 — Amended claims vs `evidence/verifier/traceability.json`: PASS

Each traceability section was **independently recomputed from its underlying
evidence** (fresh script in `/tmp`, not by re-running `make_traceability.py`,
which would overwrite the artifact). All sections reproduce exactly:

- **Sibling equality:** recomputed freshKeys 26125, siblingKeys 26125,
  onlyFresh 0, onlySibling 0, common 26125, **sha256Mismatches 0**,
  quantityOrVerificationDiffs 0 — identical to traceability
  `sibling_equality` and to report §1 (“26,125/26,125 keys, 0 SHA-256 mismatches,
  0 quantity/verification differences”) ✓.
- **Missing Sep–Nov slots:** expected 26208, covered 26125, **missingCount 83**;
  top dates recomputed **2026-09-22: 49**, **2026-10-12: 15** (next 2026-09-30: 3);
  full missing-slot list identical to traceability `missing_slots_sepnov` ✓.
- **Singleton census** (from `evidence/scalar-prepass-sepnov-sibling.jsonl`,
  26125 records recomputed):
  power singletons **3325**, minRawZero 3325, meanEqualsMax 3325 (0 exceptions);
  temperature singletons **4019**, minRawZero 4019, meanEqualsMax 4019;
  area singletons 4019, minRawZero 4009, meanEqualsMax 4009 — all identical to
  traceability and to report §4 (temperature 4,019 all raw `0.0`) ✓.
- **Power std relative errors** (systematic captures, recomputed):
  n=**196**, max **1.2418234794048899e-06** — matches traceability and report §4
  (max 1.2e-06) ✓. Median note: traceability stores the upper-middle order
  statistic `sorted[n//2]` = 2.0823342601257965e-07; the conventional median
  (mean of the two central values) is 2.064528603701589e-07. Both round to the
  report’s quoted **2.1e-07** at two significant figures, so report §4 stands;
  only the traceability field name “medianRelErr” uses the upper-median definition.
- **Saturated screen:** top-80 Sep–Nov files by reported power count (from the
  scalar pre-pass), Mask 11/31 pixels counted directly with h5py on the sibling
  files: filesScreened 80, **filesWithMask11Or31 0**, totalMask11Or31Pixels **0**
  — identical to traceability and report §3 (0/80) ✓.
- **Area count disagreements:** recomputed across
  `sample-captures.jsonl` (37) + `systematic-captures.jsonl` (262) +
  `addendum-may-captures.jsonl` (6) = 305 JSONL records: **exactly 5 entries**,
  identical (source, stratum, name, reported, recomputed) to the traceability
  list — sample S8 ×2 (6/5, 31/30), systematic ×1 (2/1), May addendum ×2 (8/7, 40/39).
  With the regression capture (area counts agree 1/1), this is the report’s
  amended “**5 of 306**” (§4) ✓. Power and temperature count disagreements in
  the same 305 JSONL records recompute to **0** each (plus regression agreement),
  supporting “306/306” for power/temperature counts ✓.

No discrepancy in Item 3 beyond the median-definition note above (no effect at
quoted precision).

## Item 4 — Git cleanliness: PASS

- `git status --porcelain` in `/Volumes/Mac SSD/hypertrial/titanskies` executed
  fresh: **empty output (0 bytes), exit 0** — identical to stored
  `evidence/verifier/git-status.txt` (0 bytes) ✓.
- `git check-ignore -v` confirms the bundle is ignored via `.gitignore:163:artifacts/`
  for both `report.md` and `evidence/verifier/traceability.json`; `git ls-files`
  lists no files under the bundle. The clean tree is therefore consistent with
  the bundle living under gitignored `artifacts/` ✓.
- (Re-checked after all executions in Items 1–3: still clean.)

## Item 5 — Full-report audit: FAIL (minor exceptions only)

`report.md` was read in full and its quantitative claims were checked against
the named artifacts in §12 and against spot recomputations from the captures,
pre-pass, merged reports, onset lanes, and traceability. The headline and
mechanism claims (§§1–4, 6, 8) all trace and reproduce. The following residual
exceptions were found; none changes any §1 number, the DO.15 onset bracket, or
any hypothesis verdict:

1. **§7 (H3) overstates std agreement over all 306 records.**
   Report: “`P0` reproduces all but the minimum in 306/306 capture records”
   (in a sentence enumerating “min+mean+max+count+std”).
   Correct scope: counts/means/maxima reproduce in 306/306 (verified Item 3),
   and power std reproduces in the systematic sample (229/229 “near” in
   `systematic-captures-summary.txt`; n=196 with recomputed std > 0 in §4),
   **but** the regression capture (one of the 306) has reported power std
   −999.0 and area std −999.0 vs recomputed 0.0 — as §2 itself states
   (“area/power std are −999.0 in this file”). The §7 sentence is therefore
   internally inconsistent with §2 for the std component; correct value:
   std agreement excludes the regression-file −999 fills (and singleton
   zero-variance cases handled by tolerance), i.e. not literally 306/306 for std.
2. **§5 monthly-hunt “every month” has one unfound sample.**
   Report: “0.0 from the June 2025 samples onward, every month through Apr 2026.”
   `evidence/onset-samples.jsonl` shows G18 **2026-01 result = None** (no file
   found within its tries) while every *found* Jun 2025–Apr 2026 sample for
   G18/G19 is 0.0 (G19 Jan 2026 found, 0.0). Correct statement: every found
   monthly sample from Jun 2025 through Apr 2026 is 0.0, with G18 Jan 2026 unfound.
3. **§5 GOES-16 end-of-production claim is not traced to a named artifact.**
   Report: “GOES-16 FDCC production ends after Apr 2025 (East handover)…”.
   `evidence/onset-samples.jsonl` traces only the sampling fact (G16 found
   Jan–Apr 2025; 16 tries/month unfound May 2025–Apr 2026). No artifact in the
   bundle (`external-deploy/findings.md` included, searched) states the
   production-end date or the East-handover reason. The quantitative sampling
   claim traces; the production-end/handover attribution does not.
4. **§1 missing-slot concentration wording (“UTC mornings”) vs traceability times.**
   Dates are correct (2026-09-22: 49, 2026-10-12: 15; 64/83), but
   `traceability.json` missingSlots for those dates include afternoon clusters
   (2026-09-22 16:30–17:25Z, 11 slots; 2026-10-12 16:00–16:05Z, 2 slots) in
   addition to the morning clusters. “UTC mornings” is imprecise; correct:
   concentrated on those two dates, in morning and late-afternoon clusters.
5. **§3 M4 “470 such pixels in one M4 sample file” is unnamed in the text.**
   The number traces by search (e.g. `sample-captures.jsonl` P4 whole-grid
   `n_zero=470`, mask-0 count 470, in `OR_ABI-L2-FDCC-M4_G19_s20262851040227_e20262851045028_c20262851045072.nc`
   and four other M4 records), and §12 indexes the captures file, but §3 does
   not name the file. Traceability-by-search only; evidence exists.

Everything else quantitative in §§2–6, 8 spot-checked against its named artifact
and found consistent, including (non-exhaustive): regression-file values and
whole-grid present count 1 (§2, `regression-dump/sample.json`, Item 2a);
systematic population claims P0/P1/P2/P3/P6 > 0 in 229/229, P4 = 0 in exactly 1,
P5 always 0 (recomputed from `systematic-captures.jsonl`); without-minimum SAT
229/229 systematic, 30/30 stratified-real, 5/5 May addendum (summaries/JSONL);
Source Cooperative census 3,996 scans, power 3,264/3,264 and temperature
2,604/2,604 nonzero (`sourcecoop-summary.json`); direct-sample examples
(e.g. G16 2019 power min 41.16810989379883, `per-file-table.json`); onset slots
G18 last-correct 16:56 min 46.39 / first-zero 17:01 and G19 correct through
17:26 min 12.18 / missing 17:31–17:51 / first-zero 17:56
(`onset-slots-may21.txt`: 12.38972473144531→46.39…, 12.183042526245117, 0.0 at 17:56);
2019 valid_range bracket 2019-07-25 (75–50,000) → 2019-07-29 (0–200,000)
(`timeline-valid-range-and-search-log.md` rows 3–4 + timeline-sample files);
empty-encoding Jun 2026 −999.0 vs Sep 2026 NaN (`empty-probe.json`, months
2026-06 ×2, 2026-09 ×2); Sep–Nov power std never −999 when nonempty
(recomputed from scalar pre-pass: 23,370 nonempty, 0 × −999.0);
temperature without-minimum UNKNOWN/none 37/262 (`systematic-captures-summary.txt`);
singleton-temperature examples below 600 K exist in captures
(e.g. recomputed 467.1875…, 594…598 K range members, with all reported stats
excluded out-of-range in `sample/systematic-captures.jsonl`).

---

## Overall: PASS

Items 1–4 PASS by fresh execution with exact numbers above. Item 5 is recorded
as FAIL only for the five minor wording/traceability exceptions listed there;
they do not affect the amended headline rates, the 5-of-306 area census, the
≥99.646% / ≤0.354% bounds, the capture spot-checks, or the DO.15 root-cause
conclusion. No claim in report §§1, 3, 4 requiring correction was found; the
§§5/7 sentences quoted in Item 5(1)–(2) should be narrowed as indicated if the
authors choose to amend further. This verifier made no fixes.
