import pytest
from research.station.sigma_brazil import classify
from research.station.sigma_stream import decode, tables, walk


def test_nested_delayed_replication():
    seq = {307096: [102000, 31000, 300001, 12, 13], 300001: [101002, 44]}
    assert list(walk([307096], seq, lambda c: 1 if c == 31000 else c)) == [(44, 44), (44, 44), (12, 12), (13, 13)]
    assert list(walk([307096], seq, lambda c: 0)) == [(13, 0)]
    for bad in ([101000, 12], [102001, 12], [201002]):
        with pytest.raises(ValueError):
            list(walk(bad, seq, int))


def test_reject_bad_table_or_envelope(tmp_path):
    for name in ("element.table", "sequence.def"):
        (tmp_path / name).write_bytes(b"bad")
    with pytest.raises(ValueError, match="digest"):
        tables(tmp_path, 38)
    with pytest.raises(ValueError, match="framing"):
        decode(bytes(60), {})


def test_quartet_competitors():
    x = (27315, 1, 2, 10000)
    y = (27316, 2, 3, 10000)
    obs = (0, 100, 2000, 1000000)
    opts = {81812: {x}, 86820: {y}, 86971: {y}}
    assert classify(obs, opts) == "81812"
    assert classify((*obs[:3], 999900), opts) == "other"
    opts[86820] = {x}
    assert classify(obs, opts) == "81812+86820"
    opts[86820].add(y)
    assert classify(obs, opts) == "missing_or_conflicting_input"
