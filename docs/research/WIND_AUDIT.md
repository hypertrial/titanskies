# Atmospheric Wind Integrity

The local study tests whether reported layer counts can describe the good wind vectors in each GOES Derived Motion Winds file. It also tests whether duplicate handling could change an individual wind, a quality decision or a gridded mean. These questions require different evidence.

## Run Locally

Use the public checkout with Python 3.12 and the locked research dependencies. The optional legacy extra supplies ecCodes for local BUFR imports. The previous eight-product pilot must be present under the configured research root, including its input manifest, observations CSV and original wind files. Its records are read-only discovery data.

```sh
.venv/bin/python scripts/research.py winds doctor
.venv/bin/python scripts/research.py winds inventory
.venv/bin/python scripts/research.py winds freeze
.venv/bin/python scripts/research.py winds run --workers 6
.venv/bin/python scripts/research.py winds expand
.venv/bin/python scripts/research.py winds run --workers 6
.venv/bin/python scripts/research.py winds report
.venv/bin/python scripts/research.py winds export
.venv/bin/python scripts/research.py winds verify
```

Use `winds status` during a run. Repeat `run` after an interruption or `retry` for failed work and transient transfers. A quarantined identity remains visible. Use `verify --id FILENAME` for the complete evidence record of one input. Work is local at `.cache/research/wind-audit-1/` or under the selected research volume. The CLI holds the archive writer lock for mutations, checks volume identity and keeps working on battery. No scheduler or hosted runtime is involved.

The selection is immutable after freeze. The first step seals dates and hypotheses before fetching observations. Inventory snapshots record even empty prefixes. The file manifest binds the selected names, alias URLs, expected sizes, ETags and revisions. Duplicate inventory keys must agree on size and ETag. An object's SHA-256 binds subsequent reads and the result. The ledger charges the reserved size on a failed or interrupted transfer. Successful downloads count actual payload bytes. The network ceiling is 60 GiB including inventory and retries, with an initial ceiling of 52 GiB. The maximum retained input allocation is 40 GiB, with 1 GiB reserved for external sources. Preflight rejects selections that cannot fit. All study originals remain in place. No data from other studies is evicted.

Each science worker processes one file at a time. Memory pressure reduces the active batch. The acquisition queue can overlap up to four network waits per configured worker, subject to the overall request and space limits. The volume must keep 40 GiB free. Temporary report creation requires another 10 GiB of headroom. Small per-file stages use atomic replacement and the SQLite transaction log. Keep generated input, evidence, briefing and report directories out of Git.

## Frozen Comparisons

1. Retain all earlier wind pilot cases as discovery, including prior expansions and the identity quarantine. Exclude previously examined identities across revisions. Avoid prior pilot dates when assigning confirmation days.
2. Inventory all six DMW and clear-sky water-vapor prefixes for GOES-16 and GOES-18 from September 26 through October 10, 2024 UTC. October 3 is its own transition period. Use the latest creation time per platform, product, channel, mode, sector and start. Analyze alternative revisions separately. An identity failure in the latest file does not promote an older version.
3. Check September 5 and 19 and October 17 and 31 at 00, 06, 12 and 18 UTC. Sample two rotating UTC hours on monthly dates starting November 2024, and four hours daily in the latest seven complete days. The operational East satellite changes to GOES-19 after the April 2025 handover. File-level product version provides a separate observed transition bracket.
4. Reserve two entire dates on each side of the rollout and about one fifth of monthly dates. Freeze the screening ledger, observed rates and directional prediction before evaluating any confirmation data. Compare matching weekdays, channels, variants, sectors and UTC hours within each phase. Weight common strata equally within a day and days equally across pairs. Generate 10,000 deterministic paired day resamples with percentile intervals when at least three pairs exist. Only Monday overlaps in this confirmation split. Treat the unmatched days and auxiliary contrasts as descriptive.
5. Select one follow-up from screening alone. Cover conflicts, unexpected versions, external mismatches, conditional contradictions and unexplained counts on up to three dates per satellite and reason. Use neighboring hours and offsets of seven and 21 days where available. Respect previously seen identities, excluded dates, operational periods, the remaining byte budget and a ceiling of 10% of the original latest observations. Preserve follow-up labels.

## What the Tests Establish

