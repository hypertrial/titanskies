# Finding #3 — FDCC Outlier Counts: Mechanism Adjudication + Consumer Impact

READ-ONLY re production code. All writes under this directory. Python via `scripts/run_python.sh`.
Protocol: `artifacts/findings-impact/protocol.md`. Settled premises (not re-litigated):
Lane A (`artifacts/next-frontiers-investigation/evidence/within/REPORT.md` §2): area outlier ==
stored count in 185/185 full + 3,300/3,300 scalar; temperature outlier ≡ 0 (documented
[600,1200] falsified 134/175, feasible only lo≤400.11 K ∧ hi≥2695.47 K on Lane A values);
power outlier == PUG [75,50000] count 175/175.

**This lane's new evidence:** own local scalar scan (3,303 files, adds min/max per quantity),
S3 fresh hunt (39 files, 13 strata, 18,633,169 B downloaded ≤40 MB budget), DN-0 internal
bounds (9 min-target files + 8 small-n + 483 singleton files), power confirmation on 6 fresh
G18 pre-DO.15 S3 files, PUG/ATBD verbatim extraction, consumer census (GitHub exact-name ×3,
Satpy/goes2go/EE/PC direct inspection, web/literature exact-name search).

## Verdict summary

| Quantity | Mechanism verdict | Consumer (demonstrated) | Grade |
|---|---|---|---|
| Temperature | **Documentation mismatch** ([600,1200] falsified); positive mechanism **undecidable** (dead counter vs parm limits ≥ packing range — indistinguishable in principle on present pixels) | none found | operational/scientific/archival: **latent only** |
| Area | **Documentation mismatch** ([4000,4×10⁶] falsified); km²-bug vs literal-count vs internal-m²-limits **undecidable** (deciding observation named, §3) | none found (no `>0` filter anywhere in census) | **latent only** (latent operational impact would be total if a `>0` gate existed — none found) |
| Power | **Supported** = PUG [75,50000]; documentation mismatch confined to *file* `valid_range` attrs [0,200000] ≠ PUG table | none found | **negligible** (values correct; unused) |

---

## 1. What the documentation actually pins (PUG Vol.5 v3.0; Enterprise ATBD v2.7)

Verbatim extracts: `pug_atbd_definitions.txt` (script `pug_atbd_extract.py`). Sources already
in-repo under `artifacts/goes19-power-minimum-investigation/evidence/external-docs/`.

**Generic + per-variable definitions (identical phrasing for all three counters).**
PUG §4.6: *"include outlier counts, which are processed pixels who values are outside the
valid measurement range."* Table 5.20.6-2, each counter's `long_name`: *"number of pixels with
fire ‹quantity› reported whose value is outside valid measurement range"*, `cell_methods`
restricts to the good-fire (+ adjacent-clear for power) population *"whose values are outside
valid measurement range only"*. No numeric range is attached to the counter variables
themselves (no `valid_range` attr on any outlier variable, in PUG table or in files —
`file_validranges_check.py`).

**The numeric ranges documentation pins, per quantity — three different places, not all agreeing:**

| Quantity | PUG Table 5.20.1-2 "Measurement Range" (performance req.) | PUG Table 5.20.6-2 pixel `valid_range` | PUG summary-var `valid_range` | **File attrs (actual, all eras/sats sampled)** |
|---|---|---|---|---|
| Temperature | 600–1,200 K | raw DN 0–65530 (scale 0.05493667, offset 400 ⇒ decoded ≈[400, 3999.9] K) | 600.0–1200.0 K | pixel [0,65530]; summary [600,1200] |
| Area | 0.004–4 km² | raw DN 0–65530 (scale 60.98, offset 4000 ⇒ decoded [4000, ≈4,000,119] m²) | 4000.0–4000000.0 m² | pixel [0,65530]; summary [4000,4000000] |
| Power | 75–50,000 MW | **75–50000 MW** | 75.0–50000.0 MW | pixel **[0,200000]**; summary **[0,200000]** |

