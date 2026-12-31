# July Station Diagnostic

This adapter compares two sealed, independent readings of the July station
example. It cannot grant execution, issue an independent review decision or
publish a result. Keep all provider bytes, identities, operational controls,
journals, projections and reports in protected storage outside Git.

See the [rainfall checks](RAINFALL.md) for station-day contrasts, donor
order, annual observations and the combined development test command.

## Continuous Integration

The station workflow builds the development wheel from Bettong commit
`265181a889d3277e5ac1b6b7d88bbcffef33e5bb` in isolation and records its
digest. Its synthetic results cover this development revision only. The
published study and application keep their existing dependency pins.
A release decision still requires verification against the final wheel.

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
cd ../..
"$ENV42/bin/python" -IB -m pytest -q -o pythonpath=. research/source412/v42/checks_station.py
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

## Daily temperature sensitivity

Use `temperature.assess_day` with the full eligible station-day and the
independently determined positional hit for each physical occurrence. The
caller checks the input roster and all joins against the source inventories.
Use UTC and integer thousandths in temperature, wind speed and station
pressure order. Supply all three daily means with their measurement codes.
A missing mean is `None`. An incomplete day, a non-whole hour, multiple
observations in an hour or a day without a hit produces no result.

Retain the complete result even if the three daily means fail to reproduce.
The comparison is strict at 0.05 in each published unit. Apply the one-degree
temperature threshold to the matched population for the reported statistic.
The hourly deltas replace only hits with the named reports. They describe
sensitivity to that substitution and do not establish measurement origin.

Run the offline synthetic checks from the repository root with
`python -m pytest research/source412/v42/checks_temperature.py`.

## Independent daily arithmetic check

`StationDay.lean` proves the signed substitution identity, the sum of the
negative and positive changes, the strict daily agreement boundary, the
inclusive one-degree boundary and agreement of retained changes with the
hit rule. Run `lean --run research/source412/v42/StationDay.lean` with Lean
4.35.0 from the repository root. Each LF-terminated input line represents
one axis of one station-day. The host bounds input before dispatch, checks
the ordered UTC roster and binds the three axes to the same physical rows
and hit mask. It must require exactly one true response per expected line.

Use single spaces between tokens. Send the zero-based axis, reference mean
in thousandths or NA, measurement code or a missing token, published sum,
signed change, sum of negative changes, sum of positive changes, hit count,
reference agreement bit for this axis and magnitude bit for this axis.
Then send 24 groups of the hour index, published value, named value, hit
bit and expected change. Use canonical decimal integers and bits 0 or 1.
Limit each line to 4,096 bytes excluding LF. Only the temperature axis
contributes to the one-degree statistic. All three agreement bits must
hold for daily reproduction.

The parser, physical-source bindings, completeness of station-day selection
and cross-axis checks lie outside the arithmetic theorems. Exercise the
protocol with `python -m pytest research/source412/v42/checks_station_day_lean.py`.

## Population and Coverage Controls

Run `scripts/verify-source412` from the repository root with the locked
research dependencies and Lean 4.35.0 on PATH. The manual and independent
CI jobs run this command. It collects the synthetic acquisition tests and
the `checks_*.py` controls here, except for the separate station workflow.

Missing, blank and dash-only bulletin fields cannot form a group. In the
contiguous test they end a run. Descriptor comparison requires a descriptor,
integer scale and reference, a positive integer width and a unit. Even two
identical incomplete definitions fail this comparison. Zero scale and
reference are valid. These checks do not establish source completeness.
