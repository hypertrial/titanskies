"""Small exhaustive and adversarial checks for retrospective reconstructions."""

from itertools import combinations, product

import pytest
from research.station import falsify_policy as policy
from research.station import falsify_reconstruct as rr
from research.station import falsify_recovery as recovery
from research.station.falsify_scope import components, possible


def test_exhaustive_subsequence():
    for n in range(5):
        for ids in product(range(3), repeat=n):
            subseqs = {c for k in range(n + 1) for c in combinations(ids, k)}
            for projected in product((-1, 1, 2), repeat=3):
                assert rr.embeds(projected, ids) == (tuple(x for x in projected if x > 0) in subseqs)


def test_same_time_held_out_and_ties_preserved():
    groups = {("a", "-"): (1, 3), ("b", "-"): (1, 2, 3), ("c", "-"): (1, 3, 4), ("d", "CCC"): (1, 3), ("e", "-"): (1, 2, 3)}
    choices = rr.templates(groups, "a", "-", [1, 3])
    assert len(rr.shortest(choices)) == 2
    assert choices[(1, 2, 3)] == ["b", "e"]
    assert rr.templates(groups, "a", "-", [-1]) == {}


def test_ambiguous_gdas_and_missing_donor():
    record = dict(sid=2, cycle="x", seq=3, num=1, quartet=[1, 2, 3, 4])
    assert not rr.unique([record, dict(record, num=2)])
    assert not rr.unique([record, dict(record, sid=1, num=2, seq=4)])
    assert not rr.unique([])
    result = list(rr.forecast([1, 2, 3], [record]))
    assert result[0]["values"] is None and result[1]["values"] == [1, 2, 3, 4]


def test_masks_exhaust_all_precedence_rules():
    a, b = [0, None, 4, 7], [1, 2, None, 9]
    assert {tuple(policy.combine(a, b, m)) for m in range(16)} == set(product((0, 1), (2,), (4,), (7, 9)))
    assert policy.preference(a, b, [0, 2, 4, 9]) == "A--B"
    assert policy.preference(a, b, [None, None, 4, 8]) == "---X"
    with pytest.raises(ValueError):
        policy.combine(a, b, 16)


def test_pair_requires_one_original_and_one_correction():
    a = dict(header="ISAI01 SBBR 190500", bad_target=False, bad_donor=False, mixed=False)
    b = dict(a, header=a["header"] + " CCD")

    def pair(*frames):
        return policy.pair(dict(stamp="202612190500", frames=frames))[0]

    assert pair(b, a) == "pair"
    assert pair(a, b, b) == "other_count"
    assert pair(a, dict(b, header="ISAI02 SBBR 190500 CCD")) == "other_header"
    assert pair(a, dict(b, mixed=True)) == "ambiguous_address"
    assert pair(a, dict(b, header="ISAI01 SBBR 190500 RRA")) == "other_header"


def test_latency_proxy_requires_unique_clock():
    r = dict(sid=1, cycle="x", seq=1, num=1, ry=2026, rm=12, rd=20, hr=0, mi=5)
    assert policy.latency([r], 1, "202612192300") == 65
    assert policy.latency([r], 2, "202612192300") is None
    assert policy.latency([r, dict(r, sid=2, num=2, mi=6)], 1, "202612192300") is None
    grid = policy.thresholds([dict(delay=95, preference="A--A"), dict(delay=95, preference="B--B")])
    assert all(x["matches"] == 1 for x in grid)


def test_recovery_keeps_order_and_width_failures_separate():
    t = "202612161300"
    v = [27315, 10, 90, 10000]
    rows = [[sid, t, 9, [v, v]] for sid in (1, 2, 86971)]
    locked = dict(roster=[1, 2, 86971], predictions=[dict(sid=86971, position=3, origin=2, donor=2, values=[0, 1000, 90000, 1000000])])
    assert recovery.compare(rows, t, locked)["status"] == "exact"
    rows[0][3] = [v]
    result = recovery.compare(rows, t, locked)
    assert result["checks"]["roster"] and not result["checks"]["widths"]
    assert not result["checks"]["primary"] and result["status"] == "different"
    assert recovery.compare(rows + [rows[-1]], t, locked)["status"] == "ambiguous_or_absent_target"


