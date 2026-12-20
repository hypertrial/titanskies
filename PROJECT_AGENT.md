# TitanSkies project notes

TitanSkies checks the internal consistency of satellite fire observation files.
This checkout contains the dashboard, ingestion worker and legacy v8 pipeline.
Follow `AGENTS.md` and preserve the repository invariants below.
Keep credentials and local operational state out of this public repository.

## Production Deployment

The public repository owns the local GOES-19 dashboard, verification tools, scientific code, methods and reviewed research. Keep raw observations and generated data local. The private [website wrapper](https://github.com/hypertrial/titanskies-vercel) pins the public commit. Its static preview uses only the reviewed summary and web figure. Public pushes do not deploy the site.

Until the static preview is approved, keep the current production root and hourly fire cron unchanged. Follow the wrapper deployment guide for cutover and preserve Blob data. Verify previews against the pinned research links. The existing dashboard deployment checks apply only to the legacy hosted app.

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

Run `npm run check:titles` before submitting UI changes. CI runs it through `npm test`.

## Invariants

- Preserve the v8 publication contract and atomic publish sequence: immutable
  assets, immutable manifest, then atomic `context/latest.json` replacement.
- Decode HRRR `MASSDEN` from kg/m³ to µg/m³. Accept ecCodes `shortName=UNKNOWN`
  only for GRIB identity `(discipline=0, parameterCategory=20, parameterNumber=0,
  level=8, typeOfLevel=heightAboveGround)`.
- Stitch forecast cycles by absolute valid time, not lead index. Treat all-black
  FireWork rasters as invalid. Keep the 200 km HRRR edge feather and land/coastal
  mask.
- Missing values are unavailable, never zero. A provider failure must not erase
  healthy providers; retain only validated last-good source assets and the last
  valid publication.
- Keep local deployments read-only over HTTP. The hosted `/api/fire`
  endpoint requires a bearer secret, production Blob storage and an enabled
  budget guard. Only signed project budget events may pause ingestion.
  Validate all served paths against traversal, symlink escape, size, and MIME
  allowlists.
- Never commit secrets or fetched live datasets. Register and document every
  runtime data host and its provider terms.

## Fire verification invariants

- Hosted `fire/v2` uses `shared/fire-contract-v2.json` for pagination and
  `fire/v2/latest.json` for publication. It shares the v1 science policy.
  Keep v2 cleanup confined to its own immutable manifests and assets.
  Retain the current and previous generations and allow for cached readers.

- `fire/v1` has its own namespace, contract (`shared/fire-contract-v1.json`), and atomic
  pointer (`fire/latest.json`). Never point a fire publish at the v8 pointer or vice
  versa. Legacy v8 ingest/contract remain isolated for rollback behind the Compose
  `legacy` profile; the default UI is the fire investigation dashboard.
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

- Fast: `npm test`, `npm run lint`, `npm run typecheck`
- Completion: also `npm run build`

Pull requests and pushes to `main` run one lightweight `checks` job with the
production dependency audit, public and secret checks, TypeScript, Vitest and
focused workflow, fire contract, hourly ingestion, cron and budget tests.
Run `scripts/verify-checks` before pushing. Manual CI and the monthly or manually
dispatched hosted Heavy workflow run that command plus the research suite.
Heavy also runs Playwright e2e and the container smokes.
`npm run verify:release` remains the public-release gate and starts only when
`release.yml` is dispatched on the annotated tag (now as parallel checks, web,
per-architecture container, and artifacts jobs feeding a tag/history
aggregator). Verify wrappers run stages concurrently via
`scripts/verify_runner.py`; set `TITANSKIES_VERIFY_JOBS=1` for sequential
execution and `TITANSKIES_PYTEST_SHARDS=1` for a single-process pytest run.
Per-stage logs and timing summaries land under `artifacts/verify-logs/` and
`artifacts/verify-*-summary.json`. Additional completion
checks named by those workflows include:
`npm run check:public`, `scripts/run_python.sh -m mypy`,
`scripts/run_python.sh -m pytest`, Playwright e2e, docker image build, and
compose smoke.
`check:public` rejects credentials and local deployment state.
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
