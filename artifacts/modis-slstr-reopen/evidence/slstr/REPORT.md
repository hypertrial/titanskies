# SLSTR L2 FRP reopen — evidence report (Lane: modis-slstr-reopen / slstr)

Date: 2026-12-19. READ-ONLY re production code. All writes under
`artifacts/modis-slstr-reopen/evidence/slstr/`. Python via `scripts/run_python.sh`
(+ evidence-local `pylibs/` for h5py/blake3, see §7 budget note).

## Verdict (one line)

**Branch A, narrowed:** a count summary **does** exist — `xfdumanifest.xml`
`classificationSummary/nbFire*` — and the exact-int claim
`nbFire == len(fires) == count(alarm bit)` holds **exactly (0 violations, set-equality)
on 4/4 FRP files across 2 products (S3A 2020 + S3B 2026)**, including one non-trivial
fire-bearing file (`FRP_an.nc`, 8 fires). **No stored FRP-sum scalar exists** in
`FRP_*.nc` or the manifest, so the FRP-sum subclaim is **absent / not decidable**
(not failed — nothing to test). Provenance gate form that is actually verified:
**per-file MD5 in `xfdumanifest.xml`** (7/7 downloaded files match); the OData
product MD5/BLAKE3 zip-level pin is **inconclusive** (§4).

## 1. Token mint (CDSE OIDC)

- `POST https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token`,
  form `grant_type=client_credentials` + client id/secret parsed from
  `titanskies/.env` (names `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET`,
  `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY` all present; values never printed/written).
- Result: **HTTP 200**, `token_present=true`, `token_type=Bearer`, `expires_in=1800`,
  scope `email profile user-context`. Record: `mint_record.json` (status/presence only, no token).
- JWT inspection (claims only): `aud` **absent**, `iss` = CDSE realm, scope as above (`s3_probe.json`).
- Download-host consequence: `GET https://download.dataspace.copernicus.eu/odata/v1/Products(<Id>)/$value`
  (Range probe, 1,024 B requested) → **401 `DAT-ZIP-609 "Token audience not allowed"`** for both products
  (`download_record.json`), vs anonymous scout result `DAT-ZIP-604 "Token not found"`.
  Audience-form variants (`audience=download…host`, `…/odata/v1/Products`, `eodata`, scope=openid):
  all mint 200 but download still 401 DAT-ZIP-609 (`audience_probe.json`). Node-content URL patterns
  A–D likewise 401 DAT-ZIP-609 (`probe_nodes_small.json`). `data.dataspace.copernicus.eu` does not resolve.
- **Alternative path taken (per task): CDSE S3 gateway**, path-style
  `https://eodata.dataspace.copernicus.eu/eodata/<S3Path>/<file>`, manual SigV4 in stdlib
  (`download_products.py`; boto3 not installed, not needed). S3 auth accepted: wrong-bucket probe
  returns `NoSuchBucket`, `.SEN3`-as-object returns `NoSuchKey` (the `.SEN3` is a folder of objects
  in S3, not a single zip object — `s3_probe.json`). Per-file GETs return 200/206 with HDF5 magic.

## 2. Products downloaded (2)

| label | Name | Id | OData ContentLength | Nodes sum | Δ (zip overhead) |
|---|---|---|---|---|---|
| P1_S3A_2020old | `S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3` | `0a9798ab-9366-4fa3-80e7-eaae981d7dcf` | 68,757,484 | 68,752,086 (16 files) | **5,398** |
| P2_S3B_2026recent | `S3B_SL_2_FRP____20260109T214323_20260109T214523_20260111T013312_0119_115_228_5940_ESA_O_NT_004.SEN3` | `8b51e3c3-8ee1-4fa1-b998-0f6c29924594` | 47,204,537 | 47,198,187 (20 files) | **6,350** |

- Selection: P1 = DESIGN.md scout product (older, S3A). P2 = smallest 2026 S3B in a 50-product scan
  (`odata_candidates3.json`, `probe_nodes_small.json`: S3B 2026 min 47,204,537; S3A 2026 min 47,110,586;
  absolute minima seen S3A 45,681,161 / S3B 45,248,549 — 2-minute strips).
