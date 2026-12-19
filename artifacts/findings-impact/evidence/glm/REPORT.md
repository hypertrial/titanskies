# #8 GLM `event_time_offset` — Provenance of [0,20], Consumer Census, Loss-if-Filtered

READ-ONLY re production code. All writes under this directory. Python via `scripts/run_python.sh`.
Protocol: `artifacts/findings-impact/protocol.md` (#8). Premises from Lane A
(`evidence/within/REPORT.md` §5/E4: monotonicity falsified, unsigned view mandatory) and Lane D
(`evidence/crossfile/REPORT.md` §3/D6: [0,20] falsified, packing [−5,20]) — not re-litigated;
this lane resolves provenance, consumers, and quantified impact. Exact counts below supersede
the 7-file pooled min (−2.249 s) with a 353-file frame (declared, §3).

## 1. Provenance verdict: packing-implied only; [0,20] is an undocumented user-side projection

**Verdict: `[0,20]` is NOT documented-as-valid-range anywhere searched. It is packing-implied
only in the weaker sense that the nominal 20 s filename window [s,e] invites the projection,
and no documentation source for "[0,20] as valid range" was found. The PUG, read whole,
contradicts [0,20].** Classification: *user-side assumption with no doc source* (not a PUG
documentation error — the PUG never states [0,20]).

### 1.1 PUG Vol.5 (v3.0 eff. 2025-09-11 and v2.5 — identical GLM time rows)

Verbatim (`pug_glm_excerpt.txt`, §5.32.6 Table 5.32.6-2, both versions):

> `event_time_offset  short  number_of_events = unlimited`
> `long_name  GLM L2+ Lightning Detection: event's time of occurrence`
> `standard_name  time`
> `_Unsigned  TRUE`
> `scale_factor  3.814756E-4  float`
> `add_offset  -5.0  float`
> `units  seconds since see note [2]`

`group_time_offset` ("mean time of group's constituent events' times of occurrence"),
`flash_time_offset_of_first/last_event`, and the `*_frame_time_offset` variables carry the
**same** `_Unsigned/scale_factor/add_offset` triple. **No `valid_range` row exists for any
`*_time_offset` variable** in either PUG version (contrast `event/group/flash_energy`,
`group/flash_area`: `_FillValue 65535`, `valid_range 0 65530` raw). `cell_methods` for
`event_time_offset` appears only inside `event_energy`'s row: "event_time_offset: point
(sensor pixels have 2 ms integration time)". So the only documented bounds are the packing
bounds: raw uint16 ∈ [0, 65535] × 3.814756e-4 − 5.0 = **[−5.0, +20.0000034]** (exact from the
float32 attrs read per file, §3).

The PUG actively warns against [0,20] (§5.32.5 Production Notes, verbatim):

> "The Level 1b and Level 2+ processing algorithms are executed at a cadence of once per
> second. The flashes for which processing has completed are included in the nominally
> 20.5 second products. This means that event, group, time stamp values may be prior to
> the nominally 20.5 second period associated with the particular product instance."

and §5.32 intro: "A Lightning Detection product contains a set of flashes … for a nominally
20.5 second period, corresponding to a nominal twenty 1.024 second blocks." The nominal
window itself is 20.5 s, not 20 s; the filename [s,e] span is 20.0 s. [0,20] matches neither
the documented packing bound nor the documented nominal period — it matches only the
filename span, which is how the user-side projection most plausibly arises.

### 1.2 ATBD (GOES-R GLM Lightning Cluster-Filter, v3.0 Jul 2012; `atbd_excerpt.txt`)

The ATBD defines the *internal* time representation, not a [0,20] product range:

> "The times for the groups and events linked to the parent/grandparent flash will be a
> delta time between the start of the flash (first event in the flash) represented by the
> number of GLM frames (2 ms) between the start of the flash and the start of the
> individual group or event."

(Operational files instead encode absolute seconds-since-product-start — `units` in files is
e.g. `seconds since 2026-01-15 06:00:00.000` = `time_coverage_start`; Lane A §5 confirms
flash first/last = min/max constituent event packed ±1 step, i.e. a common product epoch.)
The ATBD's buffering budget explains the leading tail quantitatively:

> "the LCFA uses 1 s for input buffering, less than 1 s for processing, and 1 s for output
> buffering. The LCFA has been allocated 4 s of the 20 s VAGL"

No [0,20] statement found in the ATBD text (grep over full text: `event_time_offset` absent —
the 2012 ATBD predates the product variable naming; `20 s` appears only as VAGL/latency).

### 1.3 Product guides / readmes

GOES-16/17 GLM Product Performance Guide (2018-11-21) §3.4.2/3.4.5 discusses timestamp TOF
correction and the unsigned-read procedure ("cast to an unsigned integer … before applying
scale_factor and add_offset") and lists `event_time_offset` as a "stealth unsigned variable";
§3.4.2 notes "time-order issues with L2 data event times … normally do not pose any major
problems". No valid-range [0,20] statement found. The GOES-17 provisional README (2018)
carries the same SUV table. Census limit: full-text greps were over the fetched ATBD text,
the PUG v2.5/v3.0 excerpts on disk, and search-result excerpts of the Performance Guide —
not every historical GLM readme revision.

### 1.4 TitanSkies own docs/code — CONFIRMED ABSENT

`grep -rn event_time_offset docs ingest shared lean tests scripts app src` → **no hits**
(exit 1). Specifically: `docs/GLM_VERIFICATION.md` (no time claim; energies diagnostic-only),
`shared/glm-contract-v1.json` (ID/parent/count closure only), `ingest/glm/reader.py`
(ID-only, signed int64 cast — see §4 register implication). The only exact-name hits in the
repo are in research (non-production) code: `research/pilot/lightning.py` reads
`event_time_offset`/`group_time_offset`/`flash_time_offset_of_*` through an **unsigned view**
with per-file scale/offset and **no [0,20] filter** (flash-bounds exploratory check only).
So [0,20] has no TitanSkies doc/code source either; it entered only as an unchecked
candidate invariant in the Lane D audit.

## 2. Consumer census

Exact name `event_time_offset` + GLM flash-filter practices. **Auth limits declared:**
GitHub code-search API returns **401** unauthenticated (verified live); grep.app API returned
a Vercel security-checkpoint page; Sourcegraph public stream search returned
`backend-missing` with `matchCount: 0` (unreliable — not treated as a zero-result census).
Exact-name coverage therefore rests on: direct raw-file fetches of the known ecosystem
(Satpy, glmtools, Earth2Studio), web search exact-name queries, and the searches below.
Absence claims are scoped to those surfaces (2026-12-19).

| Consumer | Surface inspected | Uses `event_time_offset`? | [0,20]/offset-range filter? | Class |
|---|---|---|---|---|
| NVIDIA Earth2Studio `GOESGLM` (`earth2studio/data/goes_glm.py`, fetched raw) | `_LEVEL_FIELDS["event"]["time"]="event_time_offset"`; timestamp = `time_coverage_start + offset`; event selection by absolute-time tolerance window | Yes (epoch+offset) | **No — explicitly guards the leading edge**: file discovery widened by `_GLM_FILE_DURATION=20 s` below `tmin` — "so detections at the leading edge of a tight tolerance window are not silently dropped" | operational-code (ML data source); demonstrated correct handling |
| glmtools (`deeplycloudy/glmtools`, `glmtools/io/glm.py` fetched raw) | xarray `decode_cf` (per-file scale/offset, unsigned fix for Oct–Nov 2018 DO.07 window); pre-2018 TOF correction adds to offsets; `convert_lcfa.py` carries the variables into gridded products | Yes | No offset-range filter found in either fetched file (grep: only TOF/unsigned handling + x/y subsetting) | scientific-code; demonstrated no-[0,20] |
| Satpy `glm_l2` reader (`satpy/etc/readers/glm_l2.yaml` fetched raw) | Reads **glmtools-gridded** GLMF products only; LCFA handler is a commented placeholder ("# glm_l2_lcfa - add this with glmtools"); `start_time`/`end_time` from coverage attrs | No (gridded vars) | No — no LCFA event filtering exists to apply it in | operational-code (gridded); latent only via glmtools (above: none) |
| AWIPS / NWS displays | TOWR-S Virtual Lab + Unidata docs: AWIPS carries **gridded** GLM tiles (Flash Extent Density, Minimum Flash Area, Total Optical Energy; 1-min L2 / 5-min L3 via SBN/LDM); Unidata (2023): LCFA point data "not yet available in AWIPS" | No (gridded) | No display-side offset filter; any offset handling sits in the producer-side gridding (GOES ground segment / former Texas Tech pipeline) — **not inspected** | operational; latent-plausible via producer gridding only |
| GSI-EnKF / WRFDA lightning DA (Kong et al. 2020 MWR; 2022 MWR; Lien et al. lineage) | Assimilates **FED** (flash extent density accumulated over windows) with graupel-mass/volume operators; QC = gross-error innovation check (>5σ ≈ 30 FED units discarded) + obs-error spec | No (FED, not events) | No offset QC; FED builders upstream are the latent path | scientific-literature/operational-prototype; latent via FED production |
| LMA-comparison & climatology literature (Carey et al. 2019; Bruning et al. 2017; GLM LJA studies) | Flash-rate comparisons on time/space boxes; filters are on **LMA** clustering (0.3 s/3 km) and LMA flash-area minima (discard <1–2 km flashes ≈ 1–3% energy), GLM flash counts/energy per box | Via glmtools/flash products | No offset-window filtering found in searched papers/abstracts | scientific-literature; no demonstrated [0,20] use |
| GLM L2+ gridded products (GLMF) producer | Not code-inspected (ground-segment internal); products are 1-min/5-min accumulations keyed by flash time | Unknown | Unknown — **the one uninspected path where a [0,20]-style cut could exist** | plausible-only |

No searched consumer filters `event_time_offset ∈ [0,20]`. The two direct LCFA readers
(Earth2Studio, glmtools) both reconstruct absolute time as epoch+offset with no clamping;
Earth2Studio's widening comment is effectively an in-the-wild acknowledgment that leading-edge
(negative-offset) detections are real and must not be dropped.

## 3. Data-loss quantification if [0,20] were applied (`glm_loss.py`, `glm_loss.json`)

Frame: **353 files** — 350 GOES-19 2026 `.cache/glm-audit/files` (doy015–353) + 1 GOES-19
2025-05-21 file (Lane D downloads) + 2 non-overlapping `glm-preflight` 2026 files.
5,671,936 events / 2,273,799 groups / 99,583 flashes. Unsigned packed decode with **per-file**
attrs: scale_factor/add_offset/`_Unsigned` identical in all 353 files
(3.814756e-4 / −5.0 / true for all time vars). Pooled decoded range **[−2.858, +19.863] s**;
raw uint16 ∈ [5615, 65175]; **0 events >20 s**; 1 event-energy fill (65535) in 5.67M.
(TitanSkies Lane D's 7-file pooled min −2.249 s is superseded by this frame's −2.858 s.)

| Loss under [0,20] filter | Pooled |
|---|---|
| Events dropped (t<0) | **3.57%** (202,606 / 5,671,936) |
| Groups dropped (all-neg ⟺ any-neg in sample) | **3.59%** (81,717 / 2,273,799) |
| Flashes touched (any event <0) | 4.07% |
| **Flashes lost entirely (all events <0)** | **2.20%** (2,192 / 99,583) |
| Event-energy lost (event-level filter) | 3.31% |
| **Flash-energy lost (flash-level filter, all-neg flashes)** | **1.63%** |

Structure of the negative tail (`glm_loss.json: neg_hist`): concentrated at the leading edge
— [−0.5,0): 131,716 (65% of negatives); [−1,−0.5): 60,199; [−2,−1): 10,487; [−5,−2): 204.
Density just before 0 ([−1,0): 191,915/s) is ~70% of the density just after ([0,1): 264,319)
and decays backwards over ~2 s — the signature of the PUG/ATBD mechanism (1 s clustering
cadence + buffering: flashes whose processing completes after the product boundary are
included whole). The trailing edge is comparatively sharp: [19,19.5): 85,609;
[19.5,19.8): 5,826; [19.8,20]: 149 (audit-350 subset probe in `glm_loss_stdout.txt` frame).

Characterization tests:
- **Early-trigger?** Negative = event time before `time_coverage_start` (units epoch), i.e.
  before the nominal file window — by the PUG mechanism these are events of flashes/groups
  completed-and-included after the boundary, not a distinct early-trigger population.
  Only **4.39%** of negative events attain their flash's minimum time: most negatives are
  non-first events of boundary-straddling flashes (4.07% of flashes touched vs 2.20% wholly
  negative) plus wholly-negative flashes. `flash_time_offset_of_first_event < 0` for exactly
  the 4.07% touched flashes — internally consistent.
- **Group coherence:** in all 353 files, mixed-sign groups = 0 (independently re-verified by
  a dict-based recount on sampled files): a group is either wholly negative or wholly
  non-negative; `group_time_offset < 0` fraction (3.594%) equals the all-neg group fraction.
- **By month (2026):** frac-negative 2.91% (Feb) – 4.43% (Dec, incl. preflight) — no
  seasonal structure beyond per-file variance (per-file range **0.25%–10.59%**).
  By hour strata (audit frame hours 00/06/12/18): 3.15–3.89%.
- **By energy class (pooled quartiles of decoded `event_energy`):** Q1 3.83% → Q2 3.67% →
  Q3 3.53% → Q4 3.26% negative — a weak gradient (negatives slightly lower-energy; hence
  energy loss 3.31% < count loss 3.57%).
- **Era:** the single 2025-05-21 file: 4.14% negative, min −1.455, max 19.478 — same
  phenomenon, same packing; n=1, declared. No era dependence detectable between 2025 and 2026.

## 4. Reconciled invariant (Lane A + Lane D)

> **True invariant (sample-bounded where stated):** under the mandatory uint16 view with
> per-file scale/offset, `event_time_offset` lies in the packing bound **[−5.0, +20.0000034]**
> by construction (exact, all files). Observed support over 353 G19 files (2025-05-21 +
> 2026 doy015–353) is **[−2.858, +19.863] s** with ~uniform per-second density on [0,19.5),
> a soft leading tail decaying from 0 to ≈−2.9 s (3.57% of events <0), and a sharp trailing
> falloff after ≈19.5 s (0 events >20 s). It is **not** a subset of [0,20], and it is **not
> monotone in array order** (353/353 files contain decreases, 150,405 total — events are
> parent-grouped, not time-sorted, Lane A). Negativity is group-coherent. Scales/offsets are
> constant across the frame; 2025 vs 2026 behaviour is indistinguishable on the one 2025 file.
> The observed support is a finite-sample conjunction, **not** a claim bound — only the
> packing bound is exact by construction; fitting [−2.86,19.86] as a claim would be the
> Landsat trap (Lane D §3).

**Register implication (no production edit made):** `ingest/glm/reader.py` reads IDs only via
signed int64 cast — correct for its ID-closure claim (both sides share the encoding), but any
future GLM time/geo/energy checker **must take the uint16 view first**; signed reading
manufactures ±25 s errors, strictly worse than the [0,20] error. If a time-range claim is ever
promoted, its range must be the packing bound (or UNKNOWN outside observed support), never [0,20].

## 5. Grade — resolving the Lane D "check this one" flag

**Overall: RESOLVED as a latent documentation trap, not a demonstrated consumer defect.**
[0,20] has no documentation source (PUG/ATBD/guides/TitanSkies: §1); the PUG explicitly
permits pre-window stamps. Worst-case loss if some uninspected producer-side step applied it:
3.57% of events, 2.20% of flashes entirely, 1.63% of flash energy — systematic at every
file's leading edge (every file has negatives; per-file up to 10.6% of events), but bounded
and small next to GLM's known detection-efficiency discrepancies (2–5× vs LMA).

| Axis | Grade | Basis |
|---|---|---|
| Operational | **Low, latent-plausible** | No operational consumer found applying [0,20] (AWIPS=gridded; Satpy=gridded; GSI-EnKF=FED). Latent path: producer-side GLMF gridding (uninspected). Earth2Studio demonstrates the opposite handling. Demonstrated harm: none found. |
| Scientific-literature | **Low latent; demonstrated ≈ none** | Assimilation/LMA/climatology users work on FED/flash-counts over ≥1-min windows with QC on innovations/area/energy, not offset. A hypothetical upstream [0,20] cut would bias flash counts −2.2% — second-order vs published DE debates. |
| Archival | **Moderate latent** | Any archive/verifier claim "decoded ⊆ [0,20]" is falsified on ~every nonempty file (353/353 here have negatives where events exist) and would UNSAT spuriously. TitanSkies production makes no such claim today (ID-only); risk attaches to future claims/checkers — mitigated by the §4 register rule (uint16 view + packing bound). |

## Evidence index (this directory)

- `REPORT.md` (this file); `glm_loss.py` / `glm_loss.json` / `glm_loss_stdout.txt`
  (353-file quantification; run: `scripts/run_python.sh artifacts/findings-impact/evidence/glm/glm_loss.py`)
- `pug_glm_excerpt.txt` (PUG v3.0/v2.5 GLM rows + Production Notes, verbatim)
- `atbd_excerpt.txt`; `consumer_raw/` (ATBD PDF+text, Earth2Studio `goes_glm.py`,
  Satpy `glm_l2.yaml`, glmtools `glm.py`/`convert_lcfa.py`, Sourcegraph attempt logs `sg*.txt`)
- Census date 2026-12-19; downloads ≈21 MB (ATBD PDF 10.3 MB rest <0.2 MB), under the 40 MB lane budget.
