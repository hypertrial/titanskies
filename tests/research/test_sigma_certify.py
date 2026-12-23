import csv
import hashlib

import pytest
from research.station import sigma_certify


def test_generator_checks_case_and_container(tmp_path, monkeypatch):
    root = tmp_path / "root"
    results = root / "results"
    inputs = root / "inputs"
    results.mkdir(parents=True)
    inputs.mkdir()
    frame = b"BUFR\x00\x00\x30" + bytes(41)
    digest = hashlib.sha256(frame).hexdigest()
    (inputs / "2026121600.bufr").write_bytes(frame)
    with (results / "inventory.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=["status", "sha", "container", "offset"])
        writer.writeheader()
        writer.writerow(dict(status="decoded", sha=digest, container="2026121600-" + digest, offset=0))
    case = dict(
        sha=digest,
        wind="match",
        pos="2",
        origin_pos="1",
        occurrence="2",
        code="9",
        sid="2",
        donor="1",
        stamp="202612160000",
        obs="(None, 300, 4000, None)",
        pred="(None, 300, 4000, None)",
        ed="18",
    )

    def write_case():
        with (results / "cases.csv").open("w") as f:
            writer = csv.DictWriter(f, fieldnames=case)
            writer.writeheader()
            writer.writerow(case)

    write_case()
    monkeypatch.setattr(sigma_certify.stream, "tables", lambda *args: None)
    rows = [(1, case["stamp"], [(1, 2), (3, 4)], [9, 63], 0, 0), (2, case["stamp"], [(5, 6)], [], 0, None)]
    offsets = [{11002: [(0, 1)], 11001: [(0, 2)]}, {11002: [(0, 5)], 11001: [(0, 6)]}]
    monkeypatch.setattr(sigma_certify, "wind_offsets", lambda *args: (rows, offsets))
    counts = sigma_certify.generate(root, results, root / "out")
    assert counts == {"matches": 1, "own_different": 1}
    assert "address [2, 1] 2 0" in (root / "out" / "Evidence.lean").read_text()
    with (results / "cases.csv").open("a", newline="") as f:
        csv.DictWriter(f, fieldnames=case).writerow(case)
    with pytest.raises(ValueError, match="duplicate certificate"):
        sigma_certify.generate(root, results, root / "duplicate")
    case["obs"] = "(None, 400, 4000, None)"
    write_case()
    with pytest.raises(ValueError, match="case disagreement"):
        sigma_certify.generate(root, results, root / "bad")
    (inputs / "2026121600.bufr").write_bytes(frame + b"x")
    with pytest.raises(ValueError, match="container digest"):
        sigma_certify.generate(root, results, root / "changed")