- **Why not two full `$value` zips:** even the smallest pair found sums to ≈90.9 MB > the 80 MB cap,
  and `$value` is 401-audience-blocked anyway. Constituents via S3 are the identical objects the zip
  would contain; every downloaded size matches its Nodes `ContentLength` **exactly**.
- Files fetched via S3 (in `products/<label>/<SEN3>/`): `FRP_in.nc`, `xfdumanifest.xml`,
  `flags_in.nc`, `indices_in.nc` for both products (4,610,377 B), plus P2 `FRP_an.nc` + `FRP_bn.nc`
  (1,024,277 B; supplemental same-product files, `FRP_an` is the fire-bearing one, §5).
  Full sub-inventories: P1 16 children, P2 20 children (adds `FRP_an/bn`, `time_an/bn`) — `download_record.json`.

## 3. FRP_in.nc inventory (method: h5py via evidence-local pylibs)

`FRP_in.nc` is **per-fire-list + one grid**, not a per-pixel FRP grid:
dimension `fires` (length = n_fires; here 0 for both `_in` files) carries all FRP variables;
the only gridded variable is `flags[rows, columns]` (uint32 bitmask).

| variable | dtype | P1 FRP_in | P2 FRP_in | meaning |
|---|---|---|---|---|
| `flags` | uint32 | [1200,1500] | [794,1500] | fire-test summary bitmask (schema differs per baseline/file, §5) |
| `FRP_MWIR` | float64 | [0] MW | [0] MW | MWIR FRP per fire |
| `FRP_SWIR` | float64 | [0] MW | — (absent) | SWIR FRP per fire (P1 only in `_in`) |
| `classification` | uint8 | [0] | [0] | bitmask: vegetation_fire=1, onshore_gas_flare=2, offshore_gas_flare=4, volcanic=8, industrial=16 |
| `i`, `j` | int16/int32 | [0] | [0] | per-fire across/along-track grid indices |
| `latitude`, `longitude`, `time`, `confidence`, … | f64/i64 | [0] | [0] | per-fire attributes |
| `rows`, `columns`, `fires` | dim scales | 1200/1500/0 | 794/1500/0 | dimension scales |

Full variable/attr dump (both baselines, incl. `flags_in`/`indices_in`): `inventory.json`;
`FRP_an/bn`: `inventory_an_bn.json`. No `*_sum`, `n_fires`, or scalar summary variable exists
in any `FRP_*.nc` (global attrs are provenance only: product name, IPF version, times).
`flags_in.nc`/`indices_in.nc` inspected as fallback: no fire counts there either
(they carry cloud/bayes/confidence bitmasks and scan/pixel/detector indices).

**Summary scalars live in `xfdumanifest.xml`** (`slstrProductInformation/classificationSummary`):
- P1: `nbFire=0` (single count, old schema).
- P2: `nbFire_in=0`, `nbFire_an=8`, `nbFire_bn=0` (split by grid file, new schema).
No FRP-sum element in manifest summaries (only `nbFire*`, land/water/cloud percentages,
`pixelQualitySummary` counts, S9 temperature min/max) — `summaries_extracted.json`.

## 4. Checksum pin (OData MD5/BLAKE3 vs downloaded bytes)

- OData full-entity checksums: P1 MD5 `51a54960…252b` / BLAKE3 `3a7aef63…419a`;
  P2 MD5 `858f6992…08fd9` / BLAKE3 `dbce7f52…dc0c` (`download_record.json`).
- Per-constituent MD5 / BLAKE2b-256 (`hashlib.blake2b(digest_size=32)`) / true BLAKE3 (`blake3` pkg):
  **none equals the OData product checksum** for any downloaded file (expected: constituent ≠ product).
- **Pin result: inconclusive-with-reason.** The `$value` zip bytes could not be obtained
  (401 DAT-ZIP-609, §1), so the product checksum could not be recomputed over the served stream.
  Structural evidence it covers the zip assembly: `ContentLength − Σ Nodes ContentLength`
  = 5,398 B (16 entries) / 6,350 B (20 entries) — i.e. ContentLength is the zip size, not the
  constituent sum. Do **not** contract the OData checksum as a gate until a zip is obtainable
  (needs an OIDC client whose token carries an accepted `aud`).
