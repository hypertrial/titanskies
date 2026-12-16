# Operational Wind Study

The local `wind-trace` command follows GOES derived motion winds into GDAS, GFS
and RAP observation dumps. It never publishes or contacts an agency. A
correspondence in a dump establishes a candidate delivery. Only a linked
operational diagnostic establishing a positive final contribution can establish
use in an analysis. The local experiment measures sensitivity under a simple
model and cannot measure the impact on a NOAA forecast.

## Running the Study

Use the repository Python environment with the research, legacy (ecCodes)
and development extras. The isolated NOAA BUFR reader uses a separate Python
environment. On Apple silicon the included explicit lock is for micromamba
2.10.0. The bootstrap verifies the supplied osx-arm64 micromamba tarball
against its pinned SHA-256 before installing the locked packages. The study
reserves 1 GiB of its 45 GiB transfer budget for this one-time installation.
Skip bootstrap on the configured machine.

```sh
uv sync --frozen --extra research --extra legacy --extra dev
.venv/bin/python scripts/research.py wind-trace doctor
.venv/bin/python research/wind_trace/decoder_bootstrap.py .cache/research/wind-propagation-1 /path/to/micromamba-osx-arm64.tar.bz2
.venv/bin/python scripts/research.py wind-trace freeze
.venv/bin/python scripts/research.py wind-trace run --workers 3
.venv/bin/python scripts/research.py wind-trace status
```

The first freeze fixes yesterday UTC and the following seven days. An explicit
`freeze --first YYYY-MM-DD` is available before the first freeze. A late start
can miss the short public archive. The optional `schedule` command installs
one per-user macOS LaunchAgent on this checkout. It runs immediately, then
hourly while logged in, including on battery. After sleep it checks outstanding
cycles against the feed. The Mac must have access to this directory and the
network. The job does not wake the computer. Its launcher checks hashes of
research Python files and the entry point. After a code change, inspect
`service/stderr.log`, review the changes and run `wind-trace refresh-schedule` to pin the reviewed
source for the next launch. This leaves the current process running.
In `status`, `loaded` means launchd has registered the job and `running` means
the job currently has a process. The job removes itself on successful closure after a 72-hour grace
period. It retains failures for manual retry and stops after another day of
failed finalization. A changed checkout or inaccessible archive can prevent
automatic removal. `unschedule` removes only this installation.

The folder under the configured research directory is
`wind-propagation-1`. One exclusive study writer coordinates with archive
migration. The scheduler uses the same code as `run`. Existing source hashes
are verified on reuse. A failed transfer may resume only with a matching
validator and byte interval. Download reservations count interrupted requests
conservatively. The raw ledger limits the live, GOES, forecast, historical and
metadata groups to 22, 9, 7, 4 and 2 GiB. The study limits retained inputs to
22 GiB within the 30 GiB study budget, bounds concurrency to four workers,
allows 10 GiB temporary space and keeps 40 GiB free. It never evicts earlier
research files. See `study.sqlite` for source URLs, time, byte ranges, hashes,
usage and unresolved issues.

Use `inventory`, `collect`, `decode`, `match`, `assimilation`, `experiment`,
`report`, `export` and `verify` for individual steps. `retry` and `resume`
run the checkpointed pipeline again. Read `report/index.html` offline,
`report/decision.md`, the printable figure and the CSV/Parquet ledgers.
The daily directory retains summaries and coverage. Empty tables remove
old CSV and Parquet exports. Match summaries bind the cross-scan ambiguity
ledger by SHA-256. Rerun `match` before regenerating reports or evidence
from older summaries without this checksum. Source data and results
stay outside Git. To replay a sampled RAP link, extract `evidence.zip` to an
empty folder and run `python -I replay.py` there with NumPy and netCDF4
installed. The archive includes both original files, the selected addresses,
expected hashes, recorded field resolutions and a bit-level reader. The CLI
also checks the replay program against its trusted source before execution.

## Coverage and Interpretation

- Day one calibrates, days two through five screen and days six through eight
  are held out. Each UTC day targets 16 global files across four cycles and
  two systems, plus 24 hourly RAP files. Selected 06 UTC PREPBUFR inventories
  are extra. A missing file stays a gap. The first accepted copy for each
  live path is retained. The collector does not track silent replacements.
- The calibration revealed that the full-disk winds are available on the
  hour. The sealed amendment adds those scans for both satellites. Original
  CONUS and mesoscale targets remain. Repeated source hashes count once.
  Full-disk alternatives for the historical count cases test possible source
  collisions. Earlier archives are read by hash. The historical split uses
  [NOAA Service Change Notice 25-51](https://www.weather.gov/media/notification/pdf_2025/scn25-51_obsproc.v1.2.6_aaa.pdf).
  Coverage of a specific global stream does not determine regional routing.
- NCEPLIBS and an independent reader of compressed NCEP edition 3 tables
  compare every selected vector in supported profiles, including message and
  subset address. This does not validate all other BUFR descriptors. Unsupported
  layouts stay unresolved. Satellite and band must match. Use a broad half-hour
  search window, compare position, pressure and wind within half an encoding
  step, and require one candidate in each direction. Omit speed when testing
  the known maximum. Exclude cross-scan collisions from distinct source
  counts. Report differences from scan start, midpoint, end and a nominal
  grid. Integer truncation was examined after inspecting calibration data.
  Triplet timing and the physical observation time remain unresolved.
- Sample up to 3,000 controls per compatible file and shift at ±6 and ±24
  hours. Repeated comparisons are clustered. Even a low binomial bound does
  not establish definitive lineage. Header-only and channel-free profiles are
  never assigned to a particular GOES scan. Test the exact negative-temperature
  indices independently, with missing values separate from numeric fields.
- The regional experiment uses GFS U/V winds initialized six hours earlier,
  a one-degree grid in two U.S. regions, four pressure levels and 06/18 UTC
  cycles. Compare background only, stored time, midpoint and a shifted placebo.
  Removal of disputed rows stays disabled when membership is unknown.
  Gaussian wind adjustments are advected for one, three and six hours.
  The primary score is the six-hour paired vector RMSE difference at withheld
  IGRA soundings, with station resampling when at least three stations qualify.
  Missing verification never implies zero error. Soundings can arrive late.
  Keep the earlier rehearsal separate from prospective results.

## Local Imports

Run `wind-trace import --source /path/to/file --receipt /path/to/receipt.json`
before finalization. The JSON receipt must contain `type` (`bufr` or `diag`),
`sha256`, `source_url` (approved HTTPS host, no credentials or query),
`system` (`gdas`, `gfs` or `rap`), ISO `day` and integer UTC `hour`.
Only BUFR receipts also have `stream` (`satwnd` or `satwhr`). An import
checks bytes and source format, while the claimed origin and cycle still
require corroboration. Local imports never fill live capture counts.
The diagnostic reader screens NetCDF arrays and provenance. It cannot
authenticate final use from supplied metadata alone. No account, order or
commercial archive is required.