- **Observed discrepancy** compares the sum of published layer counts with the number of stored DQF-zero vectors having usable speed. Report empty files, invalid fields, changed revisions, identity mismatches and reader disagreements separately. The main rates require a latest file with at least one good wind and both decoders agreeing on vectors and counts.
- **Conditional contradiction** requires exact integer counts, valid flags, consistent raw metadata and complete, unique membership of each eligible vector in disjoint declared pressure intervals. The machine field `formal` refers only to this final-file interpretation. The alternate half-open layer assignment uses boundaries at 100, 400, 700 and 1,000 hPa, with the final endpoint included. Continuous rounding cannot change integer counts once membership is fixed. An unobserved processing population can produce a different answer.
- **Quality fractions** test whether the reported good count, or alternatively the retained count, could arise from one integer denominator across all categories. This assumes exhaustive exclusive categories and nearest binary32 rounding. Both endpoints of a rounding interval are allowed. An infeasible set under these assumptions is a diagnostic. The standalone replay uses integer constraints in Z3. Unknown and capped searches remain inconclusive.
- **Moment reconstruction** bounds extra speed sums using binary32 mean intervals, available speeds and the reported count. Squared speeds provide a necessary population-variance check. The replay package separately tests input rounding, summation, population versus sample deviation, extrema, conditional pressure-layer assignment and bounded combinations of repeated retained speeds. A matching speed cannot establish a missing vector's direction, location or identity. The producer's intermediate arithmetic is unknown.
- **Duplicate sensitivity** groups finite latitude, longitude and pressure keys exactly with two methods, then repeats at three decimal places. Compare meteorological components using eastward = −speed × sin(direction) and northward = −speed × cos(direction). Count conflicting groups at 1, 2, 5 and 10 m/s. Test first, last, good quality, nearby consensus, and optional quality-index or expected-error selection where supplied. A mean-vector benchmark measures within-group variation. Compare per-file density, availability and vector-mean changes in hourly pressure-layer bins at 0.25°, 0.5° and 1°. A repeated identical row can still change weighting in a grid cell.
- **External observations** compare nearest eligible winds against five Gulf and southeastern U.S. IGRA stations. Require usable pressure, speed, direction, release time and level elapsed time. Primary and tighter limits are respectively 60 and 30 minutes, 150 and 75 km, 50 and 25 hPa. Launch location approximates the balloon position. Report speed bias, circular direction error and RMS vector difference on shared matches. Repeated levels are correlated. Interpolate Helene and Milton tracks to separate the inner 300 km and 300–800 km bands. Compare with matched files and repeat excluding storm-exposed files.
- **Attribution** compares timing, changing version, pressure boundaries, prior quality filtering, neighboring summaries, revisions, duplicate conflicts and external lineage. The announcement documents intended duplicate handling. Confirming exact processing order or a producer defect would require direct producer evidence. These analyses cannot establish forecast impact.

## Imports and Evidence

Use `winds import --source goes --directory PATH` for original frozen NetCDF assets. Each new archive write rechecks the free-space reserve. Discovery files must still match the originals in the read-only pilot archive. An alternate copy cannot substitute for a missing or changed original.

For `bufr`, `diag` or `pqi`, place a JSON manifest beside each input with `type`, `observation` (selected GOES filename), `source_url` (public HTTPS), `path` (relative input name) and `sha256`. No tokens or credentials belong in these files. The importer stages and checks the input before publishing it locally. Reusing a digest within the same import directory requires identical source and observation details. Verification checks the saved receipt against the sealed comparison for late imports. A match also requires internal source identity and supported units. A missing lineage field leaves the comparison unavailable. Late imports are separately sealed against an existing result and never change a completed primary comparison.

The snapshot directory contains the decision PDF, eight figures, offline interactive HTML, technical report, unsent briefing, CSV, Parquet and a DuckDB database. Empty export tables are omitted. The independently runnable example package includes originals, checksums, evidence, source references, hypotheses and `replay.py`. Use Python with NumPy, h5py and z3-solver. The standalone script runs without the repository or an internet connection. A successful evidence replay can coexist with a scientifically partial study.

## Sources and Terms

Read-only anonymous HTTPS sources, reviewed December 15, 2026. Credit NOAA and preserve original provenance, timestamps and notices. U.S. government information may be reused subject to the provider's notices and third-party restrictions. No endorsement is implied. The [NOAA disclaimer](https://www.noaa.gov/disclaimer) and [NCEI data access guidance](https://www.ncei.noaa.gov/) apply.

| Public Hosts | Purpose |
| --- | --- |
| noaa-goes16.s3.amazonaws.com, noaa-goes18.s3.amazonaws.com, noaa-goes19.s3.amazonaws.com | [GOES open data](https://registry.opendata.aws/noaa-goes/), original DMW and DMWV files |
| noaa-gfs-bdp-pds.s3.amazonaws.com | [GFS archive](https://registry.opendata.aws/noaa-gfs-bdp-pds/), inventory for possible distributed winds |
| www.ncei.noaa.gov | [IGRA](https://www.ncei.noaa.gov/products/weather-balloon/integrated-global-radiosonde-archive) station records and fixed-width specification |
| www.nhc.noaa.gov | [HURDAT2](https://www.nhc.noaa.gov/data/), Atlantic best tracks |
| prod-east-goes.woc.noaa.gov, ospo.noaa.gov, www.ospo.noaa.gov | [PR.13.10.00 notice](https://prod-east-goes.woc.noaa.gov/data/messages/2024/09/MSG_20240925_1830.html), [PUG volume 5 section 5.18](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf#page=455), handover and archived algorithms |
| www.star.nesdis.noaa.gov, scijinks.gov | [Enterprise Winds ATBD v4.4](https://www.star.nesdis.noaa.gov/goesr/documents/ATBDs/Enterprise/ATBD_Enterprise_Derived_Motion_Winds_v4.4_2025_11_01.pdf), archived v4.3 if available |

The later PUG and ATBD describe possible interpretations of the earlier files. They cannot independently establish which code ran in 2024. Source receipts distinguish unavailable documents and preserve hashes of retrieved copies.
