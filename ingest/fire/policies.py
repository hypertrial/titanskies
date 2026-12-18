from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT_PATH = REPO_ROOT / "shared" / "fire-contract-v1.json"

QUANTITY_NAMES = ("temperature", "area", "power")


@dataclass(frozen=True)
class QuantityPolicy:
    name: str
    variable: str
    units: str
    reported_minimum: str
    reported_maximum: str
    reported_mean: str
    count_variable: str
    eligible_mask: frozenset[int]
    eligible_dqf: frozenset[int]


@dataclass(frozen=True)
class InterpretationPolicy:
    policy_id: str
    version: int
    basis: str
    fire_mask_classes: frozenset[int]
    quantities: dict[str, QuantityPolicy]

    def quantity(self, name: str) -> QuantityPolicy:
        return self.quantities[name]


def contract_content_sha256(raw: dict[str, Any]) -> str:
    """SHA-256 over the canonical (sorted-key, compact) JSON of the contract content."""
    canonical = json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


@dataclass(frozen=True)
class FireContract:
    raw: dict[str, Any]
    content_sha256: str
    version: str
    contract_version: int
    product_id: str
    satellite: str
    host: str
    archive_base_url: str
    object_prefix: str
    cadence_minutes: int
    manifests_prefix: str
    assets_prefix: str
    latest_path: str
    status_path: str
    policy: InterpretationPolicy
    rule_ids: tuple[str, ...]
    solver_name: str
    solver_timeout_seconds: int
    poll_seconds: int
    discovery_lookback_hours: int
    stale_after_minutes: int
    max_download_bytes: int
    download_timeout_seconds: int
    max_retries: int
    manifest_json_bytes: int
    scan_json_bytes: int
    json_bytes: int
    retained_bytes: int
    retained_scans: int

    @property
    def list_url(self) -> str:
        return f"{self.archive_base_url}/"


def _quantity(raw: dict[str, Any], name: str) -> QuantityPolicy:
    item = raw["interpretation"]["quantities"][name]
    reported = item["reported"]
    return QuantityPolicy(
        name=name,
        variable=str(item["variable"]),
        units=str(item["units"]),
        reported_minimum=str(reported["minimum"]),
        reported_maximum=str(reported["maximum"]),
        reported_mean=str(reported["mean"]),
        count_variable=str(item["countVariable"]),
        eligible_mask=frozenset(int(v) for v in item["eligibleMask"]),
        eligible_dqf=frozenset(int(v) for v in item["eligibleDqf"]),
    )


def load_contract(path: Path | None = None) -> FireContract:
    resolved = path if path is not None else DEFAULT_CONTRACT_PATH
    raw: dict[str, Any] = json.loads(resolved.read_text(encoding="utf-8"))
    interpretation = raw["interpretation"]
    policy = InterpretationPolicy(
        policy_id=str(interpretation["id"]),
        version=int(interpretation["version"]),
        basis=str(interpretation["basis"]),
        fire_mask_classes=frozenset(int(v) for v in interpretation["fireMaskClasses"]),
        quantities={name: _quantity(raw, name) for name in QUANTITY_NAMES},
    )
    product = raw["product"]
    namespace = raw["namespace"]
    budgets = raw["assetBudgets"]
    ingest = raw["ingest"]
    verification = raw["verification"]
    return FireContract(
        raw=raw,
        content_sha256=contract_content_sha256(raw),
        version=str(raw["version"]),
        contract_version=int(raw["contractVersion"]),
        product_id=str(product["id"]),
        satellite=str(product["satellite"]),
        host=str(product["host"]),
        archive_base_url=str(product["archiveBaseUrl"]).rstrip("/"),
        object_prefix=str(product["objectPrefix"]),
        cadence_minutes=int(product["cadenceMinutes"]),
        manifests_prefix=str(namespace["manifests"]),
        assets_prefix=str(namespace["assets"]),
        latest_path=str(namespace["latest"]),
        status_path=str(namespace["status"]),
        policy=policy,
        rule_ids=tuple(str(v) for v in raw["validation"]["rules"]),
        solver_name=str(verification["solver"]),
        solver_timeout_seconds=int(verification["solverTimeoutSeconds"]),
        poll_seconds=int(ingest["pollSeconds"]),
        discovery_lookback_hours=int(ingest["discoveryLookbackHours"]),
        stale_after_minutes=int(ingest["staleAfterMinutes"]),
        max_download_bytes=int(ingest["maxDownloadBytes"]),
        download_timeout_seconds=int(ingest.get("downloadTimeoutSeconds", 120)),
        max_retries=int(ingest.get("maxRetries", 2)),
        manifest_json_bytes=int(budgets["manifestJsonBytes"]),
        scan_json_bytes=int(budgets["scanJsonBytes"]),
        json_bytes=int(budgets["jsonBytes"]),
        retained_bytes=int(budgets["retainedBytes"]),
        retained_scans=int(budgets["retainedScans"]),
    )


def fraction_from_float32(value: float) -> Fraction:
    """Exact rational for a float32-representable value (via its exact binary expansion)."""
    return Fraction(value).limit_denominator(2**64)


def format_fraction(value: Fraction) -> str:
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"
