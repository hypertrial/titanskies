"""Variable replication, missing slots and duplicate publications."""

from research.station.sigma_compare import observation, projections
from research.station.sigma_world import START, split


def test_variable_width():
    rows = [[1, "a", None, [[10]]], [2, "a", 9, [[20], [21]]], [3, "a", 9, [[30], [31]]], [4, "a", None, [[40]]]]
    assert [(p[3], p[4], p[5]) for p in projections(rows)] == [(0, 0, [10]), (1, 0, [20]), (1, 1, [21]), (2, 0, [30])]
    rows[1][0] = 0
    assert list(projections(rows))[2][5] == [21]


def test_framing():
    f = b"BUFR\x00\x00\x0c\x047777"
    b = START + b"011 \r\r\nISND11 UMRR 161900\r\r\n" + f + f
    a = list(split(b))
    assert len(a) == 2
    for offset, header, frame, status in a:
        assert not status and header == "ISND11 UMRR 161900"
        assert b[offset : offset + 12] == frame == f
    assert list(split(b[:-1]))[-1][3] == "bad_frame"


def test_publication_keys():
    row = (("FR", 1, 1), "wind_speed", 100, None, None)
    assert observation([row, row])[0] == "ambiguous"
    assert observation([row, (("FR", 1, 2), "wind_direction", 5000, None, None)])[0] == "ambiguous"
    assert observation([row, (row[0], "wind_direction", 5000, None, "3")])[2] == (None, 100, None, None)


def test_container(tmp_path):
    import pytest
    from research.station.sigma_collect import validate

    path = tmp_path / "is.bufr"
    valid = START + b"011 \r\r\nISND11 UMRR 161900\r\r\nBUFR\x00\x00\x0c\x047777"
    for b in (b"", b"<html>Moved</html>", valid[:-1]):
        path.write_bytes(b)
        with pytest.raises(ValueError):
            validate(path)
    path.write_bytes(valid)
    validate(path)


def test_binary_markers_are_not_envelopes():
    header = START + b"ISND11 UMRR 161900\r\r\n"
    body = b"abc" + START + b"BUFR" + b"7777"
    frame = b"BUFR" + (12 + len(body)).to_bytes(3, "big") + b"\x04" + body + b"7777"
    rows = list(split((header + frame) * 2))
    assert [(offset, data, status) for offset, _, data, status in rows] == [
        (len(header), frame, ""),
        (2 * len(header) + len(frame), frame, ""),
    ]


def test_replay_rejects_truncated_cache(tmp_path):
    import pytest
    from research.station.sigma_world import run

    source = tmp_path / "inputs"
    source.mkdir()
    (source / "test.bufr").write_bytes(START + b"no frame")
    out = tmp_path / "cache"
    run(source, out)
    run(source, out)
    next(out.glob("*.jsonl")).write_bytes(b"")
    with pytest.raises(ValueError, match="cache digest"):
        run(source, out)


def test_missing_release_month_is_not_a_publication_absence(tmp_path):
    import duckdb
    import pytest
    from research.station.sigma_compare import published

    folder = tmp_path / "part21/m=202612"
    folder.mkdir(parents=True)
    for stamp in (None, "202611302300"):
        if stamp:
            with duckdb.connect() as db:
                db.execute("copy (select ? as stamp) to ? (format parquet)", [stamp, str(folder / "wrong.parquet")])
        with pytest.raises(ValueError, match="missing release data"):
            published(tmp_path, "21", {"202612010000"})
