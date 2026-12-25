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

Install both extras with `uv sync --extra research --extra verification`, build the Lean programs with `make lean-build`, and see the module's docstring for the folders it needs. The service never installs Bettong.

## Limitations

- **No ground truth.** Closure is bookkeeping consistency inside one file. It says nothing about detection efficiency, false alarms, or whether the clustering thresholds were appropriate.
- **Within-file only.** Boundary-spanning flashes/groups across 20-second file edges, and continuity of the global ID counters across files, are preconditions of the interpretation, not results.
- **Energies excluded.** See above; no energy claim is made at any tolerance in this version.
- **UNKNOWN is first-class.** Solver timeout/error/unknown and provenance-gated contradictions are reported as themselves, never coerced.
