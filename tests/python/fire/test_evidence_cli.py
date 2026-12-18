from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

from ingest.fire.cli import main
from ingest.fire.evidence import evidence_digest, replay_evidence, verify_evidence_digest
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
    assert len(verification_records) == 1
    assert verification_records[0]["quantity"] == "power"
    for record in verification_records:
        assert verify_evidence_digest(record)
        assert record["source"]["sha256"]
        assert record["validator"]["gitRevision"] == "test-revision"
        assert record["validator"]["contractContentSha256"] == contract.content_sha256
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
        reported_override={"power": {"minimum": 0.0}},
    )
    out_dir = tmp_path / "audit-out"
    assert main(["audit", str(path), "--out", str(out_dir), "--git-rev", "test-rev"]) == 0
    capsys.readouterr()  # discard audit summary printed before replay output
    summary = json.loads((out_dir / "audit.json").read_text(encoding="utf-8"))
    assert summary["quantities"]["power"]["verification"] == "UNSAT"
    evidence_files = sorted((out_dir / "evidence").glob("*.json"))
    assert evidence_files
    verification_file = next(p for p in evidence_files if "UNSAT" in p.read_text(encoding="utf-8"))
    assert main(["replay", str(verification_file)]) == 0
    replay_payload = json.loads(capsys.readouterr().out)
    assert replay_payload["matches"] is True
    assert list((out_dir / "evidence").glob("*.smt2"))


def test_incomplete_population_is_reported_without_claiming_contradiction() -> None:
    pixels = [
        singleton_pixel(row=1, col=1, area_raw=60),
        singleton_pixel(row=1, col=2, area_raw=65535),
    ]
    contract, outcome = _audit(
        pixels,
        {"temperature": {"minimum": 0.0}, "area": {"count": 2, "minimum": 5000.0}},
    )
    area_rules = {rule.rule_id: rule for rule in outcome.validation.rules if rule.quantity == "area"}
    assert area_rules["FIRE-VAL-007-missing-fill-values"].status == "fail"
    assert area_rules["FIRE-VAL-010-reported-vs-recomputed-count"].status == "fail"
    for statistic in ("minimum", "mean", "maximum"):
        rule = next(rule for name, rule in area_rules.items() if f"recomputed-{statistic}" in name)
        assert rule.status == "unknown", rule.message

    result = outcome.consistency["area"]
    assert result.status == "UNKNOWN"
    assert result.reduction == "incomplete"
    assert result.checked_stats == ()
    summary = build_scan_summary(outcome, contract)
    assert summary["quantities"]["area"]["verification"] == "UNKNOWN"
    assert summary["quantities"]["area"]["checkedStats"] == []
    assert not any(item["quantity"] == "area" for item in summary["contradictions"])
    assert summary["quantities"]["temperature"]["excludedStatistics"]["minimum"] == {
        "raw": "0.0",
        "reason": "out_of_range",
        "validRange": ["600", "1200"],
    }
    evidence = next(record for record in outcome.evidence if record["findingKind"] == "verification" and record["quantity"] == "area")
    assert evidence["solver"]["result"] == "UNKNOWN"
    assert evidence["solver"]["name"] is None and evidence["solver"]["version"] is None
    assert evidence["assumptions"]["checkedStats"] == []
    assert evidence["assumptions"]["reduction"] == "incomplete"
    replay = replay_evidence(evidence)
    assert replay.digest_valid and replay.matches and replay.expected_status == "UNKNOWN"
    assert replay.replayed_status is None
    assert "smtlib" not in evidence["constraint"]


def test_unavailable_statistics_do_not_replay_as_compatible(tmp_path: Path, capsys: Any, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)
    write_synthetic_netcdf(
        Path("masked.nc"),
        [singleton_pixel()],
        reported_override={"temperature": {"minimum": 0.0, "mean": 0.0, "maximum": 0.0}},
    )
    assert main(["audit", "masked.nc", "--out", "audit", "--git-rev", "test"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["source"]["url"] == (tmp_path / "masked.nc").resolve().as_uri()
    evidence_dir = tmp_path / "audit" / "evidence"
    (record,) = evidence_dir.glob("*.json")
    assert not list(evidence_dir.glob("*.smt2"))
    assert main(["replay", str(record)]) == 0
    replay = json.loads(capsys.readouterr().out)
    assert replay["expectedStatus"] == "UNKNOWN" and replay["replayedStatus"] is None
    assert replay["digestValid"] and replay["matches"]

    legacy = json.loads(record.read_text())
    legacy["constraint"] = {"smtlib": "(check-sat)"}
    legacy["digest"] = evidence_digest(legacy)
    assert replay_evidence(legacy).replayed_status is None
    legacy["constraint"]["smtlib"] = "(assert false)"
    assert not replay_evidence(legacy).digest_valid


def test_missing_count_and_eligible_pixel_do_not_allow_partial_population_verdict() -> None:
    pixels = [
        singleton_pixel(row=1, col=1, area_raw=60),
        singleton_pixel(row=1, col=2, area_raw=65535),
    ]
    contract, outcome = _audit(pixels, {"area": {"count": None, "minimum": 5000.0}})
    area_rules = {rule.rule_id: rule for rule in outcome.validation.rules if rule.quantity == "area"}
    assert area_rules["FIRE-VAL-007-missing-fill-values"].status == "fail"
    assert area_rules["FIRE-VAL-010-reported-vs-recomputed-count"].status == "unknown"
    for statistic in ("minimum", "mean", "maximum"):
        rule = next(rule for name, rule in area_rules.items() if f"recomputed-{statistic}" in name)
        assert rule.status == "unknown", rule.message
    result = outcome.consistency["area"]
    assert result.status == "UNKNOWN"
    assert result.reduction == "incomplete"
    assert result.checked_stats == ()
    assert not any(item["quantity"] == "area" for item in build_scan_summary(outcome, contract)["contradictions"])


def test_missing_count_with_all_eligible_pixels_available_still_checks_statistics() -> None:
    contract, outcome = _audit([singleton_pixel()], {"power": {"count": None, "minimum": 0.0}})
    count_rule = next(rule for rule in outcome.validation.rules if rule.quantity == "power" and "recomputed-count" in rule.rule_id)
    assert count_rule.status == "unknown"
    result = outcome.consistency["power"]
    assert result.status == "UNSAT"
    assert "minimum" in result.checked_stats
    assert any(item["quantity"] == "power" for item in build_scan_summary(outcome, contract)["contradictions"])
