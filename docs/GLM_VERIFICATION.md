# GLM Verification: Guarantees, Model, and Limitations

This document states exactly what TitanSkies proves, what it merely checks, and under which assumptions for the GOES-19 GLM lightning product. It is the contract for interpreting every GLM result.

**The single question.** Is the event→group→flash hierarchy inside one GOES-19 `GLM-L2-LCFA` file internally closed — do the scalar counts, ID arrays, and parent references in that 20-second file describe exactly the same populations? This checker is scoped to the versioned `glm-lcfa-v1` interpretation in [`shared/glm-contract-v1.json`](../shared/glm-contract-v1.json). Closure says the file's bookkeeping agrees with itself; it does not establish that any lightning occurred, and neither consistency nor a contradiction establishes anything about the GLM clustering algorithm's correctness against the atmosphere.

## The Model and the Claim

Operational LCFA files carry global `event_id` / `group_id` / `flash_id` counters, parent references (`event_parent_group_id`, `group_parent_flash_id`), scalar `event_count` / `group_count` / `flash_count` variables, and dimension lengths. They carry **no** stored per-group or per-flash counts, so there is no stored-count claim to decide; the decidable claim is closure, pinned by pre-flight on real files (December 2026, GOES-19 day 353 hour 00):

For one file, SAT exactly when all of the following hold:

- `event_count`/`group_count`/`flash_count` equal the corresponding ID-array lengths;
- `event_id`, `group_id`, and `flash_id` are each unique within the file;
- the set of `event_parent_group_id` values equals the set of `group_id` values (no dangling event parents, no orphan groups);
- the set of `group_parent_flash_id` values equals the set of `flash_id` values (no dangling group parents, no unused flashes).

An all-empty file (0/0/0) is vacuously SAT. IDs are global counters across files; only within-file uniqueness and set equality are claimed. Cross-file continuity (whether a flash split at a 20-second boundary is represented consistently in both neighbours) is not decidable from one file and is not claimed.

Z3 decides the aggregate count equations (each violation count is an integer variable asserted equal to its computed value and to 0) and exports standalone SMT-LIB on every decided result. The Lean checker in [`lean/GlmMain.lean`](../lean/GlmMain.lean) (`titanskies_glm`) decides the same claim from the exact integer sufficient statistics on one `GLM1` line built by [`ingest/glm/lean.py`](../ingest/glm/lean.py); a missing binary is an error, never a silent skip.

## Provenance Gate

A verified contradiction requires supplier lineage under the same accepted keys as the Landsat checker (`supplier_checksum`, `supplier_checksum_sha256`, …, `stac_checksum`). For NOAA S3 downloads the distributor-published object ETag (an MD5 digest) is passed as `supplier_checksum`. Without a supplier checksum an arithmetic contradiction is forced to UNKNOWN with the gate named in the result detail, while the exported SMT-LIB still encodes it.

## Energies Are Diagnostic Only

`event_energy`, `group_energy`, and `flash_energy` are packed `int16` values at different per-variable scales. Plain physical sums of event energies do not reproduce stored group energies at exact-arithmetic precision (median relative difference ≈ 0.5–0.9% in pre-flight and audit samples — quantization at the packed scale, not a semantic disagreement). Energies therefore never enter a verdict; they are reported only as an audit diagnostic. Any future energy claim must first pin the provider's accumulation and rounding convention from archived documentation.

## Real-Data Audit (December 2026)

[`scripts/audit_glm.py`](../scripts/audit_glm.py) audited 350 real GOES-19 LCFA files from the anonymous `noaa-goes19` S3 bucket (frozen frame: the 15th of each month of 2026 plus day 353, hours 00/06/12/18 UTC where already published, seven evenly spaced files per hour), each decided by the Python/Z3 checker with the S3 ETag as supplier provenance and independently by the Lean checker:

- **350 SAT, 0 UNKNOWN, 0 failures, 0 Lean disagreements** — 5,606,450 events, 2,246,381 groups, and 98,447 flashes all satisfy closure.
- The packed-energy diagnostic (median over files of the per-group median relative difference between stored group energy and the plain sum of event energies) is ≈ 0.52%, confirming energies stay diagnostic-only.

This is a zero-yield assurance result in the best sense: the hierarchy bookkeeping held on every sampled file, including files in active weather regimes, and there were no contradictions to adjudicate. Sealed records use kind `glm-evidence` via [`build_evidence`](../ingest/glm/evidence.py) and carry the first counterexample IDs when a check fails.

## Bettong Investigation (December 2026)

