# Verify the Source 412 Results

The [edition 2 release](https://github.com/hypertrial/titanskies/releases/tag/paper-ts-2026-001-v2) contains the original data and the revised [Bettong replay](bettong41/README.md) for [TS-2026-001](https://www.titanskies.com/research/ts-2026-001/v2/). Only the distribution instructions and digest field changed in the companion. Check both downloads against the edition page before extraction.

| File | SHA-256 |
| --- | --- |
| Source412-evidence-v1.zip | `172d7b1b7018bb350467999f99ce5a41779499bf74fb8ce207d905a3ad672a94` |
| Source412-bettong-4.1.zip | `0616a78312ac83ce6fb586ccba5fcaab7e11f6960c48dc16e88aba0d15493bd3` |

For an offline check, extract the reviewed data ZIP into a new directory and run `python3 -IB verify.py` in `Source412-v1/`. The calculations cover 708,786 selected disagreements. They cannot establish a network-wide error rate or identify the production cause. Keep the provider credits and rights notices in both archives.

This guide applies to the distinct paper tag `paper-ts-2026-001-v2`. It does not replace the historical edition 1 methods. The release must be published as immutable before verification. Obtain its approved 40-character commit and SHA-256 of `SHA256SUMS` through an independent review channel; values supplied only by the release itself are not independent approval. Use this guide and verifier from that reviewed commit, not an unreviewed branch.

## Verify the Published Release

With Python 3.10 or later, from a checkout at the reviewed commit:

```sh
python3 -I -B research/source412/v2/verify_release.py \
  --commit '<approved-commit>' --sha256sums-sha256 '<approved-SHA256SUMS-digest>'
```

The verifier queries the public GitHub API without credentials. It checks the paper tag resolves to the approved commit, the release is published and immutable, the exact five-asset inventory, the independent digest, the manifest and all asset digests. It safely extracts both ZIP files in a temporary directory, runs the original evidence's portable `verify.py` with isolated Python, and rechecks the release and tag. It exits nonzero on failure. The original evidence digest is fixed in the verifier. This replay checks derived calculations and supplied evidence; it does not authenticate observations, reconstruct acquisition, establish the production cause, or prove prevalence. Companion replay requires the separately documented trusted macOS environment and is not executed by public CI.

Dispatch from the reviewed paper tag. The manually dispatched **Paper Edition 2 Verification** workflow takes the same independently approved inputs and runs on a public Ubuntu runner with read-only permissions. Pull requests run only offline fixture tests. No release is published by this workflow.

## Prepare Candidate Attachments

At the intended release commit, supply the original evidence and newly prepared companion archives. The output directory must not exist:

```sh
python3 -B research/source412/v2/prepare_release.py \
  --evidence /path/Source412-evidence-v1.zip \
  --companion /path/Source412-bettong-4.1.zip \
  --commit '<release-commit>' --output /path/new-candidate-directory
```

The command writes five candidate attachments and prints the digest of `SHA256SUMS`. It does not approve, verify the scientific replay, or publish them. Independently review the commit, files, and digest before publication. The release inventory is exactly `Source412-evidence-v1.zip`, `Source412-bettong-4.1.zip`, `README.md`, `verification.json`, and `SHA256SUMS`.

`verification.json` uses schema `source412.release-verification/2`, with `tag`, `commit`, `assets` (the three payload filenames mapped to SHA-256), and descriptive `key_checks`, `tools`, and `limitations` arrays. `SHA256SUMS` contains one lowercase SHA-256 and two spaces followed by each of those three payload names and `verification.json`; it does not contain its own digest. Its digest must be approved independently.
