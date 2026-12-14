from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from ingest.fire.cli import main
from ingest.fire.evidence import replay_evidence, verify_evidence_digest
from ingest.fire.pipeline import AuditOutcome, build_scan_summary
from ingest.fire.policies import FireContract, load_contract
from tests.python.fire.fixtures import singleton_pixel, write_synthetic_netcdf


def _audit(
    pixels: list[dict[str, Any]],
    override: dict[str, dict[str, float | int | None]] | None = None,
) -> tuple[FireContract, AuditOutcome]:
    from ingest.fire.pipeline import audit_path

    tmp = tempfile.mkdtemp()
    path = write_synthetic_netcdf(Path(tmp) / "scan.nc", pixels, reported_override=override)
    contract = load_contract()
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return contract, audit_path(path, source_url=path.as_uri(), contract=contract, git_revision="test-revision", expected_sha256=sha)


def test_evidence_digests_replay_and_tamper_detection() -> None:
    override: dict[str, dict[str, float | int | None]] = {
        "temperature": {"minimum": 0.0},
        "area": {"minimum": 0.0},
        "power": {"minimum": 0.0},
    }
    contract, outcome = _audit([singleton_pixel()], override)
    verification_records = [r for r in outcome.evidence if r["findingKind"] == "verification"]
    assert len(verification_records) == 3
    for record in verification_records:
        assert verify_evidence_digest(record)
        assert record["source"]["sha256"]
        assert record["validator"]["gitRevision"] == "test-revision"
        assert record["solver"]["result"] == "UNSAT"
        assert record["constraint"]["smtlib"]
        replay = replay_evidence(record)
        assert replay.digest_valid and replay.matches and replay.replayed_status == "UNSAT"
    tampered = dict(verification_records[0])
    tampered["explanation"] = "tampered"
    assert not verify_evidence_digest(tampered)
    assert not replay_evidence(tampered).matches
    summary = build_scan_summary(outcome, contract)
    assert summary["contradictions"]
    assert len(summary["evidenceDigests"]) == len(outcome.evidence)


def test_compatible_scan_produces_no_verification_evidence() -> None:
    _, outcome = _audit([singleton_pixel()])
    assert [r for r in outcome.evidence if r["findingKind"] == "verification"] == []
    assert outcome.validation.status == "pass"


def test_cli_prove_and_audit(tmp_path: Path, capsys: Any) -> None:
    assert main(["prove"]) == 0
    proofs = json.loads(capsys.readouterr().out)
    assert {p["status"] for p in proofs} == {"UNSAT"}
    assert main(["prove", "--broken"]) == 0
    capsys.readouterr()

    path = write_synthetic_netcdf(
        tmp_path / "scan.nc",
        [singleton_pixel()],
        reported_override={"temperature": {"minimum": 0.0}},
    )
    out_dir = tmp_path / "audit-out"
    assert main(["audit", str(path), "--out", str(out_dir), "--git-rev", "test-rev"]) == 0
    capsys.readouterr()  # discard audit summary printed before replay output
    summary = json.loads((out_dir / "audit.json").read_text(encoding="utf-8"))
    assert summary["quantities"]["temperature"]["verification"] == "UNSAT"
    evidence_files = sorted((out_dir / "evidence").glob("*.json"))
    assert evidence_files
    verification_file = next(p for p in evidence_files if "UNSAT" in p.read_text(encoding="utf-8"))
    assert main(["replay", str(verification_file)]) == 0
    replay_payload = json.loads(capsys.readouterr().out)
    assert replay_payload["matches"] is True
    assert (out_dir / "evidence").glob("*.smt2")
    assert list((out_dir / "evidence").glob("*.smt2"))
