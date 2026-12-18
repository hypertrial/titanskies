from __future__ import annotations

import json
from pathlib import Path

from ingest.fire.policies import contract_content_sha256, load_contract
from ingest.http import REGISTERED_ENDPOINT_HOSTS

ROOT = Path(__file__).resolve().parents[3]


def test_fire_contract_loads_and_versions_policy() -> None:
    contract = load_contract()
    assert contract.version == "fire/v1"
    assert contract.product_id == "ABI-L2-FDCC"
    assert contract.satellite == "GOES-19"
    assert contract.policy.policy_id == "fire-interpretation-v2"
    assert contract.policy.version == 2
    assert contract.policy.fire_mask_classes == frozenset({10, 11, 12, 13, 14, 15, 30, 31, 32, 33, 34, 35})


def test_quantity_policies_match_noaa_file_metadata() -> None:
    contract = load_contract()
    temperature = contract.policy.quantity("temperature")
    area = contract.policy.quantity("area")
    power = contract.policy.quantity("power")
    assert temperature.variable == "Temp" and temperature.eligible_mask == frozenset({10, 30})
    assert area.variable == "Area" and area.eligible_mask == frozenset({10, 30})
    assert power.variable == "Power" and power.eligible_mask == frozenset({10, 13, 14, 30, 33, 34})
    for quantity in (temperature, area, power):
        assert quantity.eligible_dqf == frozenset({0})


def test_goes19_host_registered_consistently() -> None:
    registry = json.loads((ROOT / "shared/data-sources.json").read_text(encoding="utf-8"))
    goes = next(item for item in registry["sources"] if item["id"] == "goes19")
    assert goes["endpointHosts"] == ["noaa-goes19.s3.amazonaws.com"]
    assert "noaa-goes19.s3.amazonaws.com" in REGISTERED_ENDPOINT_HOSTS
    assert goes["credentials"] == "none"


def test_fire_contract_budgets_and_namespace() -> None:
    contract = load_contract()
    assert contract.latest_path == "fire/latest.json"
    assert contract.manifests_prefix == "fire/manifests"
    assert contract.assets_prefix == "fire/assets"
    assert contract.max_download_bytes > 0
    assert contract.retained_scans >= 288
    assert contract.rule_ids
    assert len(set(contract.rule_ids)) == len(contract.rule_ids)


def test_contract_content_hash_is_canonical_and_content_sensitive() -> None:
    contract = load_contract()
    assert contract.content_sha256 == contract_content_sha256(contract.raw)
    assert len(contract.content_sha256) == 64
    assert contract_content_sha256({"b": 1, "a": 2}) == contract_content_sha256({"a": 2, "b": 1})
    assert contract_content_sha256({"a": 2}) != contract_content_sha256({"a": 3})