- **Verified provenance gate (S3 route):** `xfdumanifest.xml` carries a per-file MD5
  `dataObject` checksum for every constituent. Recomputed MD5 of downloaded bytes matches
  manifest MD5 for **7/7 files**: P1 `FRP_in/flags_in/indices_in`, P2 `FRP_in/flags_in/indices_in`
  + `FRP_an/FRP_bn` (`summaries_extracted.json`, `decision.json`). Sizes also match Nodes exactly.
- Algorithm warning: `hashlib.blake2b(digest_size=32)` is **BLAKE2b-256, not BLAKE3** — for the
  same bytes the two digests differ (e.g. P1 `FRP_in.nc`: blake2b256 in `download_record.json`
  ≠ its true BLAKE3, and neither equals the OData BLAKE3). A checker must use a real BLAKE3
  implementation for the OData field; BLAKE2b-256 is a different algorithm entirely.

## 5. Branch decision + exact tests (schema-driven)

Alarm bit must be read from **each file's own** `flag_values`/`flag_meanings`
(`fire_pixel`/`high_confidence_fire`); bit numbers differ by file/baseline.
Saturation bits are **not** alarm (P2 `_in`: 12 `saturated_F1_BT` pixels, `nbFire_in=0`).

| file | nbFire* (manifest) | fires dim | alarm bit (meaning) | count(alarm) | per-fire set Δ alarm set | verdict |
|---|---|---|---|---|---|---|
| P1 `FRP_in.nc` | 0 | 0 | 32768 (high_confidence_fire) | 0 | 0 | exact ✓ (trivial-zero) |
| P2 `FRP_in.nc` | 0 (`nbFire_in`) | 0 | 32768 (fire_pixel) | 0 | 0 | exact ✓ (trivial-zero) |
| P2 `FRP_an.nc` | **8** (`nbFire_an`) | **8** | 128 (fire_pixel) | **8** | **0** | **exact ✓ (non-trivial)** |
| P2 `FRP_bn.nc` | 0 (`nbFire_bn`) | 0 | 128 (fire_pixel) | 0* | 0* | exact ✓ (*grid is 0xFFFFFFFF fill, §6) |

Source: `decision.json` (`decide_final.py`; earlier hard-coded-bit exploration kept in
`decide_branch.py` — superseded). For `FRP_an`: all 8 per-fire `(j,i)` positions lie in-grid,
are unique, and are exactly the `fire_pixel` grid positions (flags value 898 =
512 S5_absolute + 256 S6_absolute + 128 fire_pixel + 2 l1b_water at those pixels).
Channel closure on those 8: `FRP_SWIR` 8/8 finite positive (Σ=12.2596646429869 MW, fsum float64 —
reported only, no stored sum to compare); `FRP_MWIR` 8/8 = **−1.0 sentinel** (not computed for
these SWIR-detected fires). Naive "FRP finite ⟺ alarm" therefore **fails for MWIR, holds for SWIR**
on the fire-bearing file — a checker must be channel-aware and treat −1 as sentinel, not a value.
Cross-checks (manifest pixelQuality vs grid bits, exact): P2 `outOfRangePixels=59476` =
exception-bit count 59,476; `saturatedPixels=12` = saturated-bit count 12;
`cosmeticPixels=234213` = BT4_cosmetic bit count in P2 `flags` (bit 2097152);
P1 `outOfRangePixels=3201` = exception-bit count 3,201. (`summaries_extracted.json`,
`extract_summaries.py`.)

## 6. Caveats

- `_bn` grid: `flags` is uniformly `0xFFFFFFFF` (fill) over [1588,3000] in P2 `FRP_bn.nc`.
  Bit-counting it naïvely yields 4,764,000 "alarm" pixels — the checker must exclude the
  all-ones fill grid explicitly (then count=0, matching `nbFire_bn=0`).
- Only 1 of 4 FRP files is fire-bearing, and `FRP_in` (the headline grid) is fire-free in both
  products. The exact-int claim is proven, but on a thin non-zero sample (n=8, one file).
  A production checker should add fire-bearing `_in` products (land daytime scenes) before
  promoting beyond this evidence.
