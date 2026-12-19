# External deployment investigation — 2025-05-21 GOES ABI L2 FHS (FDCC/FDCF) change

Retrieved 2026-12-19 (read-only research lane; writes only in this directory).
Repo: `/Volumes/Mac SSD/hypertrial/titanskies`

## Verdict (most likely)

**GOES-R Ground System software build DO.15.00.00, installed into operations 2025-05-21
at 1701 UTC for GOES-18 and 1731 UTC for GOES-19.** The two go-live minutes in the
corrected OSPO notice are exactly the two empirical FDCC minima cutoffs
(GOES-18 first zero slot 17:01; GOES-19 last correct slot 17:26, slots 17:31–17:51
missing, first zero 17:56). The ABI L2+ item in DO.15 that matches the observed
file-metadata flip is:

> "Implementation of creation, versioning, and distribution of algorithm packages (APs) and parameter packages (PPs)"

No FHS/FDCC-specific algorithm change is listed in DO.15. The most parsimonious
mechanism is therefore a **framework/writer/shared-library change bundled in DO.15**
(AP/PP creation/distribution and the associated product-write path), not a
documented FHS science-algorithm change. An unlisted FHS-specific CCR riding in the
same build cannot be excluded from public notices alone (see Runner-ups / Unknowns).

## 1. Local facts — independently verified (not assumed)

### 1a. Onset slots (existing evidence, re-read)

`evidence/onset-slots-may21.txt`:

- GOES-19 hour 17: `s20251411701173 powerMin 12.14 cnt 94`, 17:06 / 17:11 / 17:16 /
  17:21 / 17:26 all nonzero (11.5–17.1), then next object is
  `s20251411756173 powerMin 0.0 cnt 30`. Slots 17:31, 17:36, 17:41, 17:46, 17:51 absent.
- GOES-18 hour 16: last nonzero `s20251411656187 powerMin 46.39 cnt 1`;
  hour 17: `s20251411701187 powerMin 0.0 cnt 2` and every following hour-17 slot 0.0.

Local cutoffs are also frozen in code: `research/protocol.py`
`CUTS = {G18: 2025-05-21T17:01Z, G19: 2025-05-21T17:31Z}`, and
`research/results.py:39-40` states "May 21, 2025 cutoffs are 17:01 UTC for GOES-18
and 17:31 UTC for GOES-19. A GOES-19 delivery outage was reported from 17:30 to
17:53 UTC."

### 1b. File metadata flip (re-dumped this session)

`local-metadata-verification.json` (h5py dump of hourly FDCC files bracketing the cut):

- Pre: `G18 s20251411601187`, `G19 s20251411701173` —
  `algorithm_version = OR_ABI-L2-ALG-FHS_v01r00.zip`, `product_version = v01r00`,
  parm container `OR_ABI-L2-PARM-FHS_v01r00.zip, …-SEMISTATIC…, …-ANCILLARY…, …-AUXILIARY…` (all v01r00).
  Dynamic-input container still contains unresolved templates, e.g.
  `{com.env_type.values}{default:OR}_I_ABI-L2-AUX{com.scene_mode.values}{default:X-Mm }_G18_s{com.time_coverage_start_string.values}…`,
  `input_ABI_radiance_band_7 = OR_ABI-L1b-RADC-M6C07_…_c*.nc`, and
  `input_…_time_of_last_fire_data = null`, reflectance-band-2 = `null`, TPW = `null`.
  Minima correct: G19 17:01 power min 12.145; G18 16:01 power min 51.889.
- Post: `G18 s20251411701187`, `G19 s20251411801173` —
  **same** `OR_ABI-L2-ALG-FHS_v01r00.zip` / `v01r00` / same parm string, but dynamic
  container now concrete patterns, e.g.
  `OR_I_ABI-L2-AUXC-M6_G18_s20251411701187_e20251411703*_c*.nc`,
  new `input_ABI_L2_brightness_temperature_band_13_2km_data = OR_ABI-L2-CMIPC-M6C13_…`,
  new `input_ABI_L2_intermediate_product_reflectance_band_1_2km_data = OR_I_ABI-L2-CMIPC-M6C02_…`,
  renamed `input_ABI_L1b_radiance_band_7_2km_data = OR_ABI-L1b-RadC-M6C07_…`,
  `time_of_last_fire = OR_I_ABI-L2-FDCC-M6_…_c*.nc` (no longer null),
  TPW = `OR_I_ANC-TPW-TI_s*_e*_c*.nc`.
  **All three** summary minima become 0.0 (power, temperature, area) in both post files.

The all-three-minima → 0.0 pattern points at shared summary-statistics/write code
(minimum accumulators never updated from a 0 initialisation), not at FRP physics.