[`ingest/glm/investigation.py`](../ingest/glm/investigation.py) decides the same claim through [Bettong](https://github.com/hypertrial/bettong), beside the checker above. It repeats the audit on the same 350 files, so it reproduces known results and is not new evidence. Every verdict, all 13 counts and every Lean result match, file by file, and a separate session repeated the comparison before signing.

- **Three deciders per file.** Python integers, Z3 on the exported SMT-LIB, and Lean. An `h5py` recount that shares no code with the reader confirms the verdict totals.
- **Supplier checksum compared.** The checker above accepts any well-formed checksum. Here the file's MD5 must equal it: a contradiction with a missing or different checksum is UNKNOWN, and the published table shows either case.
- **Frozen contract.** [`shared/glm-hierarchy-contract-v1.json`](../shared/glm-hierarchy-contract-v1.json) lists each file with its SHA-256 and supplier checksum. The published table, ledger and replay kit stay outside this repository.
- **Negative scalar counts stop the run.** The Lean program answers `error` for them, and Bettong does not publish past a disagreement.

Follow the [isolated verification setup](../README.md#bettong-verification) and keep the original environment intact. Build the Lean programs with `make lean-build`. Run the following commands from the repository root with `"$BETTONG_ENV/bin"` first on `PATH`. The service never installs Bettong.

## Preparing a Bettong 4.1 Edition

Bettong 4.1 uses a new contract, a fresh data root and a new ledger. The historical v1.1.0 environment, contract, ledger and replay kit remain the authority for replaying the earlier edition. The new reader exposes the 13 counts as compact text rows, and a separately pinned `h5py` program reads the raw files and decides closure independently. Both readers retain the distinction between matching, missing and different supplier checksums. The program and its interpreter are pinned; the interpreter's installed packages must also be recorded and checked by the operator.

With the approved 4.1.0 wheel and research dependencies installed, build the Lean checker and prepare an unused output directory:

```sh
python -m ingest.glm.prepare \
  --output /path/to/new-edition \
  --raw /path/to/350-pinned-files \
  --golden /path/to/retained/golden.nc \
  --registry /path/to/retained/data-sources.json \
  --example /path/to/independently-authored/example-directory \
  --checksums /path/to/author-checksums.json
```

The preparation checks the retained contract and registry pins, each source SHA-256 and supplier MD5, the golden file, the example file bindings, the worked-example documents and the Lean binary. It refuses an existing output or a path inside the historical roots. The example directory holds the author's `example.json` and invented NetCDF files; its separate checksums JSON maps each file name to `sha256` and `supplier_md5` (or `null`). An author who has not seen the contract or lab code must record the example in the new ledger using `bettong example` and their own scaffolder session before freeze. A changed rule, document or checker pin requires that independent recording again. Keep the author's source files and earlier records, including refusals.

Set `TITANSKIES_GLM_HIERARCHY_RUN_DIR` to the prepared edition, `TITANSKIES_GLM_HIERARCHY_DATA_DIR` to another fresh external directory, and `TITANSKIES_GLM_HIERARCHY_RAW_DIR` to the pinned source directory. Run `python -m ingest.glm.investigation --help` for the guarded phases. The code checks the installed Bettong payload before starting, rejects the historical roots and refuses source paths that escape the raw directory. Qualification, independent review, replay and file-by-file comparison against the retained 350-file evidence remain necessary before claiming equivalence or promotion. Local preparation does not establish a new scientific result.

### Verify the New Edition

Keep a dedicated environment for this edition. Use a fresh cache directory with each Python command, for example `python -B -X pycache_prefix="$(mktemp -d)" -m ingest.glm.investigation --help`. Record the exact source revision and any uncommitted file hashes, the frozen window and the installed toolchain. Each participant supplies their own agent and session IDs. After the independent author records the example, use the following form for one phase at a time.

```sh
python -B -X pycache_prefix="$(mktemp -d)" -m ingest.glm.investigation "$PHASE" \
  --agent-id "$ACTOR" --session-id "$SESSION" --git-revision "$REVISION" \
  --workers 1 --json
```

1. Run `freeze`, then `fetch`. Compare the resulting frame and file digests with the retained contract before starting the audit.
2. Run `audit` with `--window "$WINDOW"`, then `qualify`. Confirm that all expected files were checked, the controls passed and no solver or reader disagreement remains. Resolve contradictions through the review process before running `candidate`.
3. Have a separate verifier reproduce the candidate and run `attest` with their own identity and session. Compare all 350 file keys, all 4,550 counts, checksum states, verdicts and Lean results against the historical evidence. Preserve any discrepancy and stop before promotion.
4. For an authorized private edition, run `promote` into the new investigation, then `replay` and `kit` with `--out "$NEW_KIT" --solver lab` on the kit phase. Check the trusted claim digest, 350 verified files, no inconclusive results and full replay. Keep the kit outside the checkout.
5. For rollback, stop the new run and keep all attempts. Reopen the original checkout and v1.1.0 environment with the historical kit and trusted claim digest. Do not copy the new ledger, contract or data files over the old edition.

## Wave 1 Research Reader, Revision 4

For new Wave 1 controls, import `Reader` from [`research.wave1.glm_rev4`](../research/wave1/glm_rev4.py).
Pass the manifest path and its independently recorded SHA-256 to `Reader`. The CSV columns are
`file`, `source_key`, `sha256`, `expected_sha256` and optional `supplier_md5`. Supply the frozen
per-file bindings in `contract["extensions"]["x_bindings_by_unit"]` when calling `decode(path, contract)`.

Revision 4 checks the declaration as well as the physical storage of `event_count`, `group_count` and
`flash_count`. Each must be a signed 32-bit scalar. The `_Unsigned` attribute may be absent or a single
string equal to `false` ignoring case. Any other declaration stops decoding before the first row.
The version 2 row format keeps the raw `-1` count fill code and preserves unsigned ID and parent-link bits.

Pin the new reader separately for new runs. Replay historical evidence with its original reader and
manifest. This research revision leaves the ingestion pipeline, the frozen investigation contracts and
the published results unchanged.

Run the synthetic controls with `./scripts/run_python.sh -m pytest tests/research/test_wave1_glm_rev4.py -q`.

## Limitations

- **No ground truth.** Closure is bookkeeping consistency inside one file. It says nothing about detection efficiency, false alarms, or whether the clustering thresholds were appropriate.
- **Within-file only.** Boundary-spanning flashes/groups across 20-second file edges, and continuity of the global ID counters across files, are preconditions of the interpretation, not results.
- **Energies excluded.** See above; no energy claim is made at any tolerance in this version.
- **UNKNOWN is first-class.** Solver timeout/error/unknown and provenance-gated contradictions are reported as themselves, never coerced.