- Baseline schema drift P1→P2: single `nbFire` → `nbFire_in/an/bn`; 16 → 20 constituents;
  meaning names change (`high_confidence_fire` → `fire_pixel`; `saturated_fire` → `saturated_F1_BT`);
  `_in` loses `FRP_SWIR`. Hard-coded bit/name assumptions will break — parse per-file attrs.
- `classification` in `FRP_an`: all 8 fires = 4 (`offshore_gas_flare` bit), consistent with
  Ratio_S56 ≥ 0.9 gas-flare behaviour in that file's attrs; ocean coordinates (lon 8.7–10.0E).

## 7. Claim register entry

| field | entry |
|---|---|
| Claim | SLSTR L2 FRP count closure: `xfdumanifest nbFire* == len(fires) == count(flags & alarm_bit)` and per-fire `(j,i)` set == alarm grid set, per FRP file (`_in/_an/_bn`). |
| Decidability | **Decidable, exact-int, Branch A** (summary exists in manifest — not in FRP_*.nc). FRP-sum subclaim: **absent** (no stored sum anywhere) → not decidable, excluded from claim. |
| Tolerance | Zero tolerance: integer equality + set symmetric-difference = 0. No float envelope needed (no stored FRP sum). |
| Provenance gate form | Per-file **MD5 from `xfdumanifest.xml`** vs downloaded constituent bytes (verified 7/7, exact size vs Nodes). OData product MD5+BLAKE3: **do not gate** — pin inconclusive (zip unobtainable via this client, 401 DAT-ZIP-609; structural zip-size evidence only). True BLAKE3 required if ever gating on it (BLAKE2b-256 ≠ BLAKE3). |
| Evidence | This directory: `decision.json` (4/4 exact), `summaries_extracted.json`, `download_record.json`, `inventory.json`, `inventory_an_bn.json`. |
| Reuse vs VIIRS checker | Reuse the pattern (supplier summary vs recomputed count; schema-driven flag parse; fill/sentinel exclusion; set-closure at per-fire positions). Do **not** reuse any supplied-sum accumulation envelope — SLSTR stores no FRP sum, so that subclaim class does not transfer. New SLSTR-specific handling VIIRS pattern lacks: per-file alarm-bit schema (`_in` 32768 vs `_an/_bn` 128), `nbFire_*` suffix→file mapping, 0xFFFFFFFF fill grid, −1 channel sentinel (`FRP_MWIR` on SWIR fires). |
| Download budget | Pip (uv, into `pylibs/`): h5py 2.9 MiB + numpy 5.3 MiB + blake3 ≈ **9 MiB downloaded** (33 MB unpacked on disk; `pylibs/` removed after verification — reinstall: `uv pip install --python .venv/bin/python --target artifacts/modis-slstr-reopen/evidence/slstr/pylibs h5py blake3`). Data: S3 bodies 5,634,654 B + probes <3 KB. **Total ≈ 15 MB ≤ 80 MB.** Two full `$value` zips would have been ≥90.9 MB (minima found) — over cap regardless of the 401. |

## 8. Files in this evidence dir

Scripts: `probe_mint_query.py`, `query_candidates.py` (orderby timeout — superseded),
`query_candidates2.py`, `probe_nodes_and_small.py`, `probe_audience.py`, `probe_s3.py`,
`probe_s3_frp.py`, `download_products.py`, `download_extra_an.py`, `inspect_frp.py`,
`inspect_an_bn.py`, `extract_summaries.py`, `decide_branch.py` (exploratory),
`decide_final.py` (authoritative). Records: `mint_record.json`, `odata_candidates*.json`,
`probe_nodes_small.json`, `audience_probe.json`, `s3_probe.json`, `s3_frp_probe.json`,
`download_record.json`, `download_extra_record.json`, `inventory.json`,
`inventory_an_bn.json`, `summaries_extracted.json`, `decision.json`.
Data: `products/P1_S3A_2020old/…`, `products/P2_S3B_2026recent/…` (FRP/flags/indices/manifest).
This `REPORT.md`. No credential values or tokens are written anywhere (see §9 check).

## 9. Leakage check

Before finishing: python scan of evidence text files for any `.env` value and for JWT
(`eyJ…`) patterns; report file names only if found. Result recorded in the hand-back
message (scan script run from shell, output names-only). Scripts reference env var
*names* only.