## 2. Primary external evidence (quote + URL + date)

### 2a. DO.15.00.00 go-live — corrected notice, issued 2025-05-21 1515 UTC

URL: https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1515.html
(saved: `MSG_20250521_1515.html/.txt`)

> "Update #3: This is a correction to the previous notification. This software release will go live today at 1701 UTC for GOES-18 and at 1731 UTC for GOES-19."
> "Topic: Install of DO.15.00.00 software build for GOES-18 and GOES-19"
> "Date/Time Issued: May 21, 2025 1515 UTC"
> "Product(s) or Data Impacted: GOES-18 & GOES-19 ABI L1b, ABI L2+, and SpWx L1b products"
> "Date/Time of Initial Impact: May 21, 2025 1701 UTC for GOES-18 and 1731 UTC for GOES-19"
> "On May 21, 2025, the DO.15.00.00 software update will be placed into operations on the GOES-R Ground System (GS)."
> ABI L2+: "Implementation of creation, versioning, and distribution of algorithm packages (APs) and parameter packages (PPs)"
> "Make permanent the changes promoted in PR.14.01, which includes: LSA & BRF algorithm updates and changes to the DQF definition; Updated LUT for Cloud Mask for GOES-19…; Updated DQFs for products produced by the COMP algorithm; GOES-19 updates for AOD coefficients and subpoint longitude; Distribution of intermediate data products needed by NCCF for generation of CONUS Sky Cover products"

Note: the ABI L2+ list contains **no FHS/FDCC/FDCF/fire item**.

### 2b. Notice chain (same messages, updated in place)

- Issued 2025-04-30 1315Z — https://www.ospo.noaa.gov/data/messages/2025/04/MSG_20250430_1315.html
  ("on schedule for an operational deployment on May 21, 2025"; identical change list).
- Issued 2025-05-05 1849Z, Update #2 appended — https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250505_1849.html
  > "This software release will go live today at 1701 UTC for GOES-18 & GOES-19 ABI L1b and SpWx L1b products and at 1731 UTC for GOES-18 & GOES-19 ABI L2+ products."
  This product-split timing was **superseded** by the 2025-05-21 1515Z correction
  (§2a, per-satellite timing). The observed G18 flip at 17:01 (an L2+ product)
  matches the corrected timing, not the split timing — a useful discriminator
  that the correction, not Update #2, describes what actually happened.

### 2c. GOES-19 delivery outage 17:30–17:53 UTC, 2025-05-21

URL: https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1818.html
(saved: `MSG_20250521_1818.html/.txt`; matches `research/results.py:39-40`)

> "Topic: GOES-19 ABI L1b All Bands and derived products delivered to PDA"
> "Date/Time Issued: May 21, 2025 1818Z"
> "Date/Time of Initial Impact: May 21, 2025 1730Z"
> "Date/Time of Expected End: May 21, 2025 1753Z"
> "Length of the Outage/Event: 0 Hrs 23 Mins"

This brackets the G19 1731Z switchover and explains the missing FDCC slots
17:31–17:51 in S3, with production resuming (in new form) at 17:56.
No equivalent G18 outage notice appears in the May 2025 index (G18 flipped
cleanly at 17:01 with no missing slots).

### 2d. PDA network update — postponed, ruled out as the flip cause

URL: https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1732.html (issued 2025-05-21 1732Z)

> "Update #1: The Planned PDA Network update activity at the NSOF OPS site has been postponed until tomorrow, May 22, 2025 @ 1400Z."

A network/distribution activity cannot change in-file NetCDF summary minima or
dynamic-input containers in any case; and it did not run on May 21.

## 3. Handover timeline — distinct from the processing deployment (ruled out)

- GOES-19 FHS reached **Provisional** maturity 2025-03-05 (PS-PVR); Read-Me dated
  2025-03-06: https://www.star.nesdis.noaa.gov/atmospheric-composition-training/documents/G19_ABI_FDC_ReadMe.pdf
  (local copy: `evidence/external-docs/G19_FDC_ReadMe.txt`).
- GOES-19 declared operational GOES-East **2025-04-07 1510 UTC** (replacing GOES-16,
  not GOES-18; GOES-18 has been GOES-West since 2023-01-04):
  https://www.ospo.noaa.gov/data/messages/2025/04/MSG_20250407_1510.html (saved);
  https://www.noaa.gov/news-release/noaas-goes-19-satellite-now-operational-providing-critical-new-data-to-forecasters
  (2025-04-07, saved as `noaa-goes19-operational-20250407.html`).

44 days before the flip, and GOES-18 (operational since 2023) flipped at the same
DO.15 minute — the handover explains why G19 FDCC exists operationally in May,
not why minima changed on 2025-05-21.

