# Eight-Product Satellite Verification Pilot

This is a local research workflow. It has no publisher, public API, scheduler, paid source or production dependency. Original studies remain under their frozen policies. Keep downloaded objects, reports, receipts and exports out of version control.

## Run and Resume

Use Python 3.12 and the locked research environment from the public checkout.

```sh
uv sync --frozen --extra research
.venv/bin/python scripts/research.py pilot doctor
.venv/bin/python scripts/research.py pilot inventory
.venv/bin/python scripts/research.py pilot freeze
.venv/bin/python scripts/research.py pilot run --workers 6
.venv/bin/python scripts/research.py pilot status
.venv/bin/python scripts/research.py pilot verify
```

Inventory queries public listings, caches them and estimates maximum initial payload. Freeze seals selection before observing scientific outcomes. Run resumes completed work by policy, screens, freezes eligible follow-up decisions, opens withheld observations, performs one targeted expansion, rebuilds the report and replays evidence. An invocation can succeed with partial coverage. Check the JSON `complete` field, counts, primary comparisons and errors.

Use `--product` with `winds`, `imagery`, `landsat`, `lightning`, `fire`, `clouds`, `imerg` or `viirs` to limit the run. Use `retry` for recoverable failures, `expand` to resume eligible follow-up, `report` for an offline rebuild and `verify --id ID` for a retained observation. A change to a scientific adapter or dependency lock creates a separate result policy. Never relabel earlier evidence. The previous study can be checked independently with `scripts/research.py audit verify` in the project environment.

If an input for a completed observation was evicted or is missing, `pilot retry --id ID` can download it again within the remaining transfer budget. It checks the sealed source hashes and replays that observation. An offline import can also restore a missing external source. Repeat imports check the supplied bytes and checksum even for completed observations. A conflicting file cannot overwrite a registered source. Confirm the exact product, revision and requested subset before importing. A readable container alone does not establish scientific identity.

The selected research volume contains `pilot-1/`. The default is `.cache/research/pilot-1/`. Use `report/index.html` locally and see `results/` for DuckDB, CSV, Parquet, source inventories and the summary. Replay receipts and examples reference the original bytes in the local archive. Copy the entire pilot directory and retain the code revision and locked environment to move a study. A replay validates retained files and recalculates all conditional contradictions and selected controls with both readers. This does not independently establish the provider's private implementation.

The report, tables and examples are staged together. The final `exports.json` records the policy, evidence digest and file hashes. Full `pilot verify` checks those hashes and detects an interrupted publication. Run `pilot report` and then `pilot verify` to recover stale or incomplete exports. A targeted `verify --id` checks only the selected observation and its inputs. It does not certify the entire archive.

## Acquisition and Storage

