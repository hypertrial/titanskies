# Reproduce the Source 412 Technical Report

**Evidence of Cross-Station Misattribution in GHCNh Source 412** · [TitanSkies TS-2026-001, edition 1](https://www.titanskies.com/papers/ts-2026-001/v1/)

The [rainfall investigation](https://www.titanskies.com/rainfall) and the [supporting dataset](https://doi.org/10.5281/zenodo.25607764) have separate citations. The DOI identifies the dataset. The original methods remain available for [station attribution](https://github.com/hypertrial/titanskies/tree/a02d5a25a160f3e0da2166d8c95fd17d610296dc/docs/research/source412) and [Osaka](https://github.com/hypertrial/titanskies/tree/adb7ccee9b9a9bd887dd0255cf33cda440fd9d49/docs/research/source412).

## Replay the Published Calculations

Download the [Bettong 4.1 companion](https://www.titanskies.com/papers/ts-2026-001/v1/Source412-bettong-4.1.zip) and the unchanged Source412-evidence-v1.zip from the dataset. In an empty directory containing both downloads, verify both files before extraction. Stop on any mismatch.

```sh
set -eu
umask 077
shasum -a 256 -c <<'HASHES'
0bae9b1cdc6193003c4237af322ac15ee152e3a6c57a339507d020d6d76041e3  Source412-bettong-4.1.zip
172d7b1b7018bb350467999f99ce5a41779499bf74fb8ce207d905a3ad672a94  Source412-evidence-v1.zip
HASHES
unzip Source412-bettong-4.1.zip
cd bettong41
export UV_PROJECT_ENVIRONMENT="$(mktemp -d)/env"
uv sync --locked --no-build --python 3.12
uv pip check --offline --python "$UV_PROJECT_ENVIRONMENT/bin/python"
lean +leanprover/lean4:v4.35.0 --version
"$UV_PROJECT_ENVIRONMENT/bin/python" -IB replay.py "$PWD/../Source412-evidence-v1.zip"
```

Install uv and Python 3.12. Use elan to install Lean 4.35.0 before starting. Initial setup may use the network. The Bettong wheel was tested on Apple Silicon with macOS 27.3. See the companion README for the wheel pin and rights by component. On other platforms, extract the verified dataset alone and run `python3 -B verify.py` in Source412-v1 with Python 3.10 or later for the original checks.

The companion replays derived decisions, the three-field Latvian match and separate pressure control, order counts, daily temperature sensitivity and the Osaka calculations including resampling and Lean arithmetic. It does not reconstruct the sampling frame or authenticate the original transfers.

## Check the Retained Inputs

The [study protocol](STUDY.md) requires the retained files, independently pinned role plans, two readers for each stream, a separate SQL recount, sampled checks, independent review and a fresh local replay. The 18 December 2026 archive study checked 492 inputs and 2,126,358 search requests for 708,786 selected disagreements. Both weather readers use the same dictionary. One missing weather cycle leaves 885 earlier and 902 later comparisons without coverage. They stay in their denominators. Transfer documentation is incomplete for 108 retained archives.

The forecast check uses a separately reviewed reconstruction of retained messages and gauge windows. It was reused for this edition. The checks cannot establish the production cause, prevalence across the network or an operational forecast effect. Independent checks of a retrospective analysis do not constitute peer review.