## 4. Documented FHS algorithm version change in 2025? None found for May

Constraint from files: `OR_ABI-L2-ALG-FHS_v01r00.zip` unchanged both sides.
Findings consistent with that constraint:

- DO.15 implemented AP/PP *creation, versioning and distribution* itself — i.e. the
  machinery that stamps these containers changed, while the FHS package version
  string was not bumped (packages are now distributed via CLASS
  `GRL2ALGPKG`, https://www.class.noaa.gov/search/GRL2ALGPKG — saved;
  collection page lists "Fire Hot Spot (FHS)" among L2 algorithm packages,
  but exposes no per-package hash/date in the fetched HTML).
- The next documented enterprise-label change is later: PUG Vol.5 v3.0
  (effective 2025-09-11) "Updated many product data fields and descriptions for
  enterprise algorithm updates and changes made through PR.15.01.00"
  (https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf;
  local text `evidence/external-docs/pug-vol5-v3.txt`, single `PR.15.01.00` hit in
  the revision table). PR.15.01 postdates May by months and is documented as a
  PUG/enterprise-description update — it cannot explain the 2025-05-21 flip.
- STAR/AWG FHS pages show no May–June 2025 deployment notice:
  https://www.star.nesdis.noaa.gov/goesr/product_land_fire.php (saved; generic
  algorithm description, no 2025 change log). Web searches (2026-12-19) for
  STAR FDC/AWG May–Jun 2025, `OR_ABI-L2-ALG-FHS` version history, and
  DO.15 release notes returned only the OSPO notices above and the POST-May
  items in this section.

Assessment: deployment was in the **framework/writer/shared-library layer**
(AP/PP stamping + product write/summary path) shipped inside DO.15, with the
FHS AP version string left at v01r00. Whether the FHS AP *payload* also changed
silently under the same v01r00 label is exactly what public notices cannot settle.

## 5. Negative searches (explicit)

OSPO monthly alert-message indexes retrieved in full and grepped
(`2025-04-include`, `2025-05-include`, `2025-06-include`, plus Jul/Aug/Sep 2025):