So: temperature and area summary `valid_range`s = Table 5.20.1-2 measurement ranges (area
converted km²→m²); pixel `valid_range`s are *packing* ranges, numerically different objects.
For power the PUG table's pixel/summary `valid_range` [75,50000] matches the measurement
range, but **actual files carry [0,200000] on both** — PUG table ≠ file for power (verified on
G16/G17/G18/G19, 2021–2026 files, `file_validranges.json`).

**PUG §5.20.3 parm tables do NOT give numeric outlier limits.** §5.20.3 lists under
algorithm-specific parameters: *"Minimum/maximum valid range / outlier limits for fire
temperature, area, and power"* — named as a parameter category, with **no values published**.
The only artifacts named are the semi-static parm files in the SPSD zip: `Fire_Parameters.bin`,
`Fire_Parameters_MESO.bin`, `L2ServicesSharedLibrary_Params_G##.bin`, etc. (full list in
extract). So documentation pins the *existence* of parm-package limits but not their values;
the only numeric candidates a reader can form from PUG are Table 5.20.1-2 / summary
`valid_range` (temp [600,1200], area [4000,4×10⁶] m², power [75,50000]) vs pixel packing
ranges. Behavior (Lane A + §2–4 below): power follows the measurement range, temperature
follows neither (≡0), area follows neither (≡count).

**ATBD Enterprise Fire v2.7 pins no outlier definition at all.** Negative search (`outlier`,
`valid_range`, `75 MW`, `50000`, `200000`: zero hits in full text). What it does pin that
bears on mechanism: (i) internal fire area is computed and *"returned in square kilometers"*
(§3.4.2.10) — the producer's internal area unit is km² while file units are m², which is
exactly the unit seam where a km²-limits-vs-m²-values comparison (or its inverse) can occur;
(ii) a pixel-area test at 4 km² (§3.4.2.11); (iii) last-chance pixels get *"subpixel size set
to zero"* with temperature 350–400 K negated — internal area exactly 0 and internal temp
<400 K are algorithmically reachable states (for non-contract mask classes); (iv) FRPMIR
validity range 600–1400 K is an approximation-validity statement, **not** an outlier range.

**PUG §4.7 clipping:** *"In the event, the algorithm generates a data value less or greater
than the valid range, the scaled value is assigned to be the minimum or maximum value in the
valid range"* — i.e. packing clips to the pixel valid range (DN 0 / 65530), which is why
decoded temp ∈[400,3999.9] and decoded area ∈[4000,≈4.0×10⁶] by construction, while
*internal* (pre-packing) values can lie outside (area DN-0 interval [0,4030.5]; §3).

## 2. Temperature — mechanism hunt (S3 + local)

