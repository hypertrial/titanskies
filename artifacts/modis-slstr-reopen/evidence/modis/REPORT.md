# MODIS reopening (MOD14/MYD14, MOD35_L2/MYD35_L2) — authenticated sample evidence

Lane: read-only re production code. All writes under `artifacts/modis-slstr-reopen/evidence/modis/`
(incl. `data/` with the 12 downloaded granules, 21,050,192 bytes total ≤ 40 MB budget).
Token: parsed from `titanskies/.env` by `download_samples.py`, used only as
`Authorization: Bearer …`; never printed, logged, or written (grep-verified, §7).
Scout design read first: `artifacts/next-frontiers-investigation/evidence/intl/modis/DESIGN.md`.

## 1. Sample and downloads (authenticated, all HTTP 200)

12 granules, 3 per short_name, eras 2000/2002 + 2020 + 2026, Terra+Aqua, day/night/twilight/partial:

| short_name | granule | role | bytes | ETag (verbatim) | MD5=CMR? |
|---|---|---|---|---|---|
| MOD14 | MOD14.A2002185.0940.061.2020071113733 | 2002, CMR FIREPIXELS=632 | 373,954 | `"898c074deb2d66a4604ed91d4096a6e6-1"` | n/a (no CMR checksum) |
| MOD14 | MOD14.A2020167.0825.061.2020335222845 | 2020, FIREPIXELS=1058 | 414,285 | `"a7a37b9d87ea5b5c8d949ef8457501de-1"` | n/a |
| MOD14 | MOD14.A2026001.1700.061.2026001201429 | 2026 Both, CMR attrs absent | 264,224 | `"a37ec5b0590cf58da3d9b13337636eca-1"` | n/a |
| MYD14 | MYD14.A2002185.1230.061.2020071093609 | 2002, FIREPIXELS=4845 | 625,659 | `"2f29c85d9909cfc29a283b56d637ea72-1"` | n/a |
| MYD14 | MYD14.A2020167.1255.061.2020335223517 | 2020, FIREPIXELS=2763 | 409,960 | `"ae7c413b372f90fc3ec19f0fc2061572-1"` | n/a |
| MYD14 | MYD14.A2026001.1900.061.2026002104813 | 2026 Day/Both, CMR attrs absent | 329,807 | `"9419ed3d69a43f9c0c572f0971c0dcc5-1"` | n/a |
| MOD35_L2 | MOD35_L2.A2000061.0940.061.2017202185912 | 2000 anomaly Succ=80.61 | 7,749,107 | `"3cc09e6020f4343e29b90c85029a045c"` | yes |
| MOD35_L2 | MOD35_L2.A2026001.0120.061.2026001131338 | 2026 normal-ish day Succ=100 | 2,843,489 | `"f4a1312359894ec0334ec451adeff544"` | yes |
| MOD35_L2 | MOD35_L2.A2026001.0115.061.2026001131314 | 2026 night degenerate | 2,017,115 | `"bb06f744dc75606e39d9ac56e8fee5cf"` | yes |
| MYD35_L2 | MYD35_L2.A2026001.1530.061.2026002153928 | 2026 strong anomaly Succ=14.17 | 1,847,791 | `"b6e3d29551d72a06201e0b52f136c5e1"` | yes |
| MYD35_L2 | MYD35_L2.A2002185.0855.061.2017362181044 | 2002 twilight (SZAmin 85.71°) | 2,444,921 | `"c9b674107bb4143d3cef99d8ea1ad533"` | yes |
| MYD35_L2 | MYD35_L2.A2002185.0015.061.2017362180634 | 2002 night degenerate | 1,729,880 | `"145d8c661207ec71ed9a230dad90e730"` | yes |

