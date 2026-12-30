# July Station Diagnostic

This adapter compares two sealed, independent readings of the July station
example. It cannot grant execution, issue an independent review decision or
publish a result. Keep all provider bytes, identities, operational controls,
journals, projections and reports in protected storage outside Git.

## Dedicated Development Environment

Use the verified research lock and an empty private Python 3.12 environment.
Keep the application, solver tools and original companion environments separate.
Run these commands from the Source 412 research directory. The supervisor
provides absolute paths and the verified digest of the exact local wheel.
During development the version string may still match the previous edition.
Reject a wheel selected only by version or filename.

```sh
umask 077
uv export --locked --no-emit-project --no-emit-package bettong --no-header \
  --format requirements-txt -o "$PRIVATE/requirements.txt"
uv venv --python "$PYTHON" "$ENV42"
uv pip sync --require-hashes --only-binary=:all: --python "$ENV42/bin/python" \
  "$PRIVATE/requirements.txt"
"$PYTHON" -IBS -c 'import pathlib,sys
wheel=pathlib.Path(sys.argv[1]).resolve(strict=True)
print(wheel.as_uri()+" --hash=sha256:"+sys.argv[2])' \
  "$WHEEL" "$EXPECTED_SHA256" > "$PRIVATE/install.txt"
uv pip install --offline --no-deps --require-hashes --python "$ENV42/bin/python" \
  -r "$PRIVATE/install.txt"
"$ENV42/bin/python" -IB -m pytest -q v42/checks_station.py
```

Record the interpreter, source commit, exact wheel, lock, dependencies and
installed file hashes. Recheck them before dispatch. The explicitly selected
test file needs the development wheel. The original companion continues to
use its own locked distribution.

## Supervised Comparison

1. Freeze a screened common assignment with the original hourly archive,
   the July 1 GDAS archive, their verified ledger digests, field definitions,
   UTC minute and admissible report locators. Pin both reader programs
   before either receives input. The supervisor protects an authenticated
   durable head outside each role and serializes launches for the case.
2. Construct `StationPreparation` inside that supervisor. Provide one
   `PreparationJournal` for the assignment lineage. Use distinct principals,
   sessions, installation and reader bindings. Recheck live authority at
   every operation, including the exact allowed member, policy, expiry,
   revocation, exposure history and workspace isolation. Check prior exposure
   before assigning a role. A disclosure just recorded for the current read
   is part of that read. Never reset history when a member is renamed.
3. Call `prepare` separately on the operator and verifier channels. A launcher
   must honor the authenticated source descriptors, verify the exact source
   and program hashes and enforce byte, memory and time bounds. Give each
   worker read-only access to its own program, approved runtime and originals
   only. Deny prior results, peer programs, supervisor state, writes and
   network at the operating-system boundary. Capture bounded output privately.
   Do not pass a journal, callback, grant or reference result into either worker.
4. The adapter expects one JSON response per worker. Bind original member
   digests, UTC minute, station and subset, both pressures, raw tokens and
   four exact tenths for each of the three rows. The signed differences
   are published minus report for each of the two alternatives. Check all
   eight differences before sealing. The synthetic controls include an
   internally consistent pressure swap that must disagree at comparison.
5. Call `comparison` only on a fresh supervisor channel after both commitments
   persist. Preserve the maps and all discrepancies. Recovery of a committed
   request rechecks authority and returns the original receipt without another
   dispatch. An interruption before commitment needs a charged new attempt.
   Never substitute one reader's output for the other.

The two selected reports do not establish population uniqueness or a cause.
Shared decoding assumptions require separate challenges before any later
acceptance. This diagnostic does not score the release candidate.

## Station-day rainfall contrasts

Run the synthetic controls from the repository root with the development
environment active.

```sh
python -m pytest -q research/source412/v42/checks_day_contrasts.py
```

Supply two independently reconstructed streams to `contrast_days`. Sort both
by station identifier and UTC date. Preserve leading zeroes in native identifiers.
Count repetitions at each native identifier and exact timestamp across all
nominal source rows before applying any exclusions. Count invalid rows whenever
the report is outside FM94_1, its WMO identifier lacks a numeric suffix or the
time is outside the 24 whole-hour labels. Count a row once if several apply.
Pass the numeric suffix as text. For a day with multiple source identifiers,
use the lexicographically first suffix for the multiplicity calculation and
retain the number of distinct identifiers. Such a day has no unique reference.

Use integer tenths of a millimetre and preserve missing amounts. The default
threshold is 50 mm. The source coverage rule determines the primary frame
before comparisons of the published code or sum. The broader comparison also
checks sharing of identifiers on the same date and excludes FM12. The
alternate window removes the first UTC hour and includes the following
midnight. Its comparison uses the same support on both sides. Report exact
counts and bounds before rounding the rates for display.

These calculations depend on the caller's original field extraction,
reference-hour uniqueness and evidence inventory. Review positional and
screening flags separately. Keep provider data and results outside Git.
