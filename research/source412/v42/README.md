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

## Rainfall pattern replay

The code in `patterns.py` implements a retrospective reading of the
[historical controls](../../../research_notes/source-412/controls/challenges.sql).
The historical flag generator is unavailable. The independent donor-order
and source-pair checks support this model under the assumptions below.
Agreement with a published count alone cannot establish physical row identity.

* Identify the receiver by its exact WMO code and minute. Preserve archive
  order, including empty reports and missing slots. Form donor groups by
  archive, observation hour, origin, header and sequence. A donor can have
  a different observation minute within that hour.
* For the two-position rule, require two clean 412 fields on the same
  physical FM94_1 row and native station. A trace-coded daily zero remains
  in the source roster. It cannot serve as an unmarked paired reading.
  This both-field requirement is inferred from the
  [historical witness checks](../../../research_notes/source-412/history/confirm.py).
* The five-position rule uses a different one-hour value and the declared
  origin family. Both rules require a different donor and an admissible
  duration. The separate [weak comparison](../rain.sql) only checks donor
  and amount. Zero-duration numeric cells can enter that comparison.
* Use one complete archive and all matching source fields per batch after
  checking exact-minute linkage across the observation day and following
  archive. Source occurrence uniqueness, neighboring archive coverage,
  station identifiers and the decoded order are caller obligations.
  Keep the unmatched source roster. Never split a group across batches.
  Sum the exact rotation results by receiver minute, including each
  eligible group once. Keep the counts of singletons separate.

Run the synthetic checks from the repository root with Lean 4.35.0 on PATH.

```sh
.venv/bin/python -m pytest research/source412/v42/checks_patterns.py research/source412/v42/checks_pattern_lean.py
```

`lean --run research/source412/v42/RainPattern.lean` checks one space-separated
frame per line. Emit the zero-based receiver index, numeric site, rain,
clean-pair bit, paired daily value, local one-hour value, local daily value,
local maximum and origin-family bit. For each width in order (two, five),
supply the donor index, slot, numeric donor, period and amount. End with
the two eligibility bits and two hit bits. Use integer tenths of a millimetre,
−1 for missing values and 0 or 1 for bits. Preserve leading zeros in host
station identifiers. The caller supplies the physical donor, measurements,
metadata and completeness. Require exactly one true response per input and
check the process exit status. The Lean proofs establish the uniqueness of
the index decomposition and implications of the clean-pair predicate.

## Annual precipitation by edition

Pass the complete eligible day roster to `annual.compare_annual` with
one unquoted, eight-column [NOAA by-year](https://www.ncei.noaa.gov/pub/data/ghcn/daily/by_year/)
stream. Preserve station spelling and use integer tenths of a millimetre.
A match requires PRCP, source 2, a blank quality flag and the exact daily
amount. Keep measurement codes, quality flags and observation times even
on excluded records. Use `compare_editions` on the same roster. An
unavailable edition cannot establish that a record was absent.

For a reconstructed stream, retain the original line locators separately.
Verify each [dated change archive](https://www.ncei.noaa.gov/pub/data/ghcn/daily/superghcnd/)
and all three members before replay. Follow the dates in the filenames,
including gaps between releases. An update supplies the new state only.
Require a prior observation to establish the old value, check the final
state against the annual file and retain all intervening changes. The
caller verifies those bindings, stream completeness and the selected
edition. Equal counts alone cannot identify the same observations.

```sh
.venv/bin/python -m pytest research/source412/v42/checks_annual.py
```

For a joint run of all development adapters, include NumPy in the dedicated
environment before installing the development wheel. Pin its version and
platform wheel hash from the repository root `uv.lock`. The companion
lock alone covers the station checks and omits NumPy. Keep the original
companion environment unchanged. Run from the repository root with Lean
4.35.0 on PATH.

```sh
"$ENV42/bin/python" -IB -m pytest -q -o addopts= research/source412/v42/checks_*.py
```
