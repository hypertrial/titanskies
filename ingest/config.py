from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

_ROOT = Path(__file__).resolve().parent.parent
_BLOB_STORE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _validate_blob_settings(token: str, store_id: str, public_base_url: str) -> None:
    if len(token) < 16 or token != token.strip() or not token.isascii() or any(character.isspace() for character in token):
        raise ValueError("BLOB_READ_WRITE_TOKEN is required and malformed when STORAGE_BACKEND=blob")
    if not _BLOB_STORE_ID.fullmatch(store_id):
        raise ValueError("BLOB_STORE_ID is required and must contain only letters, digits, '_' or '-'")
    parsed = urlparse(public_base_url)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
        or host != f"{store_id}.public.blob.vercel-storage.com".lower()
    ):
        raise ValueError("PUBLIC_BLOB_BASE_URL must match the configured public Vercel Blob store")


def load_env_files() -> None:
    for name in (".env.local", ".env"):
        path = _ROOT / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, _, value = stripped.partition("=")
            key = key.strip()
            if key and key not in os.environ:
                os.environ[key] = value.strip().strip("'").strip('"')


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name)
    try:
        value = default if raw is None or not raw.strip() else int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    return min(maximum, max(minimum, value))


def watch_limits() -> tuple[int, int, int]:
    limits = json.loads((_ROOT / "shared" / "runtime-limits.json").read_text(encoding="utf-8"))["watchSeconds"]
    return int(limits["default"]), int(limits["min"]), int(limits["max"])


def watch_interval_seconds(raw: str | int | None = None) -> int:
    default, minimum, maximum = watch_limits()
    value = default if raw is None else raw
    if isinstance(value, str) and not value.strip():
        value = default
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        seconds = default
    return min(maximum, max(minimum, seconds))


def _env_choice(name: str, default: str, choices: set[str]) -> str:
    raw = os.environ.get(name)
    value = default if raw is None or not raw.strip() else raw.strip().lower()
    if value not in choices:
        raise ValueError(f"{name} must be {' or '.join(sorted(choices))}")
    return value


@dataclass(frozen=True)
class Settings:
    storage_backend: str = "local"
    blob_token: str = ""
    blob_store_id: str = ""
    public_blob_base_url: str = ""
    local_frame_dir: Path = _ROOT / ".local" / "data"
    local_cache_dir: Path = _ROOT / ".local" / "cache"
    data_url_prefix: str = "/data"
    retention_hours: int = 48
    watch_seconds: int = 900
    lock_seconds: int = 420
    ingest_budget_seconds: int = 300
    http_concurrency: int = 12

    def __post_init__(self) -> None:
        if self.storage_backend not in {"local", "blob"}:
            raise ValueError("STORAGE_BACKEND must be blob or local")
        if self.storage_backend == "blob":
            if os.environ.get("VERCEL_ENV", "").strip().lower() == "preview":
                raise ValueError("STORAGE_BACKEND=blob is unavailable in Vercel Preview")
            normalized_base = self.public_blob_base_url.rstrip("/")
            normalized_store_id = self.blob_store_id.removeprefix("store_")
            _validate_blob_settings(self.blob_token, normalized_store_id, normalized_base)
            object.__setattr__(self, "blob_store_id", normalized_store_id)
            object.__setattr__(self, "public_blob_base_url", normalized_base)

    @classmethod
    def from_env(cls) -> Settings:
        load_env_files()
        return cls(
            storage_backend=_env_choice("STORAGE_BACKEND", "local", {"blob", "local"}),
            blob_token=os.environ.get("BLOB_READ_WRITE_TOKEN", ""),
            blob_store_id=os.environ.get("BLOB_STORE_ID", ""),
            public_blob_base_url=os.environ.get("PUBLIC_BLOB_BASE_URL", "").rstrip("/"),
            local_frame_dir=Path(os.environ.get("TITANSKIES_DATA_DIR") or _ROOT / ".local" / "data"),
            local_cache_dir=Path(os.environ.get("TITANSKIES_CACHE_DIR") or _ROOT / ".local" / "cache"),
            data_url_prefix="/data",
            retention_hours=_env_int("FRAME_RETENTION_HOURS", 48, 24, 168),
            watch_seconds=watch_interval_seconds(os.environ.get("WATCH_SECONDS")),
            lock_seconds=_env_int("INGEST_LOCK_SECONDS", 420, 60, 420),
            ingest_budget_seconds=_env_int("INGEST_BUDGET_SECONDS", 300, 60, 300),
            http_concurrency=_env_int("INGEST_HTTP_CONCURRENCY", 12, 1, 16),
        )
