"""Synthetic Daugavpils correspondence controls; no population completeness claim."""

import pytest
from bettong.correspondence import compare, compare_positions
from bettong.errors import ValidationError


def report(identity, values):
    return identity, tuple(map(str, values)), values


def test_daugavpils_two_alternatives_and_controls_survive_joint_frame():
    # Partition names are explicit source identities, not an enumeration algorithm.
    rows = (
        report("published", (150, 19, 9966, 10205)),
        report("partition-a/alternative", (150, 19, 9966, 10202)),
        report("partition-b/alternative", (150, 19, 9966, 10202)),
        report("named", (124, 4, 10087, 10205)),
        report("partial-a", (150, 19, 10087, 10205)),
        report("partial-b", (124, 4, 9966, 10205)),
    )
    result = compare(tuple(r[0] for r in rows), rows, rows, fields=3)
    assert result.matches == ("partition-a/alternative", "partition-b/alternative")
    assert result.differences[:3] == ((0, 0, 0, 3), (0, 0, 0, 3), (26, 15, -121, 0))
    assert compare(tuple(r[0] for r in rows), rows, rows, fields=4).matches == ()


def test_missing_partition_in_one_reader_refused_even_after_first_match():
    rows = (
        report("published", (150, 19, 9966, 10205)),
        report("partition-a/alternative", (150, 19, 9966, 10202)),
        report("partition-b/alternative", (150, 19, 9966, 10202)),
    )
    with pytest.raises(ValidationError):
        compare(tuple(r[0] for r in rows), rows, rows[:-1], fields=3)


def test_same_subject_excluded_and_missing_values_not_combined():
    def position(occurrence, subject, values):
        return occurrence, subject, tuple("missing" if v is None else str(v) for v in values), values

    rows = (
        position("target", "26544", (150, 19, 9966, 10205)),
        position("same-subject", "26544", (150, 19, 9966, 10205)),
        position("alternative", "26346", (150, 19, 9966, 10202)),
        position("partial-a", "a", (150, 19, None, 10205)),
        position("partial-b", "b", (None, None, 9966, 10205)),
        position("named-negative", "c", (124, 4, 10087, 10205)),
    )
    result = compare_positions(tuple(r[:2] for r in rows), rows, rows, fields=3)
    assert [r.hit for r in result] == [False, True, False, False, False]
    assert [r.missing for r in result] == [False, False, True, True, False]


def test_frozen_two_partition_frame_refuses_omissions(tmp_path):
    import hashlib
    import json

    from bettong import reports
    from bettong.canonical import canonical_json_bytes
    from bettong.errors import BettongError
    from bettong.ledger import Actor, Ledger
    from bettong.store import Store

    def sha(data):
        return hashlib.sha256(data).hexdigest()

    def source_row(name, subject, locator, values):
        return [name, subject, locator, list(map(str, values)), values]

    a = [
        source_row("published", "26544", "a:1", [150, 19, 9966, 10205]),
        source_row("alternative-a", "26346", "a:2", [150, 19, 9966, 10202]),
    ]
    b = [source_row("alternative-b", "other", "b:1", [150, 19, 9966, 10202]), source_row("named", "26544", "b:2", [124, 4, 10087, 10205])]
    sources = tuple(json.dumps(part, separators=(",", ":")).encode() for part in (a, b))
    primary = (
        b"import json\nfrom pathlib import Path\n"
        b"rows=[]\nfor p in sorted(Path('.').glob('*.raw')): rows.extend(json.loads(p.read_bytes()))\n"
        b"print(json.dumps(rows))\n"
    )
    secondary = (
        b"import json\nfrom pathlib import Path\n"
        b"parts=[json.loads(Path(str(i)+'.raw').read_text()) for i in range(2)]\n"
        b"print(json.dumps([row for part in parts for row in part]))\n"
    )
    omit = b"import json\nfrom pathlib import Path\nprint(json.dumps(json.loads(Path('0.raw').read_text())))\n"
    omit2 = omit + b"# distinct omitted reader\n"
    actor = Actor("operator", "synthetic-operator", "synthetic-session")

    def declaration(readers):
        return canonical_json_bytes(
            {
                "schema": "bettong.reports/1",
                "investigation": "partition-control",
                "edition": "synthetic",
                "sources": [[name, sha(data), len(data)] for name, data in zip(("A", "B"), sources, strict=True)],
                "readers": [sha(r) for r in readers],
                "frame": [[r[0], r[1], r[2], [[1, 0, 1]] * 4] for r in a + b],
                "names": ["temperature", "wind", "station-pressure", "sea-pressure"],
                "units": ["tenth"] * 4,
                "fields": 3,
            }
        )

    readers = (primary, secondary)
    contract = declaration(readers)
    pin = sha(contract)  # fixed before freeze and any comparison outcome
    with Store(tmp_path / "complete") as store:
        ledger = Ledger(tmp_path / "complete.jsonl")
        head = reports.freeze(store, ledger, actor, contract, pin, sources)
        reports.commit(store, ledger, actor, head, readers)
        candidate_pin = ledger.events()[2]["outputs"]["candidate"]
        result = json.loads((store.root / "assets" / (candidate_pin + ".json")).read_bytes())
        assert result["matches"] == ["alternative-a", "alternative-b"]
        assert result["differences"][:2] == [[0, 0, 0, 3], [0, 0, 0, 3]]
        assert result["scope"] == "declared_frame_only"

    with Store(tmp_path / "missing") as store:
        ledger = Ledger(tmp_path / "missing.jsonl")
        with pytest.raises(BettongError):
            reports.freeze(store, ledger, actor, contract, pin, sources[:1])
        changed = json.loads(contract)
        changed["sources"].pop()
        changed["frame"] = changed["frame"][:2]
        with pytest.raises(BettongError):
            reports.freeze(store, ledger, actor, canonical_json_bytes(changed), pin, sources[:1])

    # Both separately pinned readers can omit B, but cannot satisfy the frozen frame.
    lying_readers = (omit, omit2)
    declared = declaration(lying_readers)
    with Store(tmp_path / "omitted-rows") as store:
        ledger = Ledger(tmp_path / "omitted-rows.jsonl")
        head = reports.freeze(store, ledger, actor, declared, sha(declared), sources)
        with pytest.raises(BettongError):
            reports.commit(store, ledger, actor, head, lying_readers)