Selection: fresh anonymous CMR scan (`scan_cmr.py` → `cmr_scan.json`, 22 windows paginated fully:
MOD14/MYD14 2002-07-04, 2020-06-15, 2026-01-01; MOD35_L2/MYD35_L2 2000-03-01, 2002-07-04,
2020-06-15, 2026-01-01; all HTTP 200). Per-file URL/status/ETag/size/SHA-256/MD5/CMR attrs:
`download_records.json`. No 401/403 occurred, so no product was auth-stopped.

Provenance verdicts:
- **MOD35_L2/MYD35_L2 (LAADS): supported.** File MD5 == CMR MD5 == unquoted single-part ETag, 6/6.
  Gate-ready as a 32-hex MD5 check.
- **MOD14/MYD14 (LPCLOUD): form recorded, MD5-gate falsified for this lane.** CMR has no checksum
  (fresh-confirmed); all 6 ETags are multipart-style `"<32hex>-1"` and the hex part ≠ file MD5 (6/6).
  A gate accepting only single-part ETag=MD5 would reject every LPCLOUD sample — treat as
  UNKNOWN-with-SMT or accept fetch-time ETag+SHA-256, per existing gate semantics.

## 2. HDF4 reader prototype

- `pyhdf==0.11.7` installed into repo `.venv` only (`uv pip install --python .venv/bin/python pyhdf`;
  pyproject/uv.lock untouched): **reads 12/12 files** (SDS + attributes). Recorded in `claim_results.json`.
- `netCDF4` (already in venv): reads 11/12 (HDF error on MOD14.A2026001.1700) — usable fallback, not primary.
- `rasterio`/GDAL 3.12.2 wheel: fails (“not recognized as being in a supported file format”, no HDF4 driver).
- Prototype: `hdf4_probe.py` (structure dump → `hdf4_probe.json`), `claim_tests.py` (frozen tests).
  Pixel claims below are therefore real stored-SDS computations, not header-only verdicts.

Key file-content facts discovered: MOD14/MYD14 QA percents and FIREPIXELS live **in-file** as
`CoreMetadata.0` PVL AdditionalAttributes (INTs) and also as individual attributes (`FirePix`, …);
MOD35 percents live in-file as F8.2 decimal strings in the same PVL block (16 Pct attributes).
In-file values equal CMR copies wherever CMR carries them (MOD14 4/4 older files; MOD35 6/6).
**2026 catch:** fresh CMR carries *no* QAPERCENT*/FIREPIXELS for MOD14/MYD14 2026-01-01
(0/260 + 0/290 rows) while in-file PVL is present and true in the downloaded 2026 granules.
Any contract spanning 2026 must use file content as substrate, not CMR.

## 3. MOD14/MYD14 claim tests (exact ints / Fractions)

Fire-mask classes confirmed in-file (`legend` SDS attribute; same {7,8,9} pin as scout PUG/filespec).
Stored grid 2030×1354 = 2,748,620 px in all 6 files (incl. fill class 0; no trimming applied).

- **FIREPIXELS == #{7,8,9}: SUPPORTED 6/6, exact.** Stored/CMR/in-file `FirePix`/`FP_line` length all agree:
  632, 1058, 0, 4845, 2763, 7. {8,9}/{9} variants falsified (low-conf pixels present in 5/6).
