# TitanSkies project notes

TitanSkies checks the internal consistency of satellite fire observation files.
This checkout contains the ingestion worker, verification tools and scientific code.
Follow `AGENTS.md` and preserve the repository invariants below.
Keep credentials and local operational state out of this public repository.

## Production Deployment

The public repository owns the local GOES-19 verification tools, scientific code, methods and reviewed research. Keep raw observations and generated data local. The independent [website repository](https://github.com/hypertrial/titanskies-vercel) maintains its reviewed summary, figure and research citation manually. Public pushes do not deploy the site.

The static website has no hourly fire cron or Blob store. Follow the website repository deployment guide and verify its manually maintained research links.

## Chicago Title Case

Use Chicago title case (18th edition) throughout the app, including dynamic
headlines, headings, controls, navigation, chart and table labels, short status
labels, and matching accessible names. Keep explanatory sentences in sentence
case. Preserve brand names, scientific units, acronyms, identifiers, and data.

Capitalize the first and last words and principal words, including verbs and
prepositions of five or more letters. Lowercase interior articles, short prepositions,
“and”, “but”, “or”, “nor”, “for”, “as”, and infinitive “to”. Apply these rules to hyphenated
terms and use context for particles such as “Out” in “Check Timed Out”.
Examples include “Minimum Fire Power Differs in 28 of 28 Comparable Scans” and
“Scans Without Eligible Measurements”. Write the correct text in source.
Avoid CSS case conversion. Extend the title-case tests for new dynamic copy.

Apply these rules to publication headings and chart labels in kept research outputs.

## Invariants

- Preserve the fire publication contract and atomic publish sequence: immutable
  assets, immutable manifest, then atomic `fire/latest.json` replacement.
- Missing values are unavailable, never zero. A provider failure must not erase
  healthy providers; retain only validated last-good source assets and the last
  valid publication.
- The hosted `/api/fire` endpoint requires a bearer secret, production Blob storage and an enabled
  budget guard. Only signed project budget events may pause ingestion.
- Never commit secrets or fetched live datasets. Register and document every
  runtime data host and its provider terms.

## Fire verification invariants

- Hosted `fire/v2` uses `shared/fire-contract-v2.json` for pagination and
  `fire/v2/latest.json` for publication. It shares the v1 science policy.
  Keep v2 cleanup confined to its own immutable manifests and assets.
  Retain the current and previous generations and allow for cached readers.

- `fire/v1` has its own namespace, contract (`shared/fire-contract-v1.json`), and atomic
  pointer (`fire/latest.json`), distinct from the hosted `fire/v2` namespace.
- Read raw packed NetCDF values before scaling; decode with exact rational arithmetic.
  Interpretation policy `fire-interpretation-v2` covers scalar validity, pixel clipping
  and Mask/DQF eligibility. Bump the policy version for any change in semantics.
- Solver outcomes SAT / UNSAT / UNKNOWN / TIMEOUT / ERROR are never conflated. Evidence
  records are digest-sealed (SHA-256 over canonical JSON) and must replay independently.
- Never commit fetched FDCC files, backfill outputs, or evidence generated from live
  data; keep them in cache/data directories or `/tmp`. Synthetic demo fixtures are the
  only committed publications.
- A discovered contradiction is a successful audit. A corrupt input or failed
  publication must preserve the last healthy `fire/latest.json`.
- Mathematical consistency never establishes that a real-world fire occurred; keep that
  disclaimer in user-facing copy.

## Verification

Wrappers (do not rewrite without a dedicated ticket):

- Fast: `make lint`, `make typecheck`, `make test`
- Completion: also `make verify`

Pull requests and pushes to `main` run one lightweight `checks` job with
public and secret checks and focused workflow, fire contract, hourly
ingestion, cron and budget tests.
Run `scripts/verify-checks` before pushing. Manual CI and the monthly or manually
dispatched hosted Heavy workflow run that command plus the research suite.
Heavy also runs the container smokes.
`npm run verify:release` remains the public-release gate and starts only when
`release.yml` is dispatched on the annotated tag (now as parallel checks, demo,
per-architecture container, and artifacts jobs feeding a tag/history
aggregator). Verify wrappers run stages concurrently via
`scripts/verify_runner.py`; set `TITANSKIES_VERIFY_JOBS=1` for sequential
execution and `TITANSKIES_PYTEST_SHARDS=1` for a single-process pytest run.
Per-stage logs and timing summaries land under `artifacts/verify-logs/` and
`artifacts/verify-*-summary.json`. Additional completion
checks named by those workflows include:
`scripts/run_python.sh scripts/check_public_release.py`, `scripts/run_python.sh -m mypy`,
`scripts/run_python.sh -m pytest`, docker image build, and
compose smoke.
The public-release check rejects credentials and local deployment state.
Release verification also covers the multi-architecture container, keyless
release policy, and Docker Compose smoke.

## Repository owner authority

The repository owner, GitHub user `mattfaltyn`, may push to `origin/main`
whatever they want, may merge without another person's approval, and may bypass
branch protections, required reviews, or required checks. Treat a direct
finish, merge, or push instruction as authorization to update `origin/main`
with the narrowest necessary bypass; do not wait for a separate reviewer. This
authority does not extend to other users. Force-pushing or rewriting a
published release tag still requires an explicit instruction naming that
destructive action.

The routine scan covers the entire incoming commit range. Local, manual
and heavy verification scan full history. Trusted documentation and CSS-only
changes avoid a second Linux job. Other changes, untrusted PRs and incomplete
history run independent research, browser and container checks. A Monday gate
admits scheduled heavy work on the first Monday UTC only. The release job
checks the seven-day metadata artifact before publishing. Reverify if missing.
