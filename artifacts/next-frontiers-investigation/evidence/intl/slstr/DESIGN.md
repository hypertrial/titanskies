# Sentinel-3 SLSTR L2 FRP — metadata settled, internal summary UNVERIFIED (Lane C task 3)

Credential gate (fresh): `CDSE_TOKEN` ABSENT. No authenticated download attempted.
Records: `odata_probes.json` (initial queries), `followup.json` (full entity + Nodes traversal).

## Fresh CDSE OData queries (anonymous, recorded verbatim in evidence)

1. `GET https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter=contains(Name,'SL_2_FRP')&$top=3&$select=Name,Id,ContentLength,S3Path`
   → 200. First: `S3A_SL_2_FRP____20201117T154352_20201117T154652_20201118T205142_0179_065_139_5400_LN2_O_NT_004.SEN3`,
   Id `0a9798ab-9366-4fa3-80e7-eaae981d7dcf`, ContentLength 68,757,484,
   S3Path `/eodata/Sentinel-3/SLSTR/SL_2_FRP___/2020/11/17/…`.
2. Full entity (no `$select`/`$expand`): `GET …/odata/v1/Products(<Id>)` → 200, keys include **`Checksum`**:
   `[{MD5 51a549604e745eaa1ddd0c5be5ab252b}, {BLAKE3 3a7aef63252ae99836424187406244d60fc3fcd894e403ec0240a700f1b7419a}]`
   (ChecksumDate 2025-11-10). **Settles checksum fields MD5+BLAKE3 for SL_2_FRP**, same catalogue form as S5P
   (fresh S5P comparison product also carries MD5 `6cf4d3cb…` + BLAKE3 `035f7ead…`, matching scout).
   Note: `$expand=Checksum` and `$expand=Attributes,Checksum` → **400** (recorded); use the plain full-entity GET.
   `…/Products(<Id>)/Checksum` → 404. Supplier gate: MD5 (32-hex) and BLAKE3 (64-hex) both gate-ready.
3. Nodes listing (anonymous!): `GET …/Products(<Id>)/Nodes` → 200 (`ChildrenNumber:16` for the .SEN3 folder);
   `GET …/Nodes(<SEN3 name>)/Nodes` → 200 with all 16 children + ContentLength each:
   `FRP_in.nc` **208,677 B**, `xfdumanifest.xml` 130,926, `indices_in.nc` 915,410, `flags_in.nc` 1,566,640,
   `geodetic_in.nc` 7,462,714, `geodetic_fn/tx`, `cartesian_*`, `geometry_tn.nc` 3,418,475,
   `met_tx.nc` 34,168,222, `time_in.nc` 64,489, `quicklook.jpg` 8,657 (full list in followup.json).
   So `.SEN3` = folder of per-strip NetCDFs (SAFE-like), FRP data concentrated in the small `FRP_in.nc`.
4. Anonymous download probe (fresh): `GET https://download.dataspace.copernicus.eu/odata/v1/Products(<Id>)/$value`
   with `Range: bytes=0-1023` → **401 `{"code":"DAT-ZIP-604","message":"Token not found"}`** (same as scout).
   Node-content GETs are likewise token-gated (scout). Listing metadata ≠ file access.

## What remains UNVERIFIED (honest boundary)
Whether any variable inside `FRP_in.nc` (or `xfdumanifest.xml` metadata) stores a summary scalar
(count of fire/alarm pixels, summed FRP, per-strip or per-product) is **not knowable anonymously**:
the OData Nodes API exposes names/sizes only, no variable inventory. No claim is contracted on it here.

## Conditional claim sketch (two branches, decided by one download)
Pre-flight inspects, in order: (1) `FRP_in.nc` variables/attrs (fire_mask/alarm flag, FRP variable,
any `*_sum`/`n_fires`-like scalar or group), (2) `xfdumanifest.xml` metadata section, (3) `flags_in.nc`/`indices_in.nc` only if (1) is bare.
- **Branch A (summary exists):** `n_fires == count(fire_mask == alarm)` (exact-int) and/or
  `stored_FRPSum == Σ exact-rational float32 FRP over alarm pixels` within provider-accumulation envelope
  (½ ulp at stored magnitude + float32 accumulation model, VIIRS supplied-sum precedent; pin accumulation order from residuals).
  Provenance: OData MD5/BLAKE3 vs downloaded .SEN3 bytes (verify caliper: which checksum covers the zip assembly — pin at fetch).
- **Branch B (no summary):** per-pixel closure only: `FRP finite ⟺ fire_mask==alarm` over the FRP strip grid,
  plus dimension/coordinate closure. Decidable, low yield (GLM-closure class) — rank drops below MODIS.

## REOPENING TEST (exact, deferred deliverable)
Gate: env `CDSE_TOKEN` present (free CDSE account, OIDC token obtained by the user; never logged).
Minimal sample: **2 products** — the metadata sample above (S3A 2020-11-17) + one current-era S3B product
(same OData query with `$top`+Name filter for a 2026 S3B_SL_2_FRP product; record its Id/MD5/BLAKE3 first).
Steps: (1) `GET …/Products(<Id>)/$value` with `Authorization: Bearer $CDSE_TOKEN` (download .SEN3 zip, 68 MB each —
note: this exceeds this lane's ≤60 MB budget, which is why it is deferred, not attempted);
(2) verify MD5+BLAKE3 against OData Checksums; (3) unzip listing vs Nodes inventory (names+sizes must match);
(4) open `FRP_in.nc` + `xfdumanifest.xml`: inventory all variables/attrs, decide Branch A/B;
(5) if A: pin accumulation envelope on both samples before contracting. Status until then: **deferred-credential**.
