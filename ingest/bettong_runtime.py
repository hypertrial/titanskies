"""Verify the optional lab installation before starting an investigation."""

from __future__ import annotations

import hashlib
import sysconfig
from importlib import metadata, util
from pathlib import Path

# Hash of sorted (wheel path, NUL, binary SHA-256) records under bettong/.
# The wheel itself is pinned in uv.lock. Exclude only generated Python caches.
_PAYLOAD = "179c86d69944e80abb2215d8e491ae29a5ff5dae220ff5738c59f90f9c6bef91"


def _payload_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        if "__pycache__" in path.relative_to(root).parts:
            continue
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("unexpected file in Bettong installation")
        if path.is_file():
            digest.update(path.relative_to(root.parent).as_posix().encode() + b"\0")
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def require_bettong() -> None:
    """Refuse a shadow checkout, an old environment or a modified release."""
    try:
        version = metadata.version("bettong")
    except metadata.PackageNotFoundError as exc:
        raise ValueError("Bettong 4.1.0 must be installed") from exc
    if version != "4.1.0":
        raise ValueError("Bettong 4.1.0 must be installed")
    root = Path(sysconfig.get_path("purelib")).resolve() / "bettong"
    spec = util.find_spec("bettong")
    if root.is_symlink() or spec is None or not spec.origin or Path(spec.origin).resolve() != root / "__init__.py":
        raise ValueError("Bettong import does not match installed distribution")
    if _payload_digest(root) != _PAYLOAD:
        raise ValueError("Bettong installation differs from the approved 4.1.0 wheel")