- **QAPERCENTNOTPRODUCEDCLOUD == floor(100·#{class 4}/N): SUPPORTED 6/6.** Exact fractions e.g.
  MOD14.A2002185.0940 1259951/2748620 = 45.839% → stored 45; MYD14.A2002185.1230 16.598% → 16.
  Nearest-rounding falsified in 4/6 ⇒ truncation/floor is the printing rule. (Archive `CloudPixels` == #{4} also exact 6/6.)
- **QAPERCENTNOTPRODUCEDOTHER: UNDECIDABLE (weakly consistent).** Stored 0 in 6/6 in-file;
  candidate floor(100·#{0,1,2}/N) fits (numerators 0–85), but {0,1,2,6} fits identically — population not
  distinguished. Archive-counter candidate `UnknownWaterPix/N` is **falsified** (floors to 3–5 where stored 0;
  note archive counters are internal algorithm counters, not mask histograms — e.g. `NoFirePixels` ≠ #{3}+#{5}).
- **QAPERCENTGOODQUALITY/OTHERQUALITY: UNDECIDABLE.** 100/0 in 6/6 in-file samples and in ~1,700 CMR rows
  examined (scout 50 + fresh 2002/2020 windows + downloads): no OTHER>0 case exists in evidence, denominator is
  demonstrably not the full grid (GOOD=100 at 61% cloud), and the C6 filespec contains no formula.
  PUG PDF fetch this lane: HTTP 503 twice (190-byte nginx page) — recorded failure, no formula guessed.
  Naive good=#{3,5,7,8,9}/produced-incl-cloud falsified (87.5% vs stored 100). Scout two-axis model remains
  the working hypothesis; the split definition (algorithm-QA bits, PUG Table 3) still needs a PUG pin + an
  OTHER>0 granule. Degenerate produced=0 ⇒ GOOD=100 (scout CMR) was not sampled in-file.

## 4. MOD35_L2/MYD35_L2 claim tests (Fraction, ±0.005pp F8.2 envelope)

`Cloud_Mask` is `(6, lines, 1354)` uint8 bytes (lines 2030 normally, 1960 in the two partial anomaly files).
Byte 1: bit0 Determined, bits1–2 Unobstructed-FOV Quality (0 Cloudy,1 Uncertain,2 ProbablyClear,3 ConfidentClear),
bit3 Day path. Bytes 5–6: 250-m visible-test bits (16 sub-pixels/1-km parent).

- **SuccessfulRetrievalPct == round2(100·determined/N_grid): SUPPORTED 6/6.**
  MOD35.A2000061.0940: 2139320/2653840 = 80.612245% vs 80.61. MYD35.A2026001.1530:
  376050/2653840 = 14.170033% vs 14.17 (separates nearest-rounding from truncation, which would give 14.16).
- **The scout anomaly is resolved (denominators).** Reproduced class examples:
  MOD35.A2000061.0940 Clear 95.72 + Cloud 4.28 = 100.00 vs Successful 80.61, and
  MYD35.A2026001.1530 Clear 59.96 + Cloud 40.04 = 100.00 vs Successful 14.17
  (same signature as scout's 99.97+0.03 vs 32.71). Resolution: Successful's denominator is the **total stored
  grid**; Clear+Cloud's denominator is the **determined population** (sum = 100.00 by construction in all
  day/twilight samples). Different denominators — no contradiction. This matches the QA-Plan statement only
  after reading “total pixels” as total *determined* pixels for the 250-m pair; as a stored-grid-total claim
  for Clear/Cloud it is falsified (see below).
- **ClearPct250m/CloudCoverPct250m exact numerator: FALSIFIED on stored grid / general rule UNDECIDABLE.**
  No candidate rule on stored SDS reproduces all files within ±0.005pp:
  1-km-qual rule #{qual∈{2,3}}·16/determined-subpixels residuals: **+0.048pp** (MOD35.A2000061.0940),
  **+0.003pp pass** (MOD35.A2026001.0120), **−0.007pp** (MYD35.A2002185.0855, just outside envelope),
  **+29.89pp** (MYD35.A2026001.1530). 250-m-bit rules fail by up to 60pp. Exhaustive subset search over
  qual×subbit×daybit cells found **no exact subset for 3 of 4 daytime files** (`explore_mod35.py`).
  Both gross failures are the two 1960-line truncated granules (also where DayProcessedPct fails, below);
  the 4 confidence splits equal the 1-km qual histogram in 4/6 files but not in those two. Working
  explanation: Clear/Cloud/splits were computed over a processing-time pixel population (pre-truncation
  scans) not identical to the stored grid. Do not contract Clear/Cloud on stored SDS.
- **DayProcessedPct == round2(100·det&day/det): FALSIFIED as exact stored-grid rule (5/6 pass).**
  Passes incl. 100.00 on MOD35.A2000061.0940 (proving det-denominator: grid rule would give 80.61) and
  1.11 on MOD35.A2026001.0120 (1.113686%). Counterexample MYD35.A2026001.1530: stored-grid 99.551124% vs
  stored 99.83 — same truncated-granule signature.
- **Night degenerate: SUPPORTED for all-night granules (2/2), twilight exception recorded.**
  MOD35.A2026001.0115 (SZAmin 94.99°) and MYD35.A2002185.0015 (146.42°): Clear=Cloud=0.00,
  Successful=100.00, splits still sum to 100 over the 1-km qual histogram. Exception:
  MYD35.A2002185.0855 (SZAmin 85.71°, DayProcessed=0.00, zero day-bit pixels) nevertheless stores
  Clear=32.25/Cloud=67.75 ≈ its 1-km qual histogram — a per-pixel day-population rule is falsified;
  the granule-level branch (any-twilight ⇒ qual-based 250-m fields) is undecidable on 6 files.

## 5. Claim register

Machine-readable register with verbatim populations, tolerances, verdicts and Lean feasibility notes:
`claim_register.json` (10 entries: 2 supported MOD14 in-file, 1 MOD14 undecidable weak, 1 MOD14 GOOD/OTHER
undecidable, 1 MOD35 Successful supported, Clear/Cloud falsified-on-stored-grid/undecidable-general,
night-degenerate supported-with-exception, DayProcessed falsified-on-stored-grid, MOD35 provenance supported,
MOD14 ETag-form supported/MD5-gate falsified). Per-file exact Fractions: `claim_results.json`.

Lean feasibility in one line each: FIREPIXELS and NOTPRODUCEDCLOUD are exact-integer claims (Nat equality /
integer floor inequalities — contractible now, in-file substrate). SuccessfulRetrievalPct is a scaled-integer
±½-unit-of-last-place envelope on exact ints (contractible now). GOOD/OTHER, NOTPRODUCEDOTHER and
Clear/Cloud250 are **not** contractible until their populations are pinned (they are INT/F8.2-strings in
file PVL, resp. CMR copies — never float SDS — so the substrate is file metadata; CMR alone is insufficient
post-2025 for MOD14).

## 6. What would unblock the undecidable claims

1. MOD14 PUG Table 3 (fetchable PDF; 503 this lane) for GOOD/OTHER algorithm-QA split + one OTHER>0 or
   NOTPRODUCEDOTHER>0 in-file granule (CMR metadata shows such granules exist; ~0.3–0.6 MB each).
2. MOD35 ATBD processing-population definition for Clear/Cloud250 + DayProcessed on truncated (1960-line)
   granules, or a contract re-scoped to processing-time counts (not stored SDS) — currently no-contract.

## 7. Hygiene

- No production code edited; writes only under this evidence directory (+ `pyhdf` into repo `.venv` only,
  recorded in §2). Downloads total 21,050,192 bytes ≤ 40 MB.
- Token grep over all saved text outputs (scripts, JSON, logs, this report): **no token value present**
  (checked by searching for the parsed token string and for Bearer-header patterns; only the boolean
  `token_present: True` and ETag/size/hash records are saved). Run: grep for token value returned no hits.
- Scripts to reproduce: `scan_cmr.py` → `download_samples.py` → `hdf4_probe.py` → `claim_tests.py`
  (exploratory: `explore_claims.py`, `explore_mod35.py`). All read-only except `data/` downloads.

Files: `REPORT.md`, `claim_register.json`, `claim_results.json`, `download_records.json`, `cmr_scan.json`,
`hdf4_probe.json`, `data/*.hdf` (12), `*.py`, `*.log`, `cloud_mask_description.txt`, PVL samples.
