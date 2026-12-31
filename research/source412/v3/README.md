# Verify the Source 412 Edition 3 Evidence

Use these checks for `paper-ts-2026-001-v3`. Use the identical edition 2 scientific evidence and companion, including their provider credits and rights notices. The pinned archives are:

| File | SHA-256 |
| --- | --- |
| Source412-evidence-v1.zip | `172d7b1b7018bb350467999f99ce5a41779499bf74fb8ce207d905a3ad672a94` |
| Source412-bettong-4.1.zip | `0616a78312ac83ce6fb586ccba5fcaab7e11f6960c48dc16e88aba0d15493bd3` |

From the reviewed methods checkout, prepare a new candidate and verify it offline with Python 3.10+:

```sh
python3 -B research/source412/v3/prepare_release.py --evidence /path/Source412-evidence-v1.zip --companion /path/Source412-bettong-4.1.zip --commit '<full-reviewed-commit>' --output /path/new-candidate
python3 -I -B research/source412/v3/verify_release.py --directory /path/new-candidate --commit '<full-reviewed-commit>' --sha256sums-sha256 '<independently-reviewed-SHA256SUMS-digest>'
```

The exact assets are the two archives, `README.md`, `verification.json` and `SHA256SUMS`. The checksum and methods commit must be reviewed independently. See the [paper catalog](../../../PAPERS.md) for published pins. The manifest uses the existing `source412.release-verification/2` schema with the edition 3 tag. The original archive's portable replay checks derived arithmetic; it does not authenticate observations or reconstruct acquisition. The companion's native replay requires its documented trusted macOS environment and is not run by this portable check. See [edition 2](../v2/README.md) for scientific scope.

After separate authorization and immutable publication, omit `--directory` to verify public assets, and run `gh release verify paper-ts-2026-001-v3 --repo hypertrial/titanskies` separately. The edition 3 workflow executes these checks only when manually dispatched and never publishes.