NOAA observations come from the [public GOES archive](https://registry.opendata.aws/noaa-goes/). The external inventories use USGS LandsatLook STAC and NASA CMR. Only registered HTTPS hosts are accepted. Redirects to authentication are blocked. For providers accepting bearer authentication, configure existing credentials locally through `EARTHDATA_TOKEN` or `USGS_TOKEN` outside the repository. Never put credentials in commands, reports or manifests. The CLI does not create accounts or purchase access. A catalog match alone supplies no scientific evidence.

The local source registry is in [transfer.py](../../research/pilot/transfer.py) and [protocol.py](../../research/protocol.py). Attribute NOAA for GOES, USGS for Landsat and the responsible NASA science teams for IMERG and VIIRS. Follow each collection's terms and citation guidance. Keep original files and derived examples local. A failed initial access check pauses remote acquisition for that product stage. Cached inputs remain eligible. A blocked screening observation leaves the product's withheld sample pending.

If sign-in is required, use free official downloads. The frozen asset names and requested subset URLs are in `results/inputs.json` and the corresponding product inventories. Supply a flat directory of original files under those exact names. For IMERG supply the requested NetCDF regional subsets, including their time and geographic coordinates. Include a file named `<asset>.sha256` with a trusted SHA-256 when available. The importer checks size, format, supplied digest and previously recorded bytes. A locally computed hash establishes future identity, not supplier authenticity. Unconfirmed Landsat lineage or unverified source provenance precludes a verified contradiction.

```sh
.venv/bin/python scripts/research.py pilot import --product landsat --directory /path/to/inputs
.venv/bin/python scripts/research.py pilot import --product imerg --directory /path/to/inputs
.venv/bin/python scripts/research.py pilot import --product viirs --directory /path/to/inputs
.venv/bin/python scripts/research.py pilot run --product overlap
```

Imports stay offline. Run the online overlap stage separately after VIIRS collection to obtain up to 20 matched GOES scans. The comparison uses time and quality screening with centre projection. Multiple VIIRS records can fall in a single GOES cell. Full ground-footprint intersection, obscuration and retrieval uncertainty are unresolved. Differences cannot establish fire occurrence, missed detections or a sensor defect.

The pilot allows battery operation, up to six workers and memory-dependent parallelism. It preserves a 40 GiB filesystem reserve, caps retained inputs at 40 GiB and bounds temporary acquisition batches at 10 GiB. Transfer reservations limit initial acquisition to 48 GiB and total transfer to 60 GiB. Interrupted transfers can be charged conservatively. Source sizes are upper bounds for external products. Protect fire observations, anomalies, follow-ups, historical controls, withheld samples and replay examples. Only reproducible completed routine GOES inputs from this pilot may be evicted. Source mismatches are quarantined separately. Never remove earlier study archives to make space.

## Study Design

| Product | Core units | Primary comparison |
| --- | ---: | --- |
| Winds | 600 | Published atmospheric layer sums against quality-zero records and the total vector population |
| Imagery | 128 band pairs | Same scan, sector, band and grid, then reflectance or Planck conversion with interior-code packing bounds |
| Landsat | 20 Level 1 and 2 scene pairs | Collection 2 Tier 1 pixel and saturation flags, clear-bit logic |
| Lightning | 300 triplets | Central event, group and flash links with neighbor diagnostics, timing and energy |
| Fire | 2,000 | M1 and M2 on two platforms, count reconciliation and all-grid power positivity |
| Clouds | 200 | Four-class counts, proportions, total and common-valid binary classification |
| IMERG | One month | February 2024 Final V07, 1,392 half hours, daily and monthly products, 25–32° N and 97–87° W |
| VIIRS | 100 swaths | Collection 2 375 m fire masks, record indices, power and confidence |

Each GOES satellite uses four sets of five observation hours across May–June 2025 and 2026. Hold out complete hours per stratum, with one of four imagery pairs per band and satellite withheld. The historical GLM samples are diagnostics only. The original 18 UTC discovery examples are excluded. Imagery uses two UTC hours and cannot support comprehensive day/night claims. Count individual scans or matched groups separately from individual checks. The satellite sectors move. Samples within an hour are correlated. Targeted follow-up observations must remain separate from prevalence calculations.

VIIRS fallback dates retain the requested stratum in `results/inputs.json`. Read `acquisition_utc` and `fallback` for the actual swath time. New selections reserve withheld days first and exclude other revisions of a selected acquisition. The IMERG inventory requires all 29 daily files. Both readers check embedded CF times against the expected intervals. Negative and nonfinite rainfall values are excluded. A comparison with no usable cells is unavailable.

A single independently supported contradiction or recurring supported screening discrepancies in three units can trigger one bounded follow-up of up to one quarter of that product's target, subject to available alternatives and budget. IMERG uses spatial controls in the same month. All processed inputs receive two reads. Agreement of diagnostics is weaker than a proof. Numerical screening uses a relative difference of 2^-20 for cross-reader floating-point diagnostics. Candidates require exact equality of the evidence fields, complete inputs and a documented claim. See `plan.json` for pinned references and interpretation boundaries.

- Wind summaries may be computed before filtering. Check layer boundaries, speeds, pressure, reported outliers and quality fractions. A surplus does not prove that vectors were lost.
- Fire minima require unpacked float32 power values in MW, the documented 0–200,000 MW range, matching mask and quality definitions, and explicit minimum and count methods for the same population. A reported zero with a reconciled nonempty population and a strictly positive valid power grid after rounding and clipping is a conditional contradiction under file metadata. The stricter guide excludes zero. A passing sign test says nothing about exact magnitude. Other summary statistics are exploratory.
- Imagery checks interior values under a nearest-rounding model with widened coefficients. Lightning energy and timing depend on packing and grouping. Neither check establishes absolute calibration.
- For [Landsat](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands), preserve grid identity without resampling. For [IMERG](https://gpm.nasa.gov/sites/default/files/2023-07/IMERG_TechnicalDocumentation_final_230713.pdf), account for the calibration ratio limits of 0.2 and 3. Never replace missing values with zero. For [VIIRS](https://www.earthdata.nasa.gov/s3fs-public/2024-07/VIIRS_C2_AF-375m_User_Guide_1.0.pdf), keep alternative index interpretations exploratory until the archived version is verified.

Core figures include independently agreed comparable results only. Empty or incomplete lightning link populations are inconclusive. The report keeps blocked, pending and quarantined units separate from numerical results. The weighted research ranking requires at least 80% of target units processed and at least one independently supported primary comparison. It discloses comparable coverage and separates summary issues from pixel flag conflicts. Scores describe follow-up priority. They do not estimate defect probability or actual harm.

## Validation

Run `scripts/verify-fast`, `.venv/bin/python -m pytest tests/research -q`, `.venv/bin/python -m mypy research/pilot`, `.venv/bin/ruff check research/pilot tests/research/test_pilot*.py` and the two offline replay commands. Tests use synthetic inputs and require no NASA or USGS account. Manual CI and the weekly hosted Heavy workflow run `scripts/verify-checks` and the research suite. Routine PR and push checks skip research tests.