| index | FDCC | FDCF | FHS | "Hot Spot" | Fire/fire | DO.15 titles |
|---|---|---|---|---|---|---|
| 2025-04 | 0 | 0 | 0 | 0 | 0 | 1 (2025-04-30 notice) |
| 2025-05 | 0 | 0 | 0 | 0 | 0 | 2 (Update #2/#3 chain) |
| 2025-06 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2025-07/08 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2025-09 | 0 | 0 | 0 | 0 | 1 hit = "Firewall" (false positive) | 0 |

Caveat: indexes show titles only; bodies were fetched for every DO.15 title and
for all 2025-05-21 messages (12 that day; the only processing-relevant ones are
1515 DO.15, 1732 PDA-postponed, 1818 G19 outage).

Also negative: STAR land-fire product page (no change log); AWG web search
May–Jun 2025 (no FHS deployment item); `OR_ABI-L2-ALG-FHS` version search
(no v-change documented in 2025).

## 6. Runner-up explanations

1. **Unlisted FHS-specific CCR inside DO.15.** DO builds bundle many CCRs; the
   OSPO notice is explicitly "a summary of the changes users should be aware of".
   A silent FHS ingress-list change (new band-13 / band-1 inputs, time-of-last-fire
   self-reference) or summary-stat fix could have ridden along. Against: all three
   minima (power/temp/area) → 0.0 simultaneously, which smells like shared code;
   and local sibling research (`research/rainfall/`, `research/audit.py`) tracks
   other L2+ environmental products flipping at the same per-satellite cuts —
   breadth favours shared framework. (That breadth is local-study context, not
   independently re-verified in this lane.)
2. **PR.14.01 promotion side-effect.** DO.15 made PR.14.01 permanent (LSA/BRF,
   cloud-mask LUT, COMP DQFs, AOD). None of the listed PR.14.01 items is FHS, but
   the promotion touched common L2+ machinery in the same build. Indistinguishable
   from (1) without the DO.15 CCR list.
3. **PDA network update** — ruled out (§2d: postponed to May 22; distribution-layer
   activity cannot rewrite in-file minima/containers).
4. **GOES-19 operational declaration / provisional maturity** — ruled out (§3:
   Apr 7 / Mar 5, and G18 flipped too).
5. **Update #2 split timing (L2+ at 1731 for both satellites)** — superseded by
   the Update #3 correction; observed G18 17:01 L2+ flip falsifies the split.

## 7. What remains unknown

- The DO.15.00.00 CCR/change list for FHS and for the common L2+ writer/summary
  library; which component owns `minimum_fire_*` writing.
- Whether `OR_ABI-L2-ALG-FHS_v01r00.zip` payload (hash) changed on 2025-05-21
  despite the unchanged version string; same question for `PARM-FHS_v01r00`.
- Why pre-DO.15 dynamic containers contained unresolved `{com.…}` templates and
  nulls — i.e. whether DO.15's AP/PP implementation is the direct cause of the
  container-form change, or merely coincident with a writer replacement.
- Whether the zero minima were a known DO.15 defect, when it was recognised,
  and whether a later build (DO.15.03.00 / PR.15.01 era) fixed it — local files
  years later still show the behaviour under investigation, but that is outside
  this lane's scope.
- Precise cause of the 17:30–17:53 G19 PDA outage (presumed switchover symptom).
- Whether GOES-16 (in storage from April 2025) was ever on DO.15 — notices name
  GOES-18/19 only.

## 8. Exact questions for NOAA AWG / OSPO

Contacts named in the notices: ESPC Operations `ESPCoperations@noaa.gov`,
301-817-3880 (24x7); GOES-R product engineering
`goes-r.product.engineering.group@noaa.gov`; operational-declaration questions
to SPSD User Services `spsd.userservices@noaa.gov`. **Not sent in this lane.**

1. Please provide the DO.15.00.00 change/CCR list affecting ABI L2+ FHS
   (FDCC/FDCF) and the common L2+ product writer / summary-statistics code.
   Was any FHS-specific change deployed, beyond "creation, versioning, and
   distribution of algorithm packages and parameter packages"?
2. Did the payload/hash of `OR_ABI-L2-ALG-FHS_v01r00.zip` (and
   `OR_ABI-L2-PARM-FHS_v01r00.zip`) change on 2025-05-21 at 1701 UTC (G18) /
   1731 UTC (G19) while retaining the v01r00 label? If so, why was the version
   not incremented?
3. Which build/component writes `minimum_fire_radiative_power`,
   `minimum_fire_temperature` and `minimum_fire_area`, and did DO.15 change its
   initialisation such that minima are written as 0.0 whenever fire pixels are
   present (counts > 0)? Is this a known defect? In which build was/will it be fixed?
4. Pre-DO.15 FDCC files contain unresolved templates in
   `algorithm_dynamic_input_data_container` (e.g. `{com.env_type.values}…`) and
   null dynamic inputs; post-DO.15 files contain concrete `OR_…_c*.nc` patterns
   including new band-13 CMIPC, band-1 intermediate reflectance, `RadC` renaming,
   and a time-of-last-fire self-pattern. Is this container-form change the
   direct result of the DO.15 AP/PP implementation, and did the FHS algorithm's
   actual input dependencies change at the same moment?
5. Was the GOES-19 ABI L1b delivery outage 2025-05-21 17:30–17:53 UTC
   (MSG_20250521_1818) caused by the 1731 UTC DO.15 switchover, and were the
   missing FDCC slots 17:31–17:51 lost or merely delayed in PDA distribution?
6. DO.15 Update #2 advertised L2+ activation at 1731 UTC for both satellites;
   Update #3 corrected this to per-satellite 1701/1731 UTC. Which components
   (L1b, L2+ writer, AP/PP distribution) activated at which minute per satellite?
7. Which other ABI L2+ products had summary-statistic or dynamic-input-container
   changes in DO.15? Was the minima behaviour observed across L2+ products?
8. When was the zero-minima behaviour first reported internally/externally,
   and does PR.15.01.00 or DO.15.03.00 address it?

## 9. Files saved in this directory

- `MSG_20250521_1515.html/.txt` — DO.15 corrected go-live notice (2025-05-21 1515Z) [primary]
- `MSG_20250505_1849.html/.txt` — DO.15 Update #2 chain (split timing, superseded)
- `MSG_20250430_1315.html/.txt` — DO.15 first announcement (2025-04-30)
- `MSG_20250521_1818.html/.txt` — GOES-19 delivery outage 17:30–17:53Z
- `MSG_20250521_1732.html/.txt` — PDA network update postponed to May 22
- `MSG_20250407_1510.html/.txt` — GOES-19 operational declaration (Apr 7)
- `2025-04-include.*`, `2025-05-include.*`, `2025-06-include.*`, `2025-07-include.*`,
  `2025-08-include.*`, `2025-09-include.*` — OSPO monthly indexes (negative-search basis)
- `noaa-goes19-operational-20250407.html/.txt` — NOAA news release (Apr 7)
- `star-product-land-fire.html/.txt` — STAR AWG land-fire page (no change log)
- `class-GRL2ALGPKG.html/.txt` — CLASS L2 algorithm-packages collection page
- `local-metadata-verification.json` — h5py re-dump of pre/post FDCC files (§1b)
- `findings.md` — this file
