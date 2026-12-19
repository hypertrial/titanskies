"""Generate (or verify) the committed synthetic NASA demo evidence.

Every record is built from synthetic scenes defined in this file — no
satellite data, no network, no credentials. Sealed records embed the solver
version, so the bytes can differ across Z3 versions; `--check` therefore
verifies the committed files semantically — manifest hashes, record seals,
and regenerated statuses — rather than comparing bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
DEMO_ROOT = REPO_ROOT / "public" / "demo"
GIT_REVISION = "synthetic-demo"


def _dump(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _landsat_records() -> tuple[dict[str, Any], list[tuple[str, dict[str, Any], str]]]:
    # Contract v2 retired the CLOUD_COVER verdict (diagnostic-only); the
    # promoted Landsat claim is the QA_RADSAT reserved-bit discipline, so
    # the synthetic demo seals RADSAT records.
    from ingest.landsat.checker import check_radsat_reserved, count_radsat
    from ingest.landsat.contract import load_contract
    from ingest.landsat.evidence import build_radsat_evidence

    contract = load_contract()
    provenance: dict[str, Any] = {
        "supplier_content_md5": "0" * 32,
        "synthetic": True,
    }
    source: dict[str, Any] = {
        "synthetic": True,
        "description": "Synthetic QA_RADSAT-like array defined in scripts/generate_nasa_demo.py",
        "sceneId": "synthetic-landsat-demo",
    }
    records: list[tuple[str, dict[str, Any], str]] = []
    clean = np.zeros((4, 5), dtype=np.uint16)
    clean.flat[0:3] = 1  # band-1 saturation bit 0 (not reserved)
    feasible = check_radsat_reserved(count_radsat(clean), provenance)
    records.append(
        (
            "evidence-feasible.json",
            build_radsat_evidence(contract, feasible, source=source, git_revision=GIT_REVISION, provenance=provenance),
            feasible.status,
        )
    )
    dirty = clean.copy()
    dirty.flat[5] = 1 << 7  # reserved bit 7 set
    infeasible = check_radsat_reserved(count_radsat(dirty), provenance)
    records.append(
        (
            "evidence-infeasible.json",
            build_radsat_evidence(contract, infeasible, source=source, git_revision=GIT_REVISION, provenance=provenance),
            infeasible.status,
        )
    )
    manifest_product: dict[str, Any] = {
        "id": "landsat",
        "contractVersion": contract.version,
        "contractContentSha256": contract.content_sha256,
    }
    return manifest_product, records


def _viirs_records() -> tuple[dict[str, Any], list[tuple[str, dict[str, Any], str]]]:
    from ingest.viirs.checker import check_counts_and_frp
    from ingest.viirs.contract import load_contract
    from ingest.viirs.evidence import build_evidence

    contract = load_contract()
    mask = np.array([[0, 7, 7, 8], [9, 0, 7, 8]], dtype=np.uint8)
    lines = np.array([0, 0, 0, 0, 1, 1], dtype=np.int32)
    samples = np.array([1, 2, 3, 1, 0, 3], dtype=np.int32)
    frp = np.array([10.0, 20.0, 30.0, 40.0, 50.0, 60.0], dtype=np.float32)
    source_sha256 = hashlib.sha256(mask.tobytes() + frp.tobytes()).hexdigest()

    def build(lines_: np.ndarray, samples_: np.ndarray, frp_: np.ndarray) -> tuple[dict[str, Any], str]:
        result = check_counts_and_frp(mask, lines_, samples_, frp_, index_base=0)
        record = build_evidence(
            contract=contract,
            result=result,
            git_revision=GIT_REVISION,
            source_name="synthetic-viirs-demo",
            source_sha256=source_sha256,
        )
        return record, result.status

    feasible_record, feasible_status = build(lines, samples, frp)
    extra_lines = np.append(lines, 0)
    extra_samples = np.append(samples, 1)
    extra_frp = np.append(frp, np.float32(10.0))
    infeasible_record, infeasible_status = build(extra_lines, extra_samples, extra_frp)
    records = [
        ("evidence-feasible.json", feasible_record, feasible_status),
        ("evidence-infeasible.json", infeasible_record, infeasible_status),
    ]
    manifest_product: dict[str, Any] = {
        "id": "viirs",
        "contractVersion": contract.version,
        "contractContentSha256": contract.content_sha256,
    }
    return manifest_product, records


def _imerg_records() -> tuple[dict[str, Any], list[tuple[str, dict[str, Any], str]]]:
    from ingest.imerg.checker import check_daily_grid, check_monthly, exact_fraction_from_float32
    from ingest.imerg.contract import load_contract
    from ingest.imerg.evidence import build_daily_evidence, build_monthly_evidence

    contract = load_contract()
    source: dict[str, Any] = {"synthetic": True, "description": "Synthetic IMERG-like grids defined in scripts/generate_nasa_demo.py"}
    fifth = Fraction(1, 5)
    half_hourly = [[fifth] * 48, [fifth] * 48]
    daily = [exact_fraction_from_float32(4.8), Fraction(99)]
    daily_result = check_daily_grid(half_hourly, daily)
    daily_records = build_daily_evidence(contract, daily_result, git_revision=GIT_REVISION, source=source)
    monthly_result = check_monthly([Fraction(1)] * 30, Fraction(1000))
    monthly_records = build_monthly_evidence(contract, monthly_result, git_revision=GIT_REVISION, source=source)
    records: list[tuple[str, dict[str, Any], str]] = []
    for record in daily_records:
        records.append(("evidence-daily-counterexample.json", record, str(record.get("rule", {}).get("status", ""))))
    for record in monthly_records:
        records.append(("evidence-monthly-counterexample.json", record, str(record.get("rule", {}).get("status", ""))))
    manifest_product: dict[str, Any] = {
        "id": "imerg",
        "contractVersion": contract.version,
        "contractContentSha256": contract.content_sha256,
    }
    return manifest_product, records


def _all_files() -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    products: list[dict[str, Any]] = []
    for product_id, builder in (
        ("landsat", _landsat_records),
        ("viirs", _viirs_records),
        ("imerg", _imerg_records),
    ):
        manifest_product, records = builder()
        evidence_entries: list[dict[str, Any]] = []
        for filename, record, status in records:
            rel = f"demo/{product_id}/{filename}"
            files[rel] = _dump(record)
            evidence_entries.append(
                {
                    "path": rel,
                    "kind": record.get("kind", ""),
                    "status": status,
                    "sha256": hashlib.sha256(files[rel]).hexdigest(),
                }
            )
        manifest_product["evidence"] = evidence_entries
        products.append(manifest_product)
    manifest = {
        "schemaVersion": 1,
        "generatedBy": "scripts/generate_nasa_demo.py",
        "synthetic": True,
        "products": products,
    }
    files["demo/nasa/manifest.json"] = _dump(manifest)
    return files


def _record_status(record: dict[str, Any]) -> str:
    result = record.get("result")
    if isinstance(result, dict) and isinstance(result.get("status"), str):
        return result["status"]
    rule = record.get("rule")
    if isinstance(rule, dict) and isinstance(rule.get("status"), str):
        return rule["status"]
    return ""


def _check_committed(expected: dict[str, bytes]) -> list[str]:
    """Semantically verify committed demo files against regenerated expectations."""
    from ingest.imerg.evidence import verify_seal as imerg_verify_seal
    from ingest.landsat.evidence import verify_seal as landsat_verify_seal
    from ingest.viirs.evidence import verify_seal as viirs_verify_seal

    seal_verifiers = {
        "landsat": landsat_verify_seal,
        "viirs": viirs_verify_seal,
        "imerg": imerg_verify_seal,
    }
    failures: list[str] = []
    manifest_path = DEMO_ROOT / "nasa" / "manifest.json"
    if not manifest_path.exists():
        return [f"missing: {manifest_path.relative_to(REPO_ROOT)}"]
    committed_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_manifest = json.loads(expected["demo/nasa/manifest.json"].decode("utf-8"))
    expected_products = {p["id"]: p for p in expected_manifest["products"]}
    committed_entries: dict[str, dict[str, Any]] = {}
    for product in committed_manifest.get("products", []):
        expected_product = expected_products.get(product.get("id", ""))
        if expected_product is None or product.get("contractContentSha256") != expected_product["contractContentSha256"]:
            failures.append(f"contract hash mismatch: {product.get('id')}")
            continue
        for entry in product.get("evidence", []):
            committed_entries[entry.get("path", "")] = entry
    for rel, content in sorted(expected.items()):
        if rel == "demo/nasa/manifest.json":
            continue
        path = REPO_ROOT / "public" / rel
        entry = committed_entries.get(rel)
        if entry is None or not path.exists():
            failures.append(f"missing manifest entry or file: public/{rel}")
            continue
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
            failures.append(f"manifest sha256 mismatch: public/{rel}")
            continue
        record = json.loads(raw.decode("utf-8"))
        product_id = rel.split("/")[1]
        if not seal_verifiers[product_id](record):
            failures.append(f"seal verification failed: public/{rel}")
            continue
        regenerated = json.loads(content.decode("utf-8"))
        if _record_status(record) != _record_status(regenerated) or entry.get("status") != _record_status(record):
            failures.append(f"status mismatch: public/{rel}")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify committed demo files semantically (manifest hashes, seals, statuses).")
    args = parser.parse_args(argv)
    expected = _all_files()
    if args.check:
        failures = _check_committed(expected)
        for failure in failures:
            print(failure, file=sys.stderr)
        if failures:
            return 1
        print(f"nasa demo evidence verified ({len(expected)} files)")
        return 0
    for rel, content in sorted(expected.items()):
        path = REPO_ROOT / "public" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        print(f"wrote public/{rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
