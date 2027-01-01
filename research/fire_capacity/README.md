# Weekly Fire Capacity Checks

This research package prepares the September through November 2026 GOES-19
FDCC frame. Each of the 13 weeks contains 2,016 five-minute UTC slots.
Use one weekly edition at a time. A scan stays intact so its minimum, maximum
and mean can be checked against the same set of pixels. This package has no
publication or archive acquisition step.

## Reproduce the Checks

Use the repository's Python environment with the locked research extra. Run from
the repository root with a private, already existing scratch directory. Every
output path must be new. A pilot needs 2 GiB above the 40 GiB free-space floor.
The optional exchange checks for 8 GiB above the floor before it starts.

```sh
umask 077
.venv/bin/python -B -m pytest tests/research/test_fire_blocks.py tests/research/test_fire_capacity.py tests/research/test_fire_quarter.py
.venv/bin/python -B -m research.fire_capacity pilot --workers 4 --out "$PRIVATE/pilot.json"
"$BETTONG_ENV/bin/python" -B -m research.fire_capacity.smoke --scratch "$PRIVATE"
"$BETTONG_ENV/bin/python" -B -m research.fire_capacity.smoke --scratch "$PRIVATE" --scans 2016
```

For the optional exchange, use an isolated Python 3.12 Apple Silicon environment
with the approved `bettong==4.2.1` wheel (SHA-256
`cb2d0dbb08c21c747d225c048f677a30a25d26ead6645e4c31b32821df4e23d9`)
and the locked research dependencies installed. Verify the wheel digest before
installation. The command verifies the installed release identity and files before import. The small
exchange tests compare and audit modes with 2,013 missing slots, and controls
for missing or duplicate rows, altered coordinates and payloads, a missing pair,
a wrong verdict and an oversized claim. The larger one exercises audit mode on a complete
synthetic week. Both use the release rule compiler, unit limits, second-reader
subprocess and on-disk row, pair and verdict comparisons.

The pilot creates deterministic full-resolution scenes with different scan
identities and repeated empty, full and mixed patterns. It compares all row
values, reconstructs the planes and measures JSONL row bytes. The weekly estimate
reserves another 256 bytes per slot for pairs and verdicts. The standalone reader
enforces actual output below 6 GiB and individual lines below 48 MiB. The
primary reader rejects scans at or above 8 MiB of held claim rows. A separate
high-entropy test exercises this failure. Smaller weeks cannot fix a single
oversized scan. Keep all intermediate and retained data on private storage.

## Prepare a Pinned Frame

Use trusted SHA-256 values for the frozen input inventory, its sibling
`weeks.csv`, the policy and the reviewed software manifest. Record the complete
environment, engine identity, scientific rules and documents before approval.
The root contains the private `titanskies-data/goes19/week-NN-YYYY-MM-DD`
folders. Planning reads source bytes for hashing only.

```sh
.venv/bin/python -B -m research.fire_capacity plan "$ROOT" "$MANIFEST" \
  --manifest-sha256 "$MANIFEST_SHA" --weeks-sha256 "$WEEKS_SHA" \
  --policy-sha256 "$POLICY_SHA" --software-sha256 "$SOFTWARE_SHA" \
  --out "$PRIVATE/frame.json"
```

Retain the printed plan digest independently. For a weekly run take the
corresponding object from `weeks` and pin its canonical digest. Supply that
object and digest to `adapter.Reader`. List the same canonical week file and
`second.py` with their hashes in the second program bundle. Use the UTC slot
as the source ID in YYYYMMDDTHHMMSSZ form. The engine appends its job path
after the week file argument. Each gap contributes one expected pair and
an explicit UNAVAILABLE during structural audit. Gaps never generate rows.

The primary reader compares unshuffled bytes with native HDF5 reads. The
separate reader visits allocated chunk offsets and reads the compressed bytes
directly from the file. Both use h5py for HDF5 metadata and NumPy for arrays.
Only the observed shuffle and gzip pipelines are accepted. The rows retain
the five grids' stored bytes, padding, coordinates, dtypes, filter flags,
packing and validity metadata, unpadded plane hashes and 12 raw summaries.
The original file remains the authority for all other metadata. Only use
immutable, authenticated inputs in trusted private directories.

## Reconcile Verified Weekly Exports

Use the exact envelope described in [quarter.py](quarter.py). The caller must
authenticate all 13 exports and verify each replay against the actual archived
files before using this accounting step. A self-consistent set of JSON digests
alone cannot establish provenance. Digests cover compact, sorted UTF-8 JSON
with no final newline. The replay rows must match every observed source,
quantity, claim digest and status. Missing positions belong in the gap ledger.

```sh
.venv/bin/python -B -m research.fire_capacity reconcile "$PRIVATE/frame.json" \
  --plan-sha256 "$PLAN_SHA" "$PRIVATE"/verified/week-*.json --out "$PRIVATE/index.json"
```

The index distinguishes complete slot coverage from decisions on observed
scans. A contradiction counts as a decision. An unavailable or inconclusive
outcome stays separate. This yields a TitanSkies index across 13 editions.
Each edition still requires its own independent Bettong attestation.

## Scope of the Evidence

The synthetic structural claim checks whether a scan was read successfully.
It makes no statement about a physical fire or the consistency of the provider's
reported statistics. The replay test compares the existing exact FIRE1 inputs
from direct and reconstructed data. This bridge assumes authenticated rows.
It does not prove pixel eligibility or solve the science claims independently.

Before running real observations, qualify the approved distribution with the
three quantity checks, independent selection and solver replay, separate guide
sensitivity, a 16 MiB evidence-record check, interruption and restart, retained
storage measurements and an offline kit replay. Freeze the reviewed rules
and all identities first. Never substitute synthetic coverage outcomes for
the three science results in weekly receipts.
