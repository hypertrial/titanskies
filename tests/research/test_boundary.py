import base64
import hashlib
import json
import subprocess
from pathlib import Path

import duckdb
import pytest
from research.station.boundary_fetch import reference
from research.station.boundary_order import frames, predict
from research.station.boundary_persistence import run
from research.station.boundary_receivers import index, nano
from research.station.trace_pilot import ROSTER

BIN = Path("lean/.lake/build/bin/boundary_412")


def test_correction_is_bound_to_original_key_and_host():
    folder = "wis2/de-dwd-gts-to-wis2/data/core/I/S/N/D/01/EDZW"
    url = "https://wis2.dwd.de/gts/edzw/A_ISND01EDZW201900CCC_C_EDZW_123"
    sha = hashlib.sha512(b"abc").digest()
    notice = {
        "properties": {
            "data_id": folder + "/ISND01EDZW201900_C_EDZW_123",
            "gts": {"ttaaii": "ISND01", "cccc": "EDZW"},
            "integrity": {"method": "sha512", "value": base64.b64encode(sha).decode()},
        },
        "links": [{"href": url, "rel": "update", "length": 3}],
    }

    def read():
        return reference({"topic": "cache/a/" + folder, "notice": json.dumps(notice)})

    assert read() == (url, sha, 3)
    for bad in (url.replace("edzw/", "../"), url.replace("dwd.de", "dwd.de.invalid"), url.replace("201900", "201800")):
        notice["links"][0]["href"] = bad
        with pytest.raises(ValueError):
            read()


def test_envelope_and_framing():
    frame = b"BUFR\x00\x00\x0c\x047777"
    msg = b"ISND01 EDZW 201900 CCC\r\r\n" + frame * 2
    assert frames(msg, "ISND01EDZW201900CCC") == [frame, frame]
    for bad in (msg[:-1], msg + b"x", msg.replace(b"CCC", b"CCB")):
        with pytest.raises(ValueError):
            frames(bad, "ISND01EDZW201900CCC")


def test_order_not_sorted_and_nulls_consume_positions():
    rows = [dict(sid=i, stamp="202612230900", cells=[[i, None]] + [[i]] * 6 + [[i, None, 3, 4, 5]]) for i in [3, 1, 2]]
    result = predict(rows)
    assert [r["pred"] for r in result[:3]] == [3, None, 1]
    assert [r["pred"] for r in result[-3:]] == [3, None, 3]
    assert [r["pred"] for r in result[3:6]] == [3, 1, 2]
    with pytest.raises(ValueError):
        predict(rows + [rows[0]])
    rows[0]["stamp"] = "202612231000"
    with pytest.raises(ValueError):
        predict(rows)


def test_precision_and_duplicate_guards():
    assert nano("3.8876889") == 3887688900
    with pytest.raises(ValueError):
        nano("1.0000000001")
    with pytest.raises(ValueError):
        index([1, 1], int)


def test_join_across_months_and_duplicate_protection(tmp_path):
    folder = tmp_path / "world-order"
    folder.mkdir()
    with duckdb.connect() as db:
        db.execute(
            """copy (select '18' edition,true hit,'x' station,'202604302100' stamp,'12345' sid,12344 donor,
                     1 pt,2 pw,3 pp,4 t,5 w,6 p) to ? (format parquet)""",
            [str(folder / "cases-202605.parquet")],
        )
        dest = folder / "targets-202604.parquet"
        db.execute(
            """copy (select '21' edition,'x' station,'202604302100' stamp,'12345' sid,1 pt,2 pw,3 pp)
                   to ? (format parquet)""",
            [str(dest)],
        )
    assert run(tmp_path) == [("unchanged", 1)]
    (folder / "targets-202605.parquet").write_bytes(dest.read_bytes())
    assert run(tmp_path) == [("ambiguous later", 1)]


def test_lean_persistence_rejects_mutations(tmp_path):
    cert = tmp_path / "cert"
    original = "3 2 1 4 5 6 7 8 3 1 4 5 1 1"
    for data, valid in [
        (original, True),
        (original[:-1] + "2", False),
        (original.replace("8 3", "8 2"), False),
        (original.replace("4 5 1", "4 6 1"), False),
        ("", False),
    ]:
        cert.write_text(data + "\n")
        assert (subprocess.run([BIN, "persistence", cert], capture_output=True).returncode == 0) == valid


def test_lean_grid_and_absence(tmp_path):
    # A missing local dew point must never match a valid zero by its placeholder.
    rows = []
    for h in range(72):
        for i, sid in enumerate(ROSTER):
            native = [27315 + i, 0, 10000, 0, 27315]
            rows.append(
                [
                    h,
                    i,
                    sid,
                    *native,
                    32000000000 + i * 18000000,
                    0,
                    0,
                    32000000000,
                    1,
                    *native,
                    1,
                    1,
                    1,
                    1,
                    1,
                    (i // 2) * 10,
                    0,
                    1000000,
                    0,
                    0,
                ]
            )

    def counts():
        path = tmp_path / "panel"
        path.write_text("".join(" ".join(map(str, row)) + "\n" for row in rows))
        return json.loads(subprocess.check_output([BIN, path], text=True).strip()[1:])

    assert counts() == [936, 936, 936, 504, 432, 432, 432, 432]
    rows[2][22] = 0
    rows[0][8] += 9000000
    assert counts() == [935, 936, 936, 504, 432, 431, 431, 431]


def test_collective_non_byte_aligned_subsets():
    from research.station.boundary_belgium import HEADER, payload

    # The final six bits are padding only at the end of the collective.
    values = [(1 << 2793) + i for i in range(13)]
    records = [HEADER + (v << 6).to_bytes(350, "big") + b"7777" for v in values]
    stream = sum(v << (2794 * (12 - i) + 6) for i, v in enumerate(values))
    group = HEADER + stream.to_bytes(4541, "big") + b"7777"
    payload(group, records)
    with pytest.raises(ValueError, match="ordered bit mismatch"):
        payload(group, records[::-1])
    with pytest.raises(ValueError, match="ordered bit mismatch"):
        payload(group[:-5] + b"\x01" + group[-4:], records)
    with pytest.raises(ValueError, match="padding"):
        payload(group, [records[0][:-5] + b"\x01" + b"7777", *records[1:]])
