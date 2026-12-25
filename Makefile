# Hypertrial Make v0.1.0: https://github.com/hypertrial/standards/blob/v0.1.0/standards/make.md
.DEFAULT_GOAL := help
.PHONY: help setup test lint format format-check typecheck check verify ci clean lean-setup lean-build lean-test nasa-check verify-water

PY := ./scripts/run_python.sh
PY_SOURCES := ingest api scripts tests/python

help:
	@echo 'TitanSkies make commands. Bare make runs help. help changes nothing and needs no setup.'
	@echo 'Prerequisites: Python 3.12, uv. verify also needs gitleaks and Lean 4.35.0 (elan or make lean-setup) on PATH.'
	@echo 'Commands:'
	@echo '  setup         uv sync --frozen --all-extras. Installs locked dependencies into .venv.'
	@echo '  test          lean-build and pytest tests/python. Offline.'
	@echo '  lint          ruff check. Writes only ruff cache.'
	@echo '  format        ruff format on ingest, api, scripts and tests/python. Rewrites Python files. JS/TS has no configured formatter.'
	@echo '  format-check  ruff format --check on the same Python files. Fails on any difference.'
	@echo '  typecheck     mypy. Python is typed with mypy.'
	@echo '  check         format-check, lint, typecheck and test.'
	@echo '  verify        Declared claims, all local: six reducer proofs and negative control (Z3), Lean differential tests, NASA product checks and synthetic demo evidence, committed fire demo replay, public-release scan, gitleaks history scan.'
	@echo '  lean-setup    Downloads the pinned Lean 4.35.0 release outside the repo (lean/setup.sh). Needs curl, tar and zstd (bsdtar fallback).'
	@echo '  lean-build    lake build all Lean checkers (fire, Landsat, VIIRS, IMERG, GLM, Sentinel-2, RRQPE, Baker, exact fire and Source 412) in lean/. Writes lean/.lake only.'
	@echo '  verify-water  Compile Lean and check Mount Baker water proofs and synthetic controls offline.'
	@echo '  lean-test     lean-build, then fire and Source 412 checker tests. Fails (never skips) without the Lean binary.'
	@echo '  nasa-check    lean-build, then pytest Landsat/VIIRS/IMERG/GLM/Sentinel-2/RRQPE suites and synthetic NASA demo evidence check.'
	@echo '  ci            check and verify, each once. Local gate; no deploy, publish, containers or credentials.'
	@echo '  clean         Removes lint and test caches, tsbuildinfo and __pycache__. Keeps .venv, .cache (fetched fire data) and artifacts.'
	@echo 'Not run here: Docker smokes, verify-demo (rewrites tracked demo files), the research suite, live fire fetch and release verification. See README.md.'

setup:
	uv sync --frozen --all-extras

lean-setup:
	./lean/setup.sh

lean-build:
	cd lean && PATH="$${TITANSKIES_LEAN_ROOT:-/tmp/titanskies-lean-4.35.0}/bin:$$PATH" lake build titanskies_lean titanskies_landsat titanskies_viirs titanskies_imerg titanskies_glm titanskies_rrqpe titanskies_sentinel2 titanskies_baker titanskies_exact_fire RainRules FireBounds titanskies_source412 titanskies_triples station_audit station_order world_order trace_412 boundary_412 sigma_412 SigmaOverlap WorldSigma SigmaIndependent Source412Evidence WindEvidence CorrectionEvidence GdasEvidence DecisionEvidence TimingEvidence

verify-water: lean-build
	$(PY) -m research.mount_baker.verify_water
	$(PY) -m pytest tests/research/mount_baker/test_water*.py -q

lean-test: lean-build
	PATH="$${TITANSKIES_LEAN_ROOT:-/tmp/titanskies-lean-4.35.0}/bin:$$PATH" $(PY) -m pytest tests/python/fire/test_lean.py tests/research/test_fire_exact.py tests/research/test_source412.py tests/research/test_station.py tests/research/test_world_order.py tests/research/test_trace412.py tests/research/test_boundary*.py tests/research/test_sigma*.py tests/research/test_falsify*.py -q

nasa-check: lean-build
	$(PY) -m pytest tests/python/landsat tests/python/viirs tests/python/imerg tests/python/glm tests/python/sentinel2 tests/python/rrqpe -q
	$(PY) scripts/generate_nasa_demo.py --check

test: lean-build
	$(PY) -m pytest tests/python -q

lint:
	$(PY) -m ruff check $(PY_SOURCES)

format:
	$(PY) -m ruff format $(PY_SOURCES)

format-check:
	$(PY) -m ruff format --check $(PY_SOURCES)

typecheck:
	$(PY) -m mypy

check: format-check lint typecheck test

verify:
	$(PY) scripts/check_public_release.py
	@command -v gitleaks >/dev/null 2>&1 || { echo 'verify: gitleaks is required on PATH.' >&2; exit 1; }
	gitleaks git --redact --log-opts="--all"
	$(PY) scripts/fire.py prove
	$(PY) scripts/fire.py prove --broken
	$(MAKE) lean-test
	$(MAKE) nasa-check
	@for f in public/demo/fire/assets/*/evidence-*.json; do $(PY) scripts/fire.py replay "$$f" || exit 1; done

ci: check verify

clean:
	rm -rf .mypy_cache .pytest_cache .ruff_cache tsconfig.tsbuildinfo lean/.lake
	find ingest api scripts tests -name __pycache__ -type d -prune -exec rm -rf {} +