def test_identity_component_filter_is_only_necessary():
    cols = [{86, 1}, {971, 695}, {2026}, {12}, {16}, {13}, {0}]
    assert possible(cols, components(86971, "202612161300"))
    assert not possible(cols, components(86971, "202612161500"))
    cols[1] = set()
    assert not possible(cols, components(86971, "202612161300"))


def test_gdas_framing_keeps_offsets_and_rejects_truncation():
    from research.station.falsify_gdas import subsets

    def msg(length=3, compressed=0):
        s1 = b"\x00\x00\x12" + b"\x00" * 6 + b"\x65" + b"\x00" * 8
        s3 = b"\x00\x00\x09\x00\x00\x01" + bytes([compressed]) + b"\xf3\x33"
        s4 = b"\x00\x00\x07\x00" + length.to_bytes(2, "big") + b"a"
        return b"BUFR" + (12 + len(s1 + s3 + s4)).to_bytes(3, "big") + b"\x03" + s1 + s3 + s4 + b"7777"

    assert list(subsets(b"ab" + msg())) == [(2, 39, b"\x00\x03a")]
    for invalid in [msg(4), msg(1), msg()[:-1], msg(compressed=64)]:
        with pytest.raises(ValueError):
            list(subsets(invalid))


def test_unreceipted_container_is_never_opened(tmp_path, monkeypatch):
    from research.station import falsify_recovery as module

    monkeypatch.setattr(module, "definitions", lambda *_: (None, None, module.TABLES))
    monkeypatch.setattr(module, "frozen_manifest", lambda _: {})
    import json

    challenge = tmp_path / "predictions"
    challenge.write_text(json.dumps([dict(stamp=t, challenge=True, options=[dict(selected=True)]) for t in rr.GAPS]))
    monkeypatch.setattr(module, "PIN", module.digest(challenge))
    (tmp_path / ".sigma-collect.json").write_text('{"files":{}}')
    (tmp_path / "2026121614.bufr").write_bytes(b"unfinished")
    result = module.run(challenge, tmp_path, tmp_path, tmp_path, tmp_path / "out")
    assert result["202612161300"]["windows"]["2026121614.bufr"] is None


def test_shared_priority_can_require_fill_even_when_whole_version_fails():
    from research.station.falsify_shared import shared

    a = [1, 2, 3, 4]
    b = [4, 5, 6, 7]
    empty = [None] * 4
    first = dict(original=a, correction=b, observed=a)
    fill = dict(original=empty, correction=b, observed=b)
    assert shared([first, fill]) == (False, False, True, False)
    assert shared([first, dict(first, observed=b)]) == (False, False, False, False)
    assert shared([dict(first, observed=[1, None, None, None])]) == (True, False, True, False)


def test_transfer_keeps_secondary_slots_separate_from_primary_donors():
    from research.station.falsify_transfer import address

    assert address((1, 2, 86971)) == (3, 2, 2, 1)
    assert address((1, 2, 3, 86971)) == (4, 2, 2, 2)
    assert address((86971, 2, 86971)) is None
    assert address((1, 2, 3)) is None


def test_transfer_calibration_cannot_use_own_order_or_another_suffix():
    from research.station.falsify_transfer import calibration

    groups = {("a", "CCC"): (1, 2, 86971), ("b", "CCC"): (1, 3, 86971), ("c", "-"): (1, 2, 86971)}
    projection = [dict(sid=s, cycle="x", seq=1, num=i) for i, s in enumerate((1, 86971))]
    gd = {("a", "CCC"): projection, ("c", "-"): projection}
    assert calibration(groups, gd) == {"CCC/different_address": 1, "CCC/no_unique_projection": 1, "-/abstain": 1}


def test_parse_only_the_bytes_that_passed_the_pin(tmp_path, monkeypatch):
    from research.station.falsify_proof import checked

    path = tmp_path / "input.json"
    path.write_bytes(b"[1]")
    pin = recovery.digest(path)
    original = type(path).read_bytes

    def replace_after_read(p):
        data = original(p)
        p.write_bytes(b"[2]")
        return data

    monkeypatch.setattr(type(path), "read_bytes", replace_after_read)
    assert checked(path, pin) == [1]
    with pytest.raises(ValueError, match="evidence digest"):
        checked(path, pin)
