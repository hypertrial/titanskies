# Contributing

Use Node.js 22, Python 3.12, and `uv`. Install with `npm ci` and `uv sync --frozen --all-extras`. Run `./scripts/verify-fast` during development and `./scripts/verify-checks` before pushing. For research changes, also run `./scripts/run_python.sh -m pytest tests/research -q`.

The required GitHub `checks` job uses only core and development Python dependencies on PRs and pushes to `main`. It checks public files, secrets, production dependencies, frontend types and tests, workflow setup, fire contracts, hourly publication, cron and budget controls. Dispatch CI manually to run `scripts/verify-checks` and the research suite. A push to the same branch leaves that manual run active. High-risk PRs and pushes to main also run independent science, browser and container checks. The Heavy workflow checks the date weekly and runs the full suite on the first Monday UTC or by manual dispatch.

Do not commit live data, credentials, generated local state, proprietary assets, or a new data source without its machine-readable registry entry and documented terms. Preserve the v8 forecast invariants in [`AGENTS.md`](AGENTS.md), add fixture-backed tests for changed behavior, and keep source failures isolated.

By contributing, you agree that your contribution is licensed under the MIT License.