**Search:** `s3_temp_hunt.py` — anonymous S3 ListObjectsV2 + whole-file GET (files ≲0.8 MB),
13 strata × 3 slots = **39 fresh files, 18,633,169 B total** (run1 15,003,352 + run2 new
3,629,817; ≤40 MB budget; listing XML unmetered). Strata: G19 current (2026 Sep/Dec), G19
pre-DO.15 (2025 Mar 1, 2025 May 20), G19 post-2025 peak, G18 current 2026, G18 pre (2024 Aug,
2025 Apr), G18 post-2025, G16 2021/2022 peak + 2023 Apr, G17 2022 peak. Two empty prefixes
recorded: `noaa-goes19 ABI-L2-FDCC/2024/240/19/` (0 keys — G19 bucket pre-operational) and
`noaa-goes17 …/2023/240/19/` (0 keys). All picks at 18–21Z (afternoon Americas fire peak).
Plus `local_scalar_min_scan.py`: **3,303 local files** (fresh-2026 stride-10 + all
power-investigation pools; near-superset of Lane A's 3,300, +3; overlap declared).

**Result: `fire_temperature_outlier_pixel_count` == 0 in 39/39 S3 files and 3,303/3,303 local
files. Zero nonzero anywhere** (own scans: 3,342 files, S3 basenames verified disjoint from
the local scan; combined with Lane A's 3,300 scalar + 185 full over substantially the same
local pools: no nonzero temperature outlier has ever been observed across G16/G17/G18/G19,
2019–2026, both writers). The S3 scenes are not fire-quiet: 17/39 contain contract pixels
>1200 K (decoded max 2528.6 K), all 39 contain contract pixels <600 K — the documented
[600,1200] range is violated in-scene while the counter stays 0, in every stratum including
pre-DO.15 G16-2021, G18-2024, G19-2025-Mar.

**Indistinguishability, stated precisely.** On the contract population the stored counter is
consistent with each of: (a) counter disabled/dead (never increments); (b) parm limits =
pixel packing range decoded [400, 3999.9] K applied to *packed/decoded* values (present DN
∈[0,65530] by construction ⇒ count ≡0 structurally); (c) any parm limits with lo ≤ smallest
internal temp and hi ≥ largest internal temp ever processed (Lane A decoded bound:
lo≤400.11 ∧ hi≥2695.47). (b) and (a) are indistinguishable on *any* file from this producer,
because present decoded temps cannot leave [400,3999.9]; they differ only on internal values
outside the packing range, which are clipped before encoding and invisible except through
min/mean/std residuals (no such pixel is evidenced: smallest decoded contract temp observed
is 400.11 K, i.e. ≥1 DN above the clip point, and no DN-0 temp pixel with internal <400 K is
proven by any stored scalar in sample). **Deciding evidence:** (1) any file, any
satellite/era/mode (incl. FDCF/FDCM), with stored temp outlier >0 — its pixel distribution
then bounds lo/hi exactly (none in 3,342 own-scan files; an archive-wide scalar range-read search
would be the way, ≈10⁵–10⁶ files); or (2) `Fire_Parameters.bin` contents via SPSD/CLASS
parm distribution — reads the actual min/max outlier limits for all three quantities at
once. A CLASS *listing* (filenames) alone does not decide; contents are required.

**Verdict (temperature): documentation mismatch** — the documented [600,1200] definition is
falsified in 134/175 Lane A files and in these 39/39 S3 files (every one has <600 K pixels,
17 have >1200 K). Positive mechanism undecidable between (a)/(b)/(c) above.

## 3. Area — mechanism discrimination

**Hypotheses** (x = internal pre-packing area in m², contract population):
- **H_PUG**: outlier iff x<4000 ∨ x>4×10⁶. — *Falsified* (DN≥1 internal values ≥4030.5 m² are
  inside [4000,4×10⁶] yet counted; stored==count in 3,303/3,303 own local + 39/39 S3 + Lane A).
- **H_km2A**: km² limits [0.004,4] applied numerically to m² values: outlier iff x<0.004 ∨ x>4.
  Non-outlier iff **0.004 ≤ x ≤ 4 m²**.
- **H_km2B**: internal km² values (x/10⁶, ATBD §3.4.2.10) compared to m² limits [4000,4×10⁶]:
  outlier iff x_km2<4000 — always true for any physically realizable sub-pixel fire area.
- **H_literal**: counter stores the population count unconditionally.
- **H_m2[L,U]**: internal m² limits; fitting all data requires every observed internal x to
  fall outside [L,U].

**Internal-value evidence obtained** (`local_scalar_min_scan.py`, `area_internal_bounds.py`,
`area_smalln_bounds.py`, `singleton_dn0_check.py`):
- Pre-flip writer (sensing <2025-05-21T17:00Z) `minimum_fire_area` is an *internal* minimum:
  in 49 files it lies in (0,4000) while decoded min =4000.0 exactly, and it falls inside the
  DN-0 pixel interval [0, scale/2+4000] (`stored_min_in_dn0_interval=true` in all 9 targeted
  files). Smallest positive pre-flip internal min in 3,303 files: **227.48 m²** (G19
  2025-05-05, count 166, outlier 166); G16 smallest 344.78 m²; scout-pair file
  `s20251411701173` = 707.77 m² recomputed here (count-consistent, outlier==count==78).
  24 pre-DO.15 + 25 boundary files have 0<min<4000; **none has 0<min≤4**. (Post-DO.15
  `minimum_fire_area`=0.0 in 2,621 files is Finding #2's 0-seeded defect — not internal
  evidence; `−9` sentinel minima in 39 files likewise excluded.)
- Because outlier==count in those files, the pixel with internal x=227.48 m² *is* counted as
  an outlier. This falsifies H_m2[L,U] with L≤227.48 (for any U≥227.48) and is consistent
  with H_km2A (227.48>4), H_km2B, H_literal, and H_m2 with L>227.48 ∧ (U<4030.5 ∨ L>max-internal).
- DN-0 sum bounds from stored mean (9 min-target files): Σ(DN-0 internals) upper bounds give
  per-pixel averages ≤1803–2496 m²; stored mins (227–708) already prove the global min >4.
- Small-n k=1 DN-0 files (8): stored mean∩std narrows the single DN-0 internal to intervals
  like [1691,1752], [1309,1370], [3443,3504] m² — lowest proven DN-0 internal ≥1309 m².
- **Singletons** (483 count==1 files): for the sole contract pixel, stored mean = internal
  value. 75 are DN-0; their means span **[340.04, 4011.58] m², none ≤4**, 74/75 <4000.
  I.e. the cleanest possible internal-area readings (n=1, no interval slack beyond f32 hul)
  never approach 4 m².

**Threshold logic, precisely.** H_km2A differs from H_literal/H_km2B/H_m2[U<4030] **only** on a
contract pixel with internal x ∈ [0.004, 4] m²: H_km2A counts it non-outlier
(stored<count), all others count it outlier (stored==count). No sampled file contains a
proven internal contract value ≤4 m² — the smallest proven value anywhere is 227.48 m²
(pre-flip min), the smallest DN-0-proven value is 340.04 m² (singleton mean), and every
DN-0 sum/mean/std bound is ≥227 m². Stored-min/std residuals therefore **cannot** bound any
internal sub-4000 value below 227 m², let alone ≤4 m²: undecidable on current evidence.
H_km2B vs H_literal has *no* physically realizable discriminator (would need a ≥4000 km²
fire inside one ABI pixel). **Deciding evidence:** (1) `Fire_Parameters.bin` contents
(SPSD/CLASS) — direct; (2) a file evidencing a contract internal area in [0.004,4] m² — via a
valid (pre-flip-style or fixed-writer) `minimum_fire_area` ∈(0,4], or a DN-0 singleton with
`mean_fire_area` ∈[0.004,4], or k=1 DN-0 mean/std narrowing to ≤4 (narrowing width is
bounded below by other pixels' packing intervals, ~61 m²/pixel, so only n=1 or n=2 files
can ever decide this way). Searched: 483 singletons, 49 sub-4000-min files, 17 bound files —
none ≤4 m². (Note ATBD last-chance `size=0` pixels exist algorithmically for non-contract
mask classes; a contract-class pixel with internal exactly 0 would be x<0.004 ⇒ outlier
under H_km2A too — not a discriminator. The discriminator interval is [0.004,4], not ≤4.)

**Verdict (area): documentation mismatch** (H_PUG falsified again in 3,303/3,303 + 39/39);
mechanism **undecidable** between H_km2A / H_km2B / H_literal / feasible H_m2 family, with
deciding evidence as above. Either way the stored value carries no information beyond the
population count on every observed file.

## 4. Power — confirmation on G18/pre-DO.15

`power_confirm.py` on 6 fresh S3 files (disjoint from Lane A's 185, checked by name):
G18 2024-08-27 ×3 + G18 2025-04-10 ×3, all count-consistent. **PUG [75,50000] strict point
count == stored outlier in 6/6** (values 0,4,2,1,1,2; all below-75, none above-50000;
interval certain==possible==stored in all 6). Inclusive-boundary variant also matches (no
boundary-equal pixels). One extra fresh file (G19 M4 2025-03-01, `power_m4_extra.json`):
stored count 155 vs present 146 (count mismatch ⇒ guard UNKNOWN per Lane A sentinel
pattern; stored outlier 116 vs PUG point 109, difference within the unencoded sentinel
population) — not counted against the 6, consistent with the standing guard.
File `valid_range` attrs on all sampled files (incl. these): pixel [0,200000], summary
[0,200000] — i.e. behavior follows the PUG *measurement range*/parm limits, not the file
attrs (which would predict the [0,200000] count, falsified by Lane A 34/175 empty-only).

**Verdict (power): supported.** No defect; the only mismatch is documentary (file attrs vs
PUG Table 5.20.6-2).

## 5. Consumers (per quantity, exact names)

Census surfaces (2026-12-19): **GitHub code search** (`gh search code`, exact name ×3 +
upper-case/pattern variants; same 5 repos per name, 12 hit-lines each); grep.app API
(**429 rate-limited on all queries — failed, logged** in `consumer_census_remote.json`);
Sourcegraph stream API (200, progress header matchCount 0 excluding forks/archived —
inconclusive, logged); GitHub REST code search (401 unauthenticated — `gh auth status`
reports invalid keyring token, yet `gh search code` worked; both logged); **Satpy**
`abi_l2_nc.yaml` raw fetch; **goes2go** (`blaylockbk/goes2go`) repo tree + README;
**Earth Engine** catalog pages (correct IDs `NOAA_GOES_{16,18,19}_FDCC`, `…_FDCF`); **Planetary
Computer** STAC collections (144; only `goes-cmi`, `goes-glm`); **web/literature** exact-name
search ×3 (no exact-name hits; MODIS-generic false positives only); local repo grep.
AWIPS II internal configs are not in any public code index searched — declared scope limit;
the AWIPS-adjacent public surface (NCAR LROSE ingest) was inspected directly.

| Surface | Temp | Area | Power | Classification |
|---|---|---|---|---|
| TitanSkies (this repo) | read (`ingest/fire/decoder.py:330-354`) → emitted as diagnostic `outlierCounts` (`pipeline.py:126`); **no comparison/gate anywhere in `ingest/fire/`** (grep: only decoder/field/emit) | same | same | operational-code (read-only diagnostic; never gates) |
| NCAR/lrose-core `GoesRnetCDF2Mdv` | constant declared+defined **once each, never referenced** (occurrence count =1 in .cc, `consumer_details.txt`) | same | same | **dead code** (not a consumer) |
| ForczykResearch/Goes16 (MATLAB) | read into `FireOutlierPixelS.values1` struct; **zero comparisons** (`>`,`<`,`==` search empty) | values2, same | values3, same | research reader, storage only |
| ksharonin/kerchunkC notebook | name in variable list (lines 129-131) | same | same | demo/test listing |
| mmidzik/goes-fdc-catalog | STAC collection.json variable entry, description copied from file long_name | same | same | catalog-copy (no values) |
| cedardevs/onestop-test-data | ISO XML `C01520.xml` variable-name entries | same | same | catalog-copy (test data) |
| Satpy (`abi_l2_nc.yaml`) | 0 outlier mentions; reader defines pixel datasets only (`fire_area/fire_temp/radiative_power/fire_mask`, `file_type: abi_l2_fdc`) | — | — | does not read counters |
| goes2go | README: 0 fire/outlier/FDC mentions; tree fire paths are images only | — | — | does not read counters |
| Earth Engine | `NOAA/GOES/16/FDCC` etc. exist; bands = Area, Temp, Mask, Power, DQF only (catalog table); "outlier" mentions = 0 on all 5 pages fetched | — | — | pixel-only; scalars not ingested |
| Planetary Computer | 144 collections; GOES = `goes-cmi`, `goes-glm` only; no FDCC | — | — | absent |
| Literature (web exact-name) | no hits for any of the three names | — | — | no literature use found |

**Drop-everything pattern test:** searched for `>0` comparisons on these counters
(`gh` pattern searches returned 0 hits; every hit repo above was inspected — no comparison
of any kind on any of the three counters in any consumer found). **No pipeline filters
files or pixels on `outlier_count>0`.** Had one existed for area, it would drop 100% of
nonempty FDCC files (stored==count>0 whenever count>0, 3,342/3,342 files); for temperature
it would never fire. Neither pattern exists in the census scope. TitanSkies' own pipeline
emits the counts into its JSON summary but never branches on them.

## 6. Grades (demonstrated vs latent)

- **Temperature** — operational: *latent negligible* (no consumer; a hypothetical `>0` gate
  would simply never fire — safe direction; a hypothetical "==0 ⇒ in documented range"
  check would vacuously pass >1200 K scenes, but none found). Scientific: *latent low*
  (no literature/catalog use of the value; catalog copies propagate only the variable name).
  Archival: *latent low* — the constant 0 is at least perfectly stable across all
  satellites/eras/writers scanned, so archives mislead only via the PUG long_name text.
  Demonstrated impact in all three grades: **none**.
- **Area** — operational: *latent* (demonstrated none; conditional impact-if-present total,
  probability low given the census found no `>0` gate on any public surface). Scientific:
  *latent low* (MATLAB reader stores but never uses/tests the value). Archival: *latent
  low–moderate* — two catalog copies (mmidzik STAC, OneStop test XML) republish the
  "outside valid measurement range" description beside a counter that equals the population
  count; any future archive consumer reading the description at face value would invert
  the product's QA meaning. Demonstrated impact: **none**.
- **Power** — all grades **negligible**: values are correct under the documented PUG
  measurement range (175/175 Lane A + 6/6 fresh G18 here), and no consumer uses them
  anyway. The only defect is documentary (file `valid_range` [0,200000] vs PUG [75,50000]).

## 7. Evidence index (this directory)

- `pug_atbd_extract.py` → `pug_atbd_definitions.txt` (verbatim PUG §4.6/§4.7/§5.20.1/§5.20.3/
  Table 5.20.6-2 + ATBD negative/positive anchors, with source line numbers)
- `local_scalar_min_scan.py` → `local_scalar_min_scan.json` (3,303 files) +
  `local_scalar_min_scan_summary.txt` (per-era/sat tables; smallest internal minima)
- `s3_temp_hunt.py` → `s3_temp_hunt.json` (39 files, 13 strata, attempts incl. 2 empty
  prefixes, per-file contract temp decoded max/below600/above1200) + `s3_hunt_log*.txt`;
  downloaded files in `s3_files/` (18.6 MB total lane download)
- `area_internal_bounds.py` → `area_internal_bounds.json` (9 files: DN-0 sum intervals
  from stored mean, sumsq intervals from stored std, min-in-interval checks)
- `area_smalln_bounds.py` → `area_smalln_bounds.json` (8 k=1 DN-0 files, intersected intervals)
- `singleton_dn0_check.py` → `singleton_dn0_check.json` (483 singletons; DN-0 internal=mean range)
- `power_confirm.py` → `power_confirm.json` (6/6 G18 pre-DO.15) + `power_m4_extra.json` (guard case)
- `file_validranges_check.py` → `file_validranges.json` (in-file attrs per sat×era)
- `consumer_census_remote.py` → `consumer_census_remote.json` (grep.app 429×6, Sourcegraph,
  GitHub REST 401×3, Satpy yaml counts, EE wrong-ID 404 probes superseded by ee_pc_check,
  goes2go repo search) + log
- `consumer_followups.py` → `consumer_followups.json` (gh exact-name ×3 + patterns, NCAR/
  Forczyk raw contexts, Satpy fire context, goes2go tree/README) + log
- `consumer_details.py` → `consumer_details.txt` (NCAR occurrence counts, Forczyk comparisons
  =none, catalog-copy contexts) + log
- `ee_pc_check.py` → `ee_pc_check.json` (EE correct-ID pages 200, "outlier" mentions 0;
  PC 144 collections, goes-cmi/goes-glm only)

**Declared limits:** grep.app rate-limited (429) on every query; GitHub REST code search
401 unauthenticated (gh CLI code search worked and is the primary GitHub surface);
Sourcegraph stream response inconclusive (matchCount 0 in progress header, forks/archived
excluded); AWIPS II non-public configs not searchable; CLASS/SPSD parm-package *contents*
not obtained (deciding evidence for §2/§3, named above); FDCF/FDCM outlier behavior not
re-scanned here (name-based consumer census covers any public FDCF readers — none beyond
the FDCC hits above).
