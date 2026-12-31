# Run the Source 412 Study Locally

Use **`study.py investigation` with published Bettong 4.1.0** by default for
new private Source 412 investigations. Start here for the December 18 study.
The other commands below cover specific editions and diagnostic checks.
The [original replay](../../docs/research/source412/replay.md) remains
authoritative. Keep all inputs, plans, receipts and attempts outside Git.

## Start the December 18 Investigation

From `research/source412`, [prepare the interpreter](#install-and-check-bettong)
and [reserve a new private attempt](#start-a-diagnostic). Set `PLAN` to the
absolute path of the authorized [role plan](#run-the-december-18-table-1-investigation)
and obtain `PLAN_SHA256` independently. Run once per role under the external
resource monitor.
Start the common elapsed clock before the first invocation. Record every
handoff, wait and failed attempt through reviewed replay. For a timed run,
the supervisor sets `DEADLINE` once to the starting Python `time.monotonic()`
value plus 3,600 seconds. Pass that same absolute value to each invocation
on the same boot. Enforce it externally for the entire process tree and
auxiliary checks too. Check wall time independently to catch sleep.

```sh
"$ENV/bin/python" -IB study.py investigation --data "$DATA" \
  --evidence "$EVIDENCE" --plan "$PLAN" --plan-sha256 "$PLAN_SHA256" \
  --deadline-monotonic "$DEADLINE" --output "$ATTEMPT/investigation"
```

The command runs the Daugavpils witness, the full ordering comparison,
the paper controls and the December 18 Table 1 search. It checks all 492
retained sources and runs both station readers and both weather decoders.
Independent audits of the retained projections can proceed while those
readers run. Every branch must finish and agree before the search proceeds.
Do not add overlapping stage times to measure elapsed time.

For a faster integrated run, freeze `"parallel_readers": true` and
`"workers": 4` in the operator plan and preserve both across handoffs.
Both station streams run independently alongside the daily weather jobs.
The main thread runs the paper checks, then audits the projections.
After validating the complete physical row grain, the target audit decodes
the uncompressed census into private temporary Parquet once per role.
It retains every field as text and compares all monthly occurrences with
multiplicity. Reserve space for both the temporary file and spill. Keep
the original sequential station schedule for plans without this option.

When the external drive stalls during temporary writes, add `scratch_root`
to the pinned parallel plan. Use a fresh canonical absolute directory with
mode 0700 on local storage outside both the data and output trees. Monitor the combined disk
usage of this directory and the role output, and reserve space on both
volumes. Each role creates its own exclusive subdirectory. Partial journals
stay there on failure. The ordered 266-day journal must match its frozen
digest before it is copied to the evidence volume or used for handoff.

A timing pass requires three fresh roles, matching scientific and daily
receipts, an independent SQL comparison, a committed verifier draw and
arithmetic checks, independent scientific review and successful replay
of the reviewed heads within the common hour. Keep the failed record
on any discrepancy, monitor interruption or timeout. A diagnostic result
alone cannot certify the clock or broader release criteria.

Use the role handoffs below with the operator run at
`investigation/table1/run` and the verifier ledger at
`investigation/table1/verification.jsonl`. Each role must regenerate
`investigation/cases.json`. Its digest is the additional `paper` entry in
the evidence manifest. It binds the witness and ordering output, the Latvia
extract inventory and the Latvia, daily and Osaka results. Only the Latvia
elapsed time and process memory are excluded from this scientific digest.
Both remain in the original result. A Table 1-only plan will be rejected.

The approval digest must come from the frozen study definition. The
separate commands below can help isolate a discrepancy. This command checks
retained evidence and cannot establish original acquisition, portable
verification or production readiness.

## Install and Check Bettong

Use a fresh absolute `ENV` path outside the checkout for the dedicated Python
3.12 project. Keep the root project and its GLM verification environment separate.
Preserve the historical Bettong 3.0.0 environment and its original lock for
replay; a new version cannot replace the original provenance.
The lock selects the single Apple Silicon wheel from PyPI. The wheel targets
macOS 27.0 and was tested on 27.3 only. Its SHA-256 is
`84f4bdfdb7e68dbb54b7435fe87d8dee71fbef0b0c3fca7e727f597ccc7b2fd6`.
Verify this entry against the approved release before the locked sync.
Reserve installation and cache space first.

```sh
set -eu
umask 077
test ! -e "$ENV" && test ! -L "$ENV" || exit 1
export UV_PROJECT_ENVIRONMENT="$ENV"
uv sync --locked --no-build --python 3.12
uv sync --locked --check --offline --no-build
uv pip check --offline --python "$ENV/bin/python"
```

Check the installed Rust engine, Lean checker and proof receipt before each
study. Use the same interpreter for every command in that study.

```sh
(
  set -eu
  cd "$ENV/lib/python3.12/site-packages/bettong/bin"
  shasum -a 256 -c - <<'HASHES'
8c956497e7f1e7ab90bff7f02377ade84356ebdadcb14a3a8096966ee5c88613  bettong-engine
1f12081d7d9d7073a543e040eaa6cba9511d903cdcd01c6ccc902b8dbffbf734  bettong-check
1c58b07ce09aadc1ce3809353636dd2ad1cd630fec2f86f3820e86a429e32c6f  bettong-proof.json
HASHES
)
"$ENV/bin/python" -IB study.py --help
```

Keep the original project and lock hashes with every historical receipt.
Record any changed inputs separately. Reuse earlier results only within
their reviewed scope after checking the program and installed payload hashes.

## Return to the Original Workflow

Stop the private run, keep all partial results and resume from the last
verified original evidence. No dependency change or Git reset is needed.
For a read-only smoke check, run the original April witness from the
TitanSkies root using the original interpreter.

```sh
.venv/bin/python -B research/source412/witness.py
```

This checks one station and its raw weather reports. For a full rerun, follow
the [original replay instructions](../../docs/research/source412/replay.md)
only in a separately budgeted fresh workspace with a new sibling data tree.
The replay script replaces derived files. Never point it at retained outputs.
Keep scientific authority with that workflow until full private export,
disconnected verification, remaining edition checks, production assurance
and explicit approval are complete.

## Start a Diagnostic

Set `DATA` to the retained TitanSkies data root, `EVIDENCE` to the December 18
evidence root containing the readers and projections, and `COHORT` to the
frozen reference Parquet file. Use canonical absolute paths. Give each
attempt a new private directory with mode 0700 and a fresh scratch directory.
Keep the source files read-only. Reserve space first and monitor the full
process tree, disk allocation and elapsed time. Check the current private
budget in `$EVIDENCE/BUDGET.json` before each stage. The shared Bettong and
Source 412 limit is 300,000,000,000 bytes total, including retained data.
Account for outstanding commitments and proposed growth once each. Keep
at least 25,000,000,000 bytes free on the external SSD after that growth
and keep aggregate resident memory below 16,000,000,000 bytes. Stop on
uncertainty. The command alone does not enforce these limits.

```sh
mkdir -m 700 "$ATTEMPT"
mkdir -m 700 "$ATTEMPT/tmp"
export TMPDIR="$ATTEMPT/tmp"
"$ENV/bin/python" -IB study.py witness --data "$DATA/station-audit" \
  --output "$ATTEMPT/witness.json"
"$ENV/bin/python" -IB study.py order --data "$DATA/source412-v2" \
  --cohort "$COHORT" --reference "$EVIDENCE/order03.jsonl" \
  --output "$ATTEMPT/order.jsonl"
```

The July 1 witness tests the two declared reports. Station pressure is part
of the three-field match. Sea-level pressure is a control. The order check
compares all 708,786 output rows byte for byte with the frozen reference.

## Check the Paper Tables

Use the fresh order result and a new directory name in the local workspace.
The adapters expect the retained data, paper records and evidence at their
original workspace paths.

```sh
"$ENV/bin/python" -IB study.py paper --data "$DATA" --evidence "$EVIDENCE" \
  --order "$ATTEMPT/order.jsonl" --output "$ATTEMPT/paper"
```

This checks the Latvian comparison, daily temperature sensitivity and
Osaka calculations from the retained tables. Raw forecast extraction,
interval estimation and the independent report proof are separate checks.
The `extracts.json` record must match the pinned 290-file Latvia inventory
from the first local paper command, including rows outside the selection.
It cannot establish their original acquisition. Use a fresh private parent
under `output/bettong-412-02` for the paper and census commands.

## Run the December 18 Table 1 Investigation

Obtain the authorized private plan and its SHA-256 through separate trusted
channels. Use a fresh output path under each role's private attempt directory.
Run the same command once for each authorized handoff.

```sh
"$ENV/bin/python" -IB study.py december18 --data "$DATA" \
  --evidence "$EVIDENCE" --plan "$PLAN" --plan-sha256 "$PLAN_SHA256" \
  --output "$ATTEMPT/december18"
```

The operator plan contains `operator` with role, agent_id and session_id,
`reader` naming the approved second station executable, `assets` with bytes
and sha256 for reader, source and feeder, and the frozen digests `trusted`,
`raw_sha256` and `weather_sha256`. The latter bind the evidence manifest,
dual-reader receipt and weather results. Preserve these across roles.

1. The operator reads the 492 retained inputs and records the candidate and
   lifecycle heads. Retain the successful JSON output and both ledgers.
2. The independent verifier confirms both heads, then uses a new pinned plan
   with a `handoff` object containing `run` (the operator's `december18/run`
   directory), `candidate`, `lifecycle_head` and `verifier`. Both identity and
   session must differ from the operator. Record the verifier's returned head.
3. For local replay, add `ledger` (the verifier's `verification.jsonl`) and
   the confirmed `verification_head` to that handoff and authenticate the
   revised plan. The original verifier identity stays in the plan.
4. To include a scientific review in that replay, obtain the independent
   reviewer's canonical `bettong.population.review/2` document and its
   independently supplied digest. Include both `review` (the absolute file
   path) and `review_sha256` in the replay handoff before pinning the plan.
   The document binds the operator, verifier, manifest and ledger heads to
   the reviewer's `bettong.population.review/1` judgment. Its adjacent
   `evidence/` directory must contain `coverage`, `controls`, `coordinates`,
   `decoding`, `findings` and `inventory` with the reviewed hashes.
   Check the returned `reviewed.review` against the independent digest.
   Omitting both fields gives a replay without a review.

The default is four weather workers. Each role plan can set a top-level
`workers` value of 4, 5 or 6 within the separately reserved resource limit.
Record this choice before starting the role. Compare the stable weather
digest across all runs. Each role records completed days in
`weather-days.jsonl`. Those rows document progress only. Confirm the
complete role result and ledger head before handing off.

Keep all failed outputs. On a nonzero exit, inspect the last confirmed head,
correct the cause and use a new attempt. A partial output conveys no success.
The continuous study clock includes all handoffs and failures. A diagnostic
stage deadline cannot reset the one-hour qualification clock.

Table 1 uses the retained retrospective selection. Independent controls,
the remaining paper analyses, scientific review, portable replay and release
qualification require separate evidence. A successful command grants no
publication or cutover authority.

## Check the December 21 Station Census

Use the December 21 archive at `verified/ghcnh-20261221.tar.gz` under the
data root. The command streams both readers, checks the retained census
bytes and field totals, and reconciles each reader's member boundaries
against the archive index. Keep the two reader logs and the index.

```sh
"$ENV/bin/python" -IB study.py census21 --data "$DATA" \
  --evidence "$EVIDENCE" --output "$ATTEMPT/census21"
```

The census covers the station archive only. December 21 requires separate
selection, revision, weather and match checks. The shared historical weather
projection ends on December 20.

## Recount the December 21 Projection

After checking the census, both target selections, revision records and
weather coverage independently, obtain a separately pinned December 21 plan.
Use the same installed interpreter and a fresh output path for each role.

```sh
"$ENV/bin/python" -IB study.py december21 --data "$DATA" \
  --evidence "$EVIDENCE" --plan "$PLAN" --plan-sha256 "$PLAN_SHA256" \
  --output "$ATTEMPT/december21"
```

The plan contains `operator`, the absolute `targets` directory with
`edition21-target-a.tsv` and `edition21-target-b.tsv`, and `receipts` with
absolute file paths for `census`, `revisions`, `selection` and `weather`.
The `trusted` digest binds the four file hashes to the operator, frozen
contract and `source412-table1-dec21` investigation using the installed
`bettong.population-evidence/1` format. The command authenticates these
bytes. Domain review of their contents remains a separate step.

Use the December 18 verifier and replay handoff fields with fresh December 21
identities and heads. This projection command does not accept review fields.
The result cannot establish an independent raw acquisition, full weather
coverage for December 21 or a qualified edition.

## Recheck One Historical Station Archive

Run one edition at a time under the same external process and storage limits.
Use a fresh private parent for each attempt. Capture stdout and elapsed time.

```sh
"$ENV/bin/python" -IB study.py history --edition 20260502 \
  --data "$DATA" --evidence "$EVIDENCE" --output "$ATTEMPT/history"
```

The command streams one pinned archive through the retained logical-record
reader and compares each of 53 source-code field counts and the selected
bytes. The May 2 edition also reconstructs the FM12 cohort, checks named
weather reports through May 1 and compares every positional outcome using
installed Bettong. The frozen upper bound on the minute stamp excludes May 2.
The daily files and Parquet share a decoder.

For census only, use `20260422`, `20260417`, `20260413`, `20260409`,
`20260405`, `20260327`, `20260325`, `20260320`, `20260312` or `20260218`.
Each result concerns the specified retained archive. It cannot establish
what happened between snapshots, independent acquisition or qualification.

## Check a Partial Archive

Use `prefix` only for the retained 32 MiB May through July samples. Provide
a fresh file name inside a private attempt directory under the evidence root.

```sh
"$ENV/bin/python" -IB study.py prefix --edition 20260705 \
  --data "$DATA" --output "$ATTEMPT/prefix.json"
```

The command regenerates the member list and the retained CSV from complete
station files. It also reports logical rows and field counts by report label.
Different samples include different stations. They cannot establish a full
archive count, growth rate or the date a transition began.

## Reacquire Provider Inputs

For a fresh, separately authorized reconstruction, see the
[acquisition procedure and research provider register](ACQUISITION.md).
A changed delivery file stays outside the exact 4.1 replay even if a narrower
observation comparison succeeds.
