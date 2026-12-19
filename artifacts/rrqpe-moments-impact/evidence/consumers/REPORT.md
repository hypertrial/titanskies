# GOES-19 RRQPE stored scalars — downstream consumer investigation

**Claim under test.** GOES-19 RRQPEF stored `minimum_rainfall_rate` /
`mean_rainfall_rate` / `standard_deviation_rainfall_rate` changed definition
mid-2025 (positive-rate good pixels Jan–May 2025 → all good pixels after),
with no in-file discriminator. Unlike the FDCC minimum scalar (FINDINGS.md:
zero consumers), mean rain rate is plausibly consumed. Who actually consumes
the scalars today, and what is the real-world impact?

Local pins: exact names from `ingest/rrqpe/reader.py` and a real file header
(`header-dump-2025-01-15.txt`). Magnitude (same file, parent scope lane):
stored mean 8.444 vs all-good 0.124 mm/h — a **68×** definition gap; std
13.71 vs 1.95 (7×). Late-era stored mean 0.094 matches all-good. Any
hypothetical scalar-trend consumer spanning the boundary sees a spurious
~98% mean drop in June 2025. GOES-19 nuance: Jan–early-Apr 2025 files are
checkout/test-slot (`orbital_slot=GOES-Test`); operational GOES-East from
2025-04-04/07. Timing note: both PUG v2.5 and v3.0 §5.17 already specify
remaining statistics over good pixels with rate in [0,100) mm/h — i.e. the
post-change definition is the documented spec, and the legacy AWIPS file
was deprecated 2025-06-06 in favour of the Enterprise product (SCN25-13).
The change reads as a spec-conformance fix during that transition, not a
silent redefinition away from spec.

## Verdict (mirroring FINDINGS.md downstream style)

Searches run: 22 WebSearch + 6 WebFetch + 3 code-search engines (GitHub,
grep.app, Sourcegraph — all impaired, see `search-log.md`) + targeted raw
fetches of Satpy/AWIPS/goes2go/OSPO/PC/GribStream primary sources.
Hits classified: **34 rows** in `hits-table.csv` (C1–C16 code, K1–K9
catalogs, L1–L8 literature/spec, O1–O4 operational).

**No downstream consumer of the stored scalars was found** — with one
qualification: this census is weaker than the FDCC one (unauthenticated;
GitHub code search blocked), so "none found" carries wider error bars.

- No paper, code path, catalog band, dashboard, or pipeline reads
  `mean_rainfall_rate` / `standard_deviation_rainfall_rate` /
  `minimum_rainfall_rate` operationally or scientifically. Every named
  ecosystem inspected directly is pixel-only: **Satpy** (`abi_l2_nc.yaml`
  exposes only the `RRQPE` grid), **AWIPS** (both legacy `RRQPE.xml` and
  Enterprise `rrqpe.xml` configure only variable `RRQPE` masked by DQF=0 —
  the strongest single piece of evidence), **goes2go** (generic
  `open_mfdataset`; all found usage selects `["RRQPE"]`), **METplus/MET**
  (no RRQPE use case exists), **MetPy** (generic `parse_cf` on pixels),
  **TUPANN/ML** (GOES-16 pixel fields 2020–2023), **GribStream** (sole API
  parameter is the pixel grid).
- No catalog exposes the scalar as a band/variable — unlike the FDCC
  Source.coop zarr precedent. **Google Earth Engine has no RRQPE collection
  at all** (only FDCC + MCMIP). AWS/NOAA kerchunk registry covers only
  ocean/model outputs (no GOES zarr). Planetary Computer is storage-only:
  COGs are per-2D-band files (0-d scalars cannot be bands) for GOES-16/17/18
  only. NCEI/CLASS/data.gov distribute whole NetCDF files; WEkEO has none.
  File-level mirrors (S3/GCP/Azure NetCDF, THREDDS/OPeNDAP, Panoply) pass
  the scalars through generically — **latent**, the same generic-copy class
  as the FDCC demo zarr, but with no observed consumption.
- Literature is uniformly pixel-based: Tang et al. 2021 (GOES-16 vs
  GC-MRMS), QJRMS 2022, Kuligowski 2016, both FNO papers (incl. the
  July-2025 Texas-flood GOES-19 comparison, which sums 10-min **pixels**),
  SBSR-2025, TUPANN. Exact-name literature searches found **zero** uses of
  the stored summary statistics and no RRQPE scalar climatology/trend study.
- Operationally, the only documented intended use of the scalars is the
  provider's own: PUG §5.17.1 "metadata … supports diagnosis of algorithm
  anomalies." STAR's public validation (ATBD §5.3) works from pixel fields
  vs DPR/MRMS. No public OSPO/NESDIS dashboard trending the stored mean was
  found; if an internal anomaly monitor does trend it, the June-2025 step
  is self-authored (spec-conformance fix) — latent-internal at worst.
  MRMS and CPC MWCOMB are an independent product and a calibration input,
  not scalar consumers. The baseline stream is retired 2026-11-02 in favour
  of the Enterprise pixel+DQF product.

### Severity grading after this investigation

- **Operational impact: negligible observed** — AWIPS (the operational
  display path) provably never reads the scalars (config-level evidence);
  no operational pipeline found reading them. Same grade as FDCC, but on
  weaker census completeness (see limitations).
- **Scientific-literature impact: low observed, moderate latent potential.**
  No published use of the scalars was found (all validation/climatology/ML
  work is pixel-based and unaffected). The latent grade is higher than
  FDCC's "low" because the misuse pathway is more tempting — a one-line
  `ds["mean_rainfall_rate"]` disk-mean time series — and the error is huge
  (68×, spurious −98% step). No evidence anyone has taken it.
- **Archival integrity: low–moderate.** Jan–Jun 2025 GOES-19 files carry
  wrong-definition moments permanently with no in-file discriminator;
  pixels, counts and maximum are intact and every scalar is recomputable
  from the grid. A future fix/reprocessing should be versioned so it does
  not masquerade as a geophysical discontinuity. Whether GOES-16/17/18
  legacy files share the era change was not audited in this lane.

## Limitations (explicit)

GitHub code search was **not** authenticated-complete: local `gh` token
invalid, API 401, web 403. grep.app bot-walled all 7 queries. Sourcegraph
returned 0 matches in observed progress events but was truncated before
completion (forks/archived excluded). Searchcode 404; Debian codesearch
empty. Compensating controls: direct inspection of every ecosystem named
in the task (Satpy, AWIPS goesr configs, goes2go, METplus, TUPANN,
Planetary Computer, GEE tag pages, AWS registries, THREDDS catalog).
Private NASA/NOAA-internal systems and SAS-gated Azure band listings were
not enumerable. A complete authenticated GitHub census (as done for FDCC)
remains the way to upgrade "none found" to "complete population: none".
