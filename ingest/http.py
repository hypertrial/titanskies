from __future__ import annotations

import random
import threading
import time
from typing import Any
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter

from ingest import __version__
from ingest.auth import redact
from ingest.config import Settings
from ingest.perf import bounded_timeout, current_budget, current_metrics, record_http

DEFAULT_TIMEOUT = 60
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
USER_AGENT = f"TitanSkies/{__version__} (+https://github.com/hypertrial/titanskies)"
GLOBAL_HTTP_LIMIT = 12
HTTP_LIMIT_MAX = 16
REGISTERED_ENDPOINT_HOSTS = frozenset(
    {
        "noaa-goes19.s3.amazonaws.com",
    }
)

_LOCAL = threading.local()
_POOL_SIZE = GLOBAL_HTTP_LIMIT
_SESSION_GENERATION = 0
_GLOBAL_SEMAPHORE = threading.BoundedSemaphore(GLOBAL_HTTP_LIMIT)
_HOST_COOLDOWN_UNTIL: dict[str, float] = {}
_HOST_COOLDOWN_LOCK = threading.Lock()


class HttpFetchError(RuntimeError):
    def __init__(self, message: str, *, host: str, status: int | None = None, retryable: bool = False, provider_outage: bool = False):
        super().__init__(message)
        self.host = host
        self.status = status
        self.retryable = retryable
        self.provider_outage = provider_outage


def configure_http_limit(limit: int, settings: Settings | None = None) -> None:
    global _GLOBAL_SEMAPHORE, _POOL_SIZE, _SESSION_GENERATION
    _POOL_SIZE = max(1, min(HTTP_LIMIT_MAX, limit))
    _GLOBAL_SEMAPHORE = threading.BoundedSemaphore(_POOL_SIZE)
    _SESSION_GENERATION += 1


def require_host(url: str, hosts: frozenset[str]) -> None:
    host = (urlparse(url).hostname or "").lower()
    if host not in hosts:
        raise ValueError(f"blocked host {host or url}")


def clean_text(value: Any, limit: int = 120) -> str:
    return " ".join(str(value).split())[:limit]


def _session() -> requests.Session:
    generation = getattr(_LOCAL, "generation", None)
    session = getattr(_LOCAL, "session", None)
    if session is None or generation != _SESSION_GENERATION:
        session = requests.Session()
        adapter = HTTPAdapter(pool_connections=_POOL_SIZE, pool_maxsize=_POOL_SIZE, max_retries=0)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers.update({"User-Agent": USER_AGENT})
        _LOCAL.session = session
        _LOCAL.generation = _SESSION_GENERATION
    return session


def _note_cooldown(host: str, retry_after: str | None) -> None:
    delay = 1.0
    if retry_after:
        try:
            delay = min(8.0, max(0.2, float(retry_after)))
        except ValueError:
            delay = 1.0
    with _HOST_COOLDOWN_LOCK:
        _HOST_COOLDOWN_UNTIL[host] = max(_HOST_COOLDOWN_UNTIL.get(host, 0.0), time.monotonic() + delay)


def _wait_cooldown(host: str) -> None:
    with _HOST_COOLDOWN_LOCK:
        until = _HOST_COOLDOWN_UNTIL.get(host, 0.0)
    delay = until - time.monotonic()
    if delay > 0:
        bounded = bounded_timeout(delay)
        if bounded is None or bounded < delay:
            raise HttpFetchError("ingest acquisition deadline reached", host=host, provider_outage=True)
        time.sleep(delay)


class _Slot:
    def __init__(self, host: str):
        self._host = host
        self._global = _GLOBAL_SEMAPHORE
        self._global_acquired = False

    def __enter__(self) -> None:
        timeout = bounded_timeout(DEFAULT_TIMEOUT)
        if timeout is None or not self._global.acquire(timeout=timeout):
            raise HttpFetchError("ingest acquisition deadline reached", host=self._host, provider_outage=True)
        self._global_acquired = True

    def __exit__(self, *_exc: object) -> None:
        if self._global_acquired:
            self._global.release()


def allowed_host(url: str, hosts: frozenset[str]) -> str:
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").lower()
    if not hosts or not hosts.issubset(REGISTERED_ENDPOINT_HOSTS):
        raise ValueError("blocked unregistered provider allowlist")
    if parsed.scheme != "https" or hostname not in hosts:
        raise ValueError(f"blocked host {hostname or url}")
    return hostname


