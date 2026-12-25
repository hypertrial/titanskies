from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "verify-container-platforms"


def _base_env() -> dict[str, str]:
    """The caller's environment minus the CI architecture override, so tests see the default."""
    return {k: v for k, v in os.environ.items() if k != "TITANSKIES_CONTAINER_ARCHES"}


def test_container_verifiers_do_not_require_gnu_seq() -> None:
    assert not (ROOT / "scripts" / "lib" / "wait-for-health.sh").exists()
    for name in ("verify-container", "verify-container-platforms"):
        source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "seq " not in source
        assert "wait_for_health" not in source
        assert "titanskies-platform-web" not in source
        assert "/api/healthz" not in source
        assert "/api/fire-data" not in source


def test_platform_verifier_builds_and_smokes_both_architectures(tmp_path: Path) -> None:
    log = tmp_path / "docker.log"
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/bin/sh
set -eu
printf '%s\\n' "$*" >> "$DOCKER_LOG"
case "$1 ${2:-}" in
  "buildx inspect") printf 'linux/arm64,linux/amd64\\n' ;;
  "image inspect")
    case "$3" in
      *arm64*) printf 'arm64\\n' ;;
      *amd64*) printf 'amd64\\n' ;;
    esac
    ;;
  "run --rm") exit 0 ;;
esac
""",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {
        **_base_env(),
        "DOCKER_LOG": str(log),
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
    }

    result = subprocess.run(
        [str(SCRIPT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    calls = log.read_text(encoding="utf-8")
    for arch in ("arm64", "amd64"):
        assert f"buildx build --platform linux/{arch} --load" in calls
        assert f"run --rm --platform linux/{arch}" in calls
        assert "check-publication.py --fire" in calls
        assert "seed_fire_demo.py" in calls
        assert f"{ROOT}/public/demo/fire:/app/public/demo/fire:ro" in calls
        assert f"volume rm titanskies-platform-data-{arch}-" in calls
        assert f"volume rm titanskies-platform-cache-{arch}-" in calls
        assert f"image rm titanskies-platform-{arch}:verify-" in calls
    # Architectures build concurrently, so log order between them is undefined.


def test_platform_verifier_fails_when_builder_lacks_a_target(tmp_path: Path) -> None:
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/bin/sh
set -eu
if [ "$1 ${2:-}" = "buildx inspect" ]; then
  printf 'linux/arm64\\n'
fi
""",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {**_base_env(), "PATH": f"{tmp_path}:{os.environ['PATH']}"}

    result = subprocess.run([str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True, check=False)

    assert result.returncode != 0
    assert "does not support linux/amd64" in result.stderr


def test_platform_verifier_reports_publication_failure_and_cleans_every_resource(tmp_path: Path) -> None:
    log = tmp_path / "docker.log"
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/bin/sh
set -eu
printf '%s\n' "$*" >> "$DOCKER_LOG"
case "$*" in
  *check-publication*) exit 1 ;;
esac
case "$1 ${2:-}" in
  "buildx inspect") printf 'linux/arm64,linux/amd64\n' ;;
  "image inspect") printf 'arm64\n' ;;
  "run --rm") exit 0 ;;
esac
""",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {
        **_base_env(),
        "DOCKER_LOG": str(log),
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
    }

    result = subprocess.run([str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True, check=False)

    assert result.returncode != 0
    calls = log.read_text(encoding="utf-8")
    assert "check-publication.py --fire" in calls
    for resource in (
        "volume rm titanskies-platform-data-arm64-",
        "volume rm titanskies-platform-cache-arm64-",
        "image rm titanskies-platform-arm64:verify-",
    ):
        assert resource in calls
    # Architectures run concurrently: amd64 still builds (and is cleaned up)
    # even though arm64 failed its publication smoke.
    assert "buildx build --platform linux/amd64" in calls
    assert "volume rm titanskies-platform-data-amd64-" in calls


def test_platform_verifier_rejects_loaded_image_architecture_and_cleans_image(tmp_path: Path) -> None:
    log = tmp_path / "docker.log"
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/bin/sh
set -eu
printf '%s\n' "$*" >> "$DOCKER_LOG"
case "$1 ${2:-}" in
  "buildx inspect") printf 'linux/arm64,linux/amd64\n' ;;
  "image inspect") printf 'amd64\n' ;;
esac
""",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {
        **_base_env(),
        "DOCKER_LOG": str(log),
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
    }

    result = subprocess.run([str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True, check=False)

    assert result.returncode != 0
    assert "expected arm64" in result.stderr
    calls = log.read_text(encoding="utf-8")
    assert "image rm titanskies-platform-arm64:verify-" in calls
    assert "run --rm --platform linux/arm64" not in calls


def test_platform_verifier_can_skip_emulated_arm64(tmp_path: Path) -> None:
    log = tmp_path / "docker.log"
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/bin/sh
set -eu
printf '%s\\n' "$*" >> "$DOCKER_LOG"
case "$1 ${2:-}" in
  "buildx inspect") printf 'linux/amd64\\n' ;;
  "image inspect") printf 'amd64\\n' ;;
  "run --detach") printf 'container-id\\n' ;;
esac
""",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {
        **_base_env(),
        "DOCKER_LOG": str(log),
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "TITANSKIES_CONTAINER_ARCHES": "amd64",
    }

    result = subprocess.run([str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    calls = log.read_text(encoding="utf-8")
    assert "buildx build --platform linux/amd64 --load" in calls
    assert "--platform linux/arm64" not in calls


def test_platform_verifier_rejects_unknown_architecture() -> None:
    env = {**_base_env(), "TITANSKIES_CONTAINER_ARCHES": "riscv64"}
    result = subprocess.run([str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert "Unsupported architecture: riscv64" in result.stderr
