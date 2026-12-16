"""Replay packaged rainfall inputs with the independent HDF5 reader."""

import hashlib
import importlib.util
import json
import math
from pathlib import Path

_reader = importlib.util.spec_from_file_location("rainfall_secondary", Path(__file__).resolve().with_name("secondary.py"))
if _reader is None or _reader.loader is None:
    raise RuntimeError("Independent reader unavailable")
secondary = importlib.util.module_from_spec(_reader)
_reader.loader.exec_module(secondary)

_proof_spec = importlib.util.spec_from_file_location("rainfall_proof", Path(__file__).resolve().with_name("proof.py"))
if _proof_spec is None or _proof_spec.loader is None:
    raise RuntimeError("Proof verifier unavailable")
proof = importlib.util.module_from_spec(_proof_spec)
_proof_spec.loader.exec_module(proof)


def same(actual: object, expected: object) -> bool:
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-10)
    return actual == expected


def main() -> None:
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest.json").read_text())
    examples = manifest["examples"]
    if not examples:
        raise ValueError("Evidence package contains no examples")
    for case in examples:
        path = (root / case["file"]).resolve(strict=True)
        if not path.is_relative_to(root / "files") or not path.is_file():
            raise ValueError("Unsafe evidence path")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != case["sha256"]:
            raise ValueError("Evidence hash mismatch")
        independent = secondary.read(path, case["product"])
        expected = case["result"]
        recomputed = secondary.metrics(independent)
        if set(recomputed) != set(expected["metrics"]):
            raise ValueError("Metric set differs")
        for name, value in recomputed.items():
            if not same(value, expected["metrics"][name]):
                raise ValueError(f"Metric mismatch: {name}")
        if independent["quality_counts"] != expected["quality_counts"]:
            raise ValueError("Quality count mismatch")
        for field in expected["fields"]:
            if not same(independent["scalars"].get(field["name"]), field["raw"]):
                raise ValueError(f"Scalar mismatch: {field['name']}")
        certificate = expected.get("proof_certificate")
        if certificate is not None:
            bounds = independent["metadata_attributes"]["rain"].get("valid_range")
            sparse = [[i, n] for i, n in enumerate(independent["hist"]) if n]
            rebuilt = proof.build(sparse, independent["scale"], independent["offset"], independent["scalars"], bounds)
            if not proof.verify(certificate) or rebuilt != certificate:
                raise ValueError("Proof certificate differs from the independent source reconstruction")
            print("Verified conditional interval certificate")
        else:
            print("No proof certificate supplied")
        print(f"Verified {case['file']}: raw fields, quality counts, encoded-grid metrics")
    print("Replay does not establish the producer's eligibility rules or software cause.")


if __name__ == "__main__":
    main()