def fetch(
    url: str,
    *,
    hosts: frozenset[str],
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | str | None = None,
    method: str = "GET",
    timeout: int = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    retries: int = 1,
) -> bytes:
    host = allowed_host(url, hosts)
    last_error: Exception | None = None
    attempts = max(1, retries + 1)
    for attempt in range(attempts):
        try:
            bounded = bounded_timeout(timeout)
            if bounded is None:
                raise HttpFetchError("ingest acquisition deadline reached", host=host, retryable=False, provider_outage=True)
            return _request(url, hosts=hosts, params=params, data=data, method=method, timeout=bounded, max_bytes=max_bytes)
        except HttpFetchError as exc:
            last_error = exc
            if attempt + 1 >= attempts or not exc.retryable:
                raise
            delay = min(8.0, 0.4 * (2**attempt)) * (0.5 + random.random())
            bounded_delay = bounded_timeout(delay)
            if bounded_delay is None or bounded_delay < delay:
                raise HttpFetchError("ingest acquisition deadline reached", host=host, retryable=False, provider_outage=True) from exc
            metrics = current_metrics()
            if metrics:
                metrics.increment("provider_retries")
            time.sleep(delay)
    raise last_error or RuntimeError("request failed")


def _content_length_exceeds(value: str, max_bytes: int) -> bool:
    """True only for a parsable Content-Length above the cap.

    Malformed values are ignored: streamed byte counting still enforces
    max_bytes, so a bad header cannot crash the fetch or bypass the cap.
    """
    try:
        return int(value) > max_bytes
    except (TypeError, ValueError):
        return False


def _request(
    url: str,
    *,
    hosts: frozenset[str],
    params: dict[str, Any] | None,
    data: dict[str, Any] | str | None,
    method: str,
    timeout: float,
    max_bytes: int,
) -> bytes:
    host = allowed_host(url, hosts)
    _wait_cooldown(host)
    try:
        with _Slot(host):
            request_timeout = bounded_timeout(timeout)
            if request_timeout is None:
                raise HttpFetchError("ingest acquisition deadline reached", host=host, provider_outage=True)
            budget = current_budget()
            requests_timeout: float | tuple[float, float] = request_timeout
            if budget is not None:
                read_timeout = min(request_timeout, max(1.0, budget.finalization_reserve() / 2))
                requests_timeout = (request_timeout, read_timeout)
            with _session().request(
                method,
                url,
                params=params,
                data=data,
                timeout=requests_timeout,
                stream=True,
                allow_redirects=False,
                headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            ) as response:
                if response.status_code == 429:
                    record_http()
                    _note_cooldown(host, response.headers.get("Retry-After"))
                    raise HttpFetchError("429 Too Many Requests", host=host, status=429, retryable=True, provider_outage=True)
                if 300 <= response.status_code < 400:
                    record_http()
                    location = response.headers.get("Location", "")
                    # Never follow provider redirects: the allowlist applies to the
                    # requested URL and an upstream redirect must not become an SSRF
                    # bypass. A transient redirect with an empty Location header may
                    # be retried against the original, already-validated URL.
                    transient_empty_redirect = response.status_code in {301, 302, 303, 307, 308} and not location.strip()
                    raise HttpFetchError(
                        redact(f"blocked redirect from {response.url} to {location}"),
                        host=host,
                        status=response.status_code,
                        retryable=transient_empty_redirect,
                        provider_outage=transient_empty_redirect,
                    )
                if response.status_code >= 400:
                    record_http()
                    status = response.status_code
                    retryable = status in {500, 502, 503, 504}
                    raise HttpFetchError(
                        f"{status} {response.reason}", host=host, status=status, retryable=retryable, provider_outage=retryable
                    )
                allowed_host(response.url, hosts)
                content_length = response.headers.get("Content-Length")
                if content_length and _content_length_exceeds(content_length, max_bytes):
                    raise RuntimeError(f"response exceeds {max_bytes} bytes")
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_content(64 * 1024):
                    if bounded_timeout(timeout) is None:
                        raise HttpFetchError("ingest acquisition deadline reached", host=host, retryable=False, provider_outage=True)
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > max_bytes:
                        raise RuntimeError(f"response exceeds {max_bytes} bytes")
                    chunks.append(chunk)
                if bounded_timeout(timeout) is None:
                    raise HttpFetchError("ingest acquisition deadline reached", host=host, retryable=False, provider_outage=True)
                body = b"".join(chunks)
                record_http(bytes_in=len(body), bytes_out=len(data) if isinstance(data, (bytes, str)) else 0)
                return body
    except requests.RequestException as exc:
        record_http()
        timeout_error = isinstance(exc, requests.Timeout)
        outage = timeout_error or isinstance(exc, requests.ConnectionError)
        metrics = current_metrics()
        if timeout_error and metrics:
            metrics.increment("provider_timeouts")
        raise HttpFetchError(redact(str(exc)), host=host, retryable=outage, provider_outage=outage) from None


def session_get(
    url: str,
    *,
    hosts: frozenset[str],
    timeout: int = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    params: dict[str, Any] | None = None,
) -> requests.Response:
    body = fetch(url, hosts=hosts, params=params, timeout=timeout, max_bytes=max_bytes)
    response = requests.Response()
    response.status_code = 200
    response.url = url
    response.encoding = "utf-8"
    response._content = body
    return response
