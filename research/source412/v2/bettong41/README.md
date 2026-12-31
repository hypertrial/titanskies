# Source 412 Derived Replay

Download both ZIPs for [TitanSkies report TS-2026-001, edition 2](https://www.titanskies.com/research/ts-2026-001/v2/) from the [GitHub release](https://github.com/hypertrial/titanskies/releases/tag/paper-ts-2026-001-v2). Run `shasum -a 256 Source412-bettong-4.1.zip Source412-evidence-v1.zip` before extracting anything. Compare both digests with the edition page. Stop if either differs. Edition 2 updates the download instructions and checksum field name. The data and calculations are unchanged.

## Run Offline

Use Python 3.12 on Apple Silicon with macOS 27.3, the tested platform. Install uv and Lean 4.35.0 with elan. The first dependency installation can need a network connection. From this extracted directory, create a fresh environment outside the archive. Keep the two ZIPs and the original source directory intact.

```sh
set -eu
umask 077
export UV_PROJECT_ENVIRONMENT="$(mktemp -d)/env"
uv sync --locked --no-build --python 3.12
uv pip check --offline --python "$UV_PROJECT_ENVIRONMENT/bin/python"
lean +leanprover/lean4:v4.35.0 --version
"$UV_PROJECT_ENVIRONMENT/bin/python" -IB replay.py /path/to/Source412-evidence-v1.zip
```

The Bettong 4.1.0 wheel SHA-256 is `84f4bdfdb7e68dbb54b7435fe87d8dee71fbef0b0c3fca7e727f597ccc7b2fd6`. The unmodified evidence ZIP SHA-256 is `172d7b1b7018bb350467999f99ce5a41779499bf74fb8ce207d905a3ad672a94`. Other hosts can run the original Python checks in the v1 ZIP. Those checks have a different scope.

## What the Checks Establish

The command checks the installed distribution, native proof receipt and input digests before using a temporary extraction. It runs the original component checks, compares the results of science.py with claims.json, repeats the seeded resampling in resample.py and executes OsakaChecks.lean. A nonzero exit means the complete replay did not pass.

| Result | Calculation and scope |
| --- | --- |
| Table 1 | Stream the 708,786 archived decisions and count none, one and multiple matches at all three times. No donors are rediscovered from raw weather data. |
| Table 2 | Parse both records twice, preserving raw tokens. Match the first three fields jointly. Check all eight signed differences, including sea-level pressure as a separate control. |
| Table 3 | Recompute the position rule from retained flags and reconcile all 57 area counts. |
| Daily temperature | Use Bettong sensitivity on the archived hourly changes from a zero origin. Check the 24-hour frame, reproduction filter and signed threshold. |
| Figure 1 and Table 4 | Reconstruct the two event dates and five references from retained contributions and daily values. Use exact scores, threshold decisions, leave-one-out ranks and both block lengths. The Lean program checks arithmetic on embedded inputs. |

The companion does not contain raw observations, private study ledgers or a new acquisition. It cannot establish how the original sample was selected or what caused any discrepancy. The search of retained projections and the 492-source checks require the private study. The study reused a separately reviewed forecast reconstruction. Preserve the terms, source credits, ECMWF notice and limitations in the original ZIP. No new distribution rights are asserted.

## Rights and Attribution

Credit Mateusz Faltyn, *Evidence of Cross-Station Misattribution in GHCNh Source 412*, TitanSkies, Hypertrial Labs, TS-2026-001, edition 2, and the [supporting dataset](https://github.com/hypertrial/titanskies/releases/tag/paper-ts-2026-001-v2). Identify changes and retain source credits, notices and license links.

- The MIT License below covers our original software and configuration in replay.py, science.py, pyproject.toml and uv.lock. Dependency metadata identifies separately licensed packages. The ZIP does not distribute those packages.
- [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) covers original documentation in README.md and original selection, arrangement and calculations in claims.json to the extent the authors hold those rights. The JSON includes converted values, signed differences, counts, rainfall contributions and forecast scores derived from the v1 evidence. Values in the checks retain their provider terms. License texts and third-party notices retain their own terms.
- See Source412-v1/RIGHTS.md for the underlying archive and Source412-v1/PROVENANCE.md for source limitations. The following notices apply also to the derived values here.

## ECMWF notice

This document and the derived data and results are based on data and products of the European Centre for Medium-Range Weather Forecasts (ECMWF).

Copyright © 2026 European Centre for Medium-Range Weather Forecasts (ECMWF). Source: https://www.ecmwf.int. This data is published under a Creative Commons Attribution 4.0 International (CC BY 4.0): https://creativecommons.org/licenses/by/4.0/.

ECMWF does not accept any liability whatsoever for any error or omission in the data, their availability, or for any loss or damage arising from their use.

The author selected the nearest grid point, differenced the 24- and 48-hour accumulations, converted metres to millimetres, rounded the results and calculated forecast scores. IFS-derived values occur in Osaka tables and in `osaka/OsakaChecks.lean`; retain this notice and the applicable terms when sharing them separately. See [ECMWF's additional terms](https://apps.ecmwf.int/datasets/licences/general/). No provider endorsement is implied.

## Other source material

- NOAA GHCNh: Menne et al. (2023), [Global Historical Climatology Network hourly](https://doi.org/10.25921/jp3d-3v19), v1.1.0, 18 December 2026 edition, data year 2026, accessed 21 December 2026. NOAA identifies its rights as [CC0 1.0](https://data.noaa.gov/waf/NOAA/NESDIS/ncei/aim/iso/xml/C01688.xml). Substitutions and summaries are author calculations.
- NOAA Synoptic Summary of the Day, version 2: Menne and Casey (2026), [SSODv2](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly/synoptic-summary-of-the-day), global 2026 and Osaka station 2026 subsets, accessed 21 December 2026. NOAA identifies its rights as [CC0 1.0](https://data.noaa.gov/waf/NOAA/NESDIS/ncei/aim/iso/xml/C01690.xml).
- NCEP ADP Global Surface Observational Weather Data, provided by [NSF NCAR GDEX, dataset d461000](https://gdex.ucar.edu/datasets/d461000/), [doi:10.5065/4F4P-E398](https://doi.org/10.5065/4F4P-E398), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The retained set was assembled on 21 December 2026 and checked locally on 24 December 2026. Original transfer dates and mirrors are unresolved. The author decoded and matched reports, converted units and calculated differences and substitutions. Carry the dataset credit, DOI, license and modification statement with separately shared excerpts. The license describes the GDEX collection and does not override rights held by other contributors.
- Latvian Environment, Geology and Meteorology Centre, [station catalogue](https://data.gov.lv/dati/eng/dataset/hidrometeorologiskie-noverojumi/resource/c32c7afd-0d05-44fd-8b24-1de85b4bf11d) and [hydrometeorological observations resource](https://data.gov.lv/dati/eng/dataset/hidrometeorologiskie-noverojumi/resource/339f73e4-20cf-4cea-be65-dcfd4b3b742c), CC0 1.0. Comparison results and queries are included; raw responses are excluded.
- Japan Meteorological Agency observations: see the Osaka and Kagoshima source links and time conversions in `Source412-v1/osaka/README.md` in the separate evidence ZIP, and [JMA terms](https://www.jma.go.jp/jma/en/copyright.html). JMA applies [Public Data License 1.0](https://www.digital.go.jp/en/resources/open_data/public_data_license_v1.0) unless separately indicated and permits CC BY 4.0 use for covered material. Mateusz Faltyn converted and aggregated the hourly observations. JMA did not produce this analysis.
- NOAA [GFS](https://registry.opendata.aws/noaa-gfs-bdp-pds/): the author sampled, differenced, converted and rounded forecasts. The retained forecast responses are dated 24 December 2026. These are modified results. No NOAA affiliation or endorsement is implied.

## Software License

MIT License

Copyright (c) 2026 Hypertrial Labs

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
