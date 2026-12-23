import csv
import hashlib
import json

import pytest
from research.station import falsify_prospective as prospective


def fixture_capture(tmp_path):
    capture = tmp_path / "capture"
    capture.mkdir()
    notice = tmp_path / "notice.json"
    notice.write_text(json.dumps({"notice": json.dumps({"properties": {"gts": {"ttaaii": "ISAA01", "cccc": "CCCC"}}})}))
    payload = b"bulletin"
    (capture / "a.bin").write_bytes(payload)
    digest = hashlib.sha512(payload).hexdigest()
    (capture / "ordered.jsonl").write_text(json.dumps({"file": "a.bin", "sha512": digest, "frames": []}) + "\n")
    with (capture / "index.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["path", "notice_sha256", "status", "file"])
        writer.writerow([notice, hashlib.sha256(notice.read_bytes()).hexdigest(), "verified", "a.bin"])
    return capture, notice, payload


def test_rejects_modified_notice_before_freezing(tmp_path):
    capture, notice, _ = fixture_capture(tmp_path)
    notice.write_text('{"changed":true}')
    with pytest.raises(ValueError, match="notice digest"):
        prospective.prepare(capture, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_rejects_mismatched_notice_payload(tmp_path, monkeypatch):
    capture, _, payload = fixture_capture(tmp_path)
    monkeypatch.setattr(prospective, "reference", lambda _: ("url", hashlib.sha512(b"other").digest(), len(payload)))
    with pytest.raises(ValueError, match="bulletin digest"):
        prospective.prepare(capture, tmp_path / "output")


def test_rejects_unverified_ordered_payload(tmp_path):
    capture, _, _ = fixture_capture(tmp_path)
    (capture / "a.bin").write_bytes(b"changed")
    with pytest.raises(ValueError, match="unverified"):
        prospective.prepare(capture, tmp_path / "output")


def test_manifest_seals_inventory_and_does_not_claim_credit(tmp_path, monkeypatch):
    capture, _, payload = fixture_capture(tmp_path)
    monkeypatch.setattr(prospective, "reference", lambda _: ("url", hashlib.sha512(payload).digest(), len(payload)))
    monkeypatch.setattr(prospective, "audit", lambda src, dest: dest.write_bytes((src / "ordered.jsonl").read_bytes()))
    monkeypatch.setattr(prospective, "freeze", lambda _source, out: out.write_text("forecast"))
    monkeypatch.setattr(prospective.subprocess, "run", lambda *args, **kwargs: None)
    out = tmp_path / "output"
    prospective.prepare(capture, out)
    manifest = json.loads((out / "commitment.json").read_bytes())
    assert manifest["confirmatory_credit"] is False
    assert manifest["ordered_sha256"] == hashlib.sha256((capture / "ordered.jsonl").read_bytes()).hexdigest()
    assert manifest["payloads"] == [{"file": "a.bin", "sha512": hashlib.sha512(payload).hexdigest()}]
    assert manifest["notices"][0]["status"] == "verified"


def test_rejects_rewritten_decode_with_valid_payload(tmp_path, monkeypatch):
    capture, _, payload = fixture_capture(tmp_path)
    monkeypatch.setattr(prospective, "reference", lambda _: ("url", hashlib.sha512(payload).digest(), len(payload)))
    original = (capture / "ordered.jsonl").read_bytes()
    record = json.loads(original)
    record["frames"] = [{"status": "excluded"}]
    (capture / "ordered.jsonl").write_text(json.dumps(record) + "\n")
    monkeypatch.setattr(prospective, "audit", lambda _, dest: dest.write_bytes(original))
    with pytest.raises(ValueError, match="decoded payload mismatch"):
        prospective.prepare(capture, tmp_path / "output")
    assert not (tmp_path / "output/commitment.json").exists()


def test_joint_requires_identity_missingness_and_all_fields():
    from research.station.falsify_joint import CORE, joint

    row = {}
    forecasts = []
    for variable in CORE:
        row[variable] = ""
        for col, val in (
            ("Measurement_Code", ""),
            ("Quality_Code", ""),
            ("Source_Code", "412"),
            ("Report_Type", "FM94_1"),
            ("Source_Station_ID", "WMO-86695"),
        ):
            row[variable + "_" + col] = val
        forecasts.append(dict(stamp="202612190500", sid=86695, variable=variable, variants=[[1, 1, None, 0, None]]))
    pubs = {("202612190500", 86695): [("f", row)]}
    result = joint(forecasts, pubs)
    assert result["counts"]["shifted"] == 1 and result["counts"]["named_primary"] == 0
    assert joint(forecasts[:-1], pubs)["counts"]["missing_forecast_field"] == 1
    assert joint(forecasts, {})["exact_count_bounds"]["shifted"] == [0, 1]
    row[CORE[0] + "_Source_Station_ID"] = "WMO-86694"
    assert joint(forecasts, pubs)["counts"]["unresolved_publication"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        joint(forecasts + forecasts, pubs)


def test_singleton_blocks_overlapping_key(tmp_path):
    from research.station.boundary_order import predict
    from research.station.falsify_joint import joint
    from research.station.trace_wis import KEYS

    rows = [dict(sid=s, stamp="202612190500", cells=[[10, 20] for _ in KEYS]) for s in (81660, 86695)]
    frames = [dict(n=len(group), status="decoded", rows=group, predictions=predict(group)) for group in (rows, rows[1:])]
    source = tmp_path / "source"
    source.write_text(json.dumps(dict(frames=frames)))
    out = tmp_path / "out"
    prospective.freeze(source, out)
    result = joint(json.loads(out.read_bytes())["rows"], {})
    assert result["counts"]["overlapping_singleton"] == 1
    assert result["counts"]["unresolved_publication"] == 1


@pytest.mark.parametrize("dependency", ["trace_compare.py", "sigma_blind.py"])
def test_scoring_fails_before_access_on_changed_dependency(tmp_path, dependency):
    from research.station import falsify_joint as joint

    forecast = tmp_path / "forecast.json"
    forecast.write_bytes(b"{}")
    code = {
        n: prospective.sha(prospective.Path(joint.__file__).with_name(n))
        for n in ("falsify_joint.py", "trace_compare.py", "sigma_blind.py")
    }
    code[dependency] = "changed"
    m = tmp_path / "commitment.json"
    m.write_text(json.dumps(dict(format="source412-input-commitment-v1", forecast_sha256=prospective.sha(forecast), code_sha256=code)))
    with pytest.raises(ValueError, match="scoring code"):
        joint.score(m, prospective.sha(m), tmp_path / "nonexistent", tmp_path / "result")


def test_contrast_uses_joint_outcomes_and_excludes_singletons():
    from research.station.falsify_feasibility import CORE, contrast

    rows = [dict(stamp="202612202200", sid=1, variable=k, variants=[[1, 1, None, 0, None]]) for k in CORE]
    counts, vectors = contrast(rows)
    assert len(vectors) == 1
    assert counts["paired"] == counts["named_primary"] == 1 and counts["donor_primary"] == 0
    rows[0]["singleton_overlap"] = True
    assert contrast(rows)[1] == []
    with pytest.raises(ValueError, match="duplicate"):
        contrast(rows + rows)


def test_pilot_certificate_distinguishes_zero_from_missing_and_rejects_nonintegers(tmp_path):
    from research.station.falsify_feasibility import CORE, certificate, contrast

    rows = [dict(stamp="202612202200", sid=1, variable=k, variants=[[1, 1, None, 0, None]]) for k in CORE]
    counts, vectors = contrast(rows)
    proof = tmp_path / "pilot.lean"
    certificate(vectors, counts, proof)
    text = proof.read_text()
    assert "none,none,none,none" in text and "some (0 : Int)" in text
    assert "length ≤ 1" in text and "length ≤ 0" in text
    rows[0]["variants"][0][2] = 0.1
    counts, vectors = contrast(rows)
    with pytest.raises(ValueError, match="noninteger"):
        certificate(vectors, counts, tmp_path / "invalid.lean")
