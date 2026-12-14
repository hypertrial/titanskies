from __future__ import annotations

from typing import Any

from ingest.http import fetch, session_get

CONTEXT_RESPONSE_MAX_BYTES = 16 * 1024 * 1024
FIREWORK_HOSTS = frozenset({"geo.weather.gc.ca"})
WFIGS_HOSTS = frozenset({"services3.arcgis.com"})
CWFIS_HOSTS = frozenset({"geoserver.cwfif.nrcan.gc.ca", "cwfis.cfs.nrcan.gc.ca"})
# Legacy combined set retained for compatibility; providers must pass their
# own per-source set (see get(hosts=...)) so one provider cannot fetch from
# another provider's registered hosts.
CONTEXT_DATA_HOSTS = FIREWORK_HOSTS | WFIGS_HOSTS | CWFIS_HOSTS
FIREWORK_COVERAGE_MAX_BYTES = 24 * 1024 * 1024


def get(
    url: str,
    *,
    hosts: frozenset[str] = CONTEXT_DATA_HOSTS,
    params: dict[str, Any] | None = None,
    timeout: int = 60,
) -> Any:
    return session_get(
        url,
        hosts=hosts,
        params=params,
        timeout=timeout,
        max_bytes=CONTEXT_RESPONSE_MAX_BYTES,
    )


def firework_bytes(url: str, *, timeout: int = 90) -> bytes:
    return fetch(url, hosts=FIREWORK_HOSTS, timeout=timeout, max_bytes=FIREWORK_COVERAGE_MAX_BYTES)
