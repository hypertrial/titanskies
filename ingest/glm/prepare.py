"""Prepare a new Bettong 4.1 GLM edition from retained pins and an authored example.

This never opens or changes the historical ledger or publication. The output
must not exist. The independent author must record their own example in the new
ledger before an operator freezes this draft.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from ingest.bettong_runtime import require_bettong
from ingest.glm import investigation as lab

OLD_CONTRACT_SHA256 = "d8009eac7d1bde2884e8ffa547b75938535553436f2d3dc06b92f864ea69b86a"
OLD_REGISTRY_SHA256 = "2feccf685a3b935c383d830c9f02a7ce1ed2d707a9a9b54baa8bc92211d70387"


def _sha(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def prepare(output: Path, raw: Path, golden: Path, registry: Path, example: Path, checksums: Path) -> None:
    """Validate every source and create a fresh, unfrozen schema-4 edition."""
    require_bettong()
    output, raw = output.resolve(), raw.resolve()
    protected = (lab.REPO_ROOT, lab.REPO_ROOT.parent / "titanskies-data" / "bettong")
    if output.exists() or any(lab._within(output, root) for root in protected):
        raise ValueError("output must be a new directory outside the repository and historical Bettong roots")
    old_path = lab.REPO_ROOT / "shared" / "glm-hierarchy-contract-v1.json"
    if _sha(old_path) != OLD_CONTRACT_SHA256:
        raise ValueError("historical GLM contract bytes differ from the retained pin")
    old = json.loads(old_path.read_text(encoding="utf-8"))
    units, golden_units = old["extensions"]["x_units"], old["extensions"]["x_golden_units"]
    if _sha(registry) != OLD_REGISTRY_SHA256:
        raise ValueError("historical source registry differs from the retained pin")
    if len(units) != 350 or len(golden_units) != 1 or _sha(golden) != golden_units[0]["sha256"]:
        raise ValueError("the retained population or golden source does not match the frozen contract")
    for unit in units:
        path = lab._source_path(raw, unit["file"])
        if _sha(path) != unit["sha256"]:
            raise ValueError(f"raw source hash mismatch: {unit['file']}")
        with path.open("rb") as handle:
            if unit["supplier_checksum"] != hashlib.file_digest(handle, "md5").hexdigest():
                raise ValueError(f"supplier checksum mismatch: {unit['file']}")
    _write_edition(output, old, golden, registry, example, checksums)


def _write_edition(output: Path, old: dict[str, Any], golden: Path, registry: Path, example: Path, checksums: Path) -> None:
    """Assemble a new draft from the checked population and an independent worked example."""
    from bettong.canonical import canonical_json_bytes
    from bettong.contracts import validate_contract

    units, golden_units = old["extensions"]["x_units"], old["extensions"]["x_golden_units"]
    metadata = json.loads(checksums.read_text(encoding="utf-8"))
    authored = json.loads((example / "example.json").read_text(encoding="utf-8"))
    example_units = []
    for name, binding in metadata.items():
        path = lab._source_path(example, name)
        if _sha(path) != binding["sha256"]:
            raise ValueError(f"worked-example file hash mismatch: {name}")
        example_units.append({"file": name, "sha256": binding["sha256"], "supplier_checksum": binding["supplier_md5"]})
    for case in authored["cases"]:
        for item in case["files"]:
            if item["name"] not in metadata or item["sha256"] != metadata[item["name"]]["sha256"] or case["unit_ref"] != item["name"]:
                raise ValueError("worked-example file and unit bindings differ")
    extensions = {"x_units": units, "x_golden_units": golden_units, "x_example_units": example_units}
    lab._listed({"extensions": extensions})
    lean = lab.REPO_ROOT / lab.LEAN_COMMAND[0]
    if not lean.is_file():
        raise ValueError("build the GLM Lean checker before preparing the edition")
    protocol = (lab.REPO_ROOT / "docs" / "GLM_VERIFICATION.md").read_text(encoding="utf-8")
    model = protocol[protocol.index("## The Model and the Claim") : protocol.index("Z3 decides")]
    gate = protocol[protocol.index("## Provenance Gate") : protocol.index("## Energies Are Diagnostic Only")]
    checksum = next(line for line in protocol.splitlines() if line.startswith("- **Supplier checksum compared.**"))
    protocol_text = (model + gate + "\n" + checksum + "\n").encode()
    format_text = (lab.REPO_ROOT / "ingest" / "glm" / "GLM_FORMAT.txt").read_bytes()

    def sha_bytes(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    # The author saw these exact copies. A changed document requires a new blind example.
    if (
        sha_bytes(protocol_text) != "ba48e90a49d462b7a874a110efb9e9d8232cacabca6e2903eb5a7c2a83cf615a"
        or sha_bytes(format_text) != "cb590b61ab94477521b6af08aeb675c7aaf1735a8867d48bcf31f7c219ff2b7e"
    ):
        raise ValueError("worked-example documents differ from the independently authored copies")
    pins = []
    for name, module in sorted(sys.modules.copy().items()):
        file = getattr(module, "__file__", None)
        if file and (name == "ingest" or name.startswith("ingest.")) and name != __name__:
            path = Path(file).resolve()
            pins.append({"path": path.relative_to(lab.REPO_ROOT).as_posix(), "sha256": _sha(path)})
    fields = [*(f"scalars.{name}" for name in lab.SCALARS), "scalars.supplier_checksum", *(f"arrays.{name}" for name in lab.COUNTS)]

    def document(identifier: str, title: str, data: bytes, date: str) -> dict[str, Any]:
        return {
            "id": identifier,
            "title": title,
            "file": f"{identifier}-original.txt",
            "sha256": sha_bytes(data),
            "text": f"{identifier}.txt",
            "text_sha256": sha_bytes(data),
            "from": date,
            "to": None,
            "open_because": "The retained interpretation remains in use for this edition.",
        }

    frame = canonical_json_bytes({"units": units, "golden_units": golden_units, "example_units": example_units})
    second = (lab.REPO_ROOT / "ingest" / "glm" / "second_reader.py").read_bytes()
    contract = {
        "schema": "bettong.contract/4",
        "investigation": lab.SLUG,
        "version": 2,
        "mode": "exploratory",
        "question": old["question"],
        "populations": old["populations"],
        "claims": [
            {
                "id": lab.CLAIM,
                "description": "The file hierarchy is closed.",
                "population_id": "glm-files",
                "check": "lab",
                "checker_files": pins,
                "fields": fields,
                "undated_because": "Each file is checked on its own.",
                "cites": [
                    {
                        "document": "glm-protocol",
                        "quote": "For one file, SAT exactly when all of the following hold:",
                        "place": "The Model and the Claim",
                    },
                    {
                        "document": "glm-format",
                        "quote": "The sample is an invented NetCDF/HDF5 file. One file represents one unit, named by its file name.",
                        "place": "GLM Example Format",
                    },
                ],
            }
        ],
        "tables": lab.table_specs(),
        "documents": [
            document("glm-protocol", "GLM Verification: Model and Provenance Gate", protocol_text, "2026-12-25"),
            document("glm-format", "GLM Example Format", format_text, "2026-12-30"),
        ],
        "example": {"file": "example/example.json", "sha256": _sha(example / "example.json")},
        "solver": {
            "engine": "z3",
            "timeout_seconds": 10,
            "independent": {
                "required": True,
                "engine": "lean",
                "command": list(lab.LEAN_COMMAND),
                "command_sha256": _sha(lean),
                "timeout_seconds": lab.LEAN_TIMEOUT,
            },
        },
        "second_reader": {
            "command": [str(Path(sys.executable).absolute()), "second_reader.py"],
            "files": [{"path": "second_reader.py", "sha256": sha_bytes(second)}, {"path": "glm-units.json", "sha256": sha_bytes(frame)}],
            "timeout_seconds": 600,
        },
        "regression": {
            "golden_ref": f"investigations/{lab.SLUG}/golden.nc",
            "golden_sha256": _sha(golden),
            "expected": {lab.CLAIM: {golden_units[0]["file"]: "SAT"}},
        },
        "budgets": old["budgets"],
        "policy": {"allowed_hosts": [], "publish": True, "requires_verifier_attestation": True},
        "promotion": {"min_coverage": "1", "max_inconclusive": 0},
        "publication": {
            "csv_columns": [
                "unit_ref",
                "claim_id",
                "verdict",
                *(f"reported.scalars.{name}" for name in (*lab.SCALARS, "supplier_checksum")),
                *(f"recomputed.{name}" for name in lab.COUNTS),
            ],
            "allow_preliminary": False,
        },
        "extensions": extensions,
    }
    validate_contract(contract)
    output.mkdir(parents=False, exist_ok=False)
    contracts, investigation = output / "contracts", output / "investigations" / lab.SLUG
    contracts.mkdir()
    investigation.mkdir(parents=True)
    (output / "publication").mkdir()
    (contracts / "example").mkdir()
    for name in metadata:
        shutil.copyfile(example / name, contracts / "example" / name)
    shutil.copyfile(example / "example.json", contracts / "example" / "example.json")
    shutil.copyfile(golden, investigation / "golden.nc")
    shutil.copyfile(registry, contracts / "data-sources.json")
    for name, data in (("glm-protocol", protocol_text), ("glm-format", format_text)):
        (contracts / f"{name}.txt").write_bytes(data)
        (contracts / f"{name}-original.txt").write_bytes(data)
    (contracts / "second_reader.py").write_bytes(second)
    (contracts / "glm-units.json").write_bytes(frame)
    (contracts / f"{lab.SLUG}-contract-v2.json").write_bytes(canonical_json_bytes(contract) + b"\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("output", "raw", "golden", "registry", "example", "checksums"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.output, args.raw, args.golden, args.registry, args.example, args.checksums)


if __name__ == "__main__":
    main()
