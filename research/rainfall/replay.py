"""Replay packaged rainfall inputs with the independent HDF5 reader."""

import hashlib
import importlib.util
import json
import math
from pathlib import Path

import h5py
import numpy as np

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


def flag_check(path: Path, counts: list, reported: dict) -> dict:
    """Use HDF5 attributes and independently tallied codes to replay every legacy fraction."""
    with h5py.File(path, "r") as source:
        attrs = source["DQF"].attrs
        meanings = attrs.get("flag_meanings", b"")
        if isinstance(meanings, bytes):
            meanings = meanings.decode("utf-8")
        fill = int(np.asarray(attrs.get("_FillValue", 255)).item()) & 255
        valid = sum(counts) - counts[fill]
        flags = dict()
        for label, mask, value in zip(meanings.split(), attrs.get("flag_masks", []), attrs.get("flag_values", []), strict=True):
            name = "percent_" + label
            if name not in attrs or not valid:
                continue
            raw = float(np.asarray(attrs[name]).item())
            matches = np.bitwise_and(np.arange(256), int(mask)) == int(value)
            matches[fill] = False
            count = int(np.dot(matches, counts))
            expected = reported.get(name, {})
            if expected.get("raw") != raw or not same(count / valid, expected.get("fraction")):
                raise ValueError("Independent quality disagreement for " + name)
            flags[name] = count
        if flags.keys() != reported.keys():
            raise ValueError("Quality attribute set changed")
        return dict(valid=valid, fill=counts[fill], counts=flags)


def verify_enterprise(independent: dict, expected: dict) -> None:
    counts = independent["quality_counts"]
    fill = int(np.asarray(independent["metadata_attributes"]["quality"].get("_FillValue", -1)).item()) & 255
    population = {i: n for i, n in enumerate(counts) if i != fill}
    valid = sum(population.values())
    success = valid - sum(n for i, n in population.items() if i & 1)
    best = population.get(0, 0)

    def pct(n: int) -> float | None:
        return n * 100 / valid if valid else None

    quantities = {
        "total_number_retrievals": (success, valid),
        "percentage_optimal_retrievals": (pct(best), pct(success)),
        "percentage_bad_retrievals": (pct(valid - best), pct(valid - success)),
    }
    if {x["name"].split(".")[-1] for x in expected["fields"]} != quantities.keys():
        raise ValueError("Enterprise fields differ")
    for field in expected["fields"]:
        calculated, alternative = quantities[field["name"].split(".")[-1]]
        if not same(calculated, field["calculated"]) or not same(alternative, field["bit0_alternative"]):
            raise ValueError("Enterprise calculation differs")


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
        if case["product"] == "enterprise":
            verify_enterprise(independent, expected)
        if case["product"] == "legacy" and "quality_percentages" in expected:
            checked = flag_check(path, independent["quality_counts"], expected["quality_percentages"])
            if "independent_flags" in expected and checked != expected["independent_flags"]:
                raise ValueError("Quality flag result changed")
        for field in expected["fields"]:
            if not same(independent["scalars"].get(field["name"]), field["raw"]):
                raise ValueError(f"Scalar mismatch: {field['name']}")
        certificate = expected.get("proof_certificate")
        if certificate is not None:
            bounds = independent["metadata_attributes"]["rain"].get("valid_range")
            sparse = [[i, n] for i, n in enumerate(independent["hist"]) if n]
            # Primary scalar serialization uses binary64 even for counts.
            scalars = {k: None if v is None else float(v) for k, v in independent["scalars"].items()}
            rebuilt = proof.build(sparse, independent["scale"], independent["offset"], scalars, bounds)
            if not proof.verify(certificate) or rebuilt != certificate:
                raise ValueError("Proof certificate differs from the independent source reconstruction")
            print("Verified conditional interval certificate")
        else:
            print("No proof certificate supplied")
        print(f"Verified {case['file']}: raw fields, quality counts, encoded-grid metrics")
    print("Replay does not establish the producer's eligibility rules or software cause.")


if __name__ == "__main__":
    main()
