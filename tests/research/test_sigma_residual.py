"""Synthetic controls for the fixed 86971 replay, with no live observations."""

import subprocess

import duckdb
import pytest
from research.station.sigma_residual import certify, controls, prepare


def fixture(db, duplicate=False, revised=False, shared_sequence=False):
    db.execute("""create table raw(stamp varchar,sid int,cycle varchar,seq varchar,num int,bbb varchar,
               t int,w int,wd int,p int,org varchar default 'SBBR',bu varchar default 'ISAI01')""")
    rows = []
    panel = []
    for hour in range(2):
        stamp = f"202612010{hour}00"
        panel.append((stamp, "other", 0, 100, 2000, 1000000, 27316, 5, 6, 10000, (27318, 3, 5, 10000), (27319, 3, 5, 10000)))
        rows.extend(
            [
                (stamp, 81812, stamp, "A", 5, "-", 27317 if revised else 27318, 3, 5, 10000),
                (stamp, 86820, stamp, "A", 6, "-", 27319, 3, 5, 10000),
                (stamp, 1, stamp, "A", 1, "-", 27315 + hour, 1, 2, 10000),
                (stamp, -1, stamp, "B", 2, "CCC", -1, -1, -1, -1),
                (stamp, 2, stamp, "B", 3, "CCC", 27315, 1, -1, 10000),
                (stamp, 86971, stamp, "B", 4, "CCC", 27316, 5, 6, 10000),
            ]
        )
    if shared_sequence:
        rows = [(stamp, sid, cycle, "B", *rest) for stamp, sid, cycle, _, *rest in rows]
    if duplicate:
        rows.append(rows[2])
    db.executemany("insert into raw(stamp,sid,cycle,seq,num,bbb,t,w,wd,p) values(?,?,?,?,?,?,?,?,?,?)", rows)
    prepare(db, panel)


def test_same_time_controls_and_kernel(tmp_path):
    with duckdb.connect() as db:
        fixture(db)
        result = db.execute("select * from evidence order by stamp")
        fields = [c[0] for c in result.description]
        rows = [dict(zip(fields, r, strict=True)) for r in result.fetchall()]
        assert rows[0]["last_stamp"] is None
        assert rows[1]["last_stamp"] == rows[0]["stamp"]
        assert rows[1]["last_id"] == 1
        assert controls(db)[2] == (0, 2, 1, 1, 1)
    output = tmp_path / "Test.lean"
    summary = certify(rows, output)
    assert summary["kind_4"] == summary["kind_3"] == summary["direction_matches"] == 1
    assert summary["positional_3"] == 1 and summary["same_group_4"] == 0
    subprocess.run(["lake", "env", "lean", str(output)], cwd="lean", check=True)
    rows[0]["w"] += 1
    bad = tmp_path / "Mutated.lean"
    certify(rows, bad)
    assert subprocess.run(["lake", "env", "lean", str(bad)], cwd="lean", capture_output=True).returncode != 0


def test_reject_duplicate_observation():
    with duckdb.connect() as db, pytest.raises(ValueError, match="ambiguous or unexpected complete match"):
        fixture(db, duplicate=True)


def test_reject_revised_fixed_donor():
    with duckdb.connect() as db, pytest.raises(ValueError, match="fixed donor mismatch"):
        fixture(db, revised=True)


def test_correction_suffix_separates_reused_sequence(tmp_path):
    with duckdb.connect() as db:
        fixture(db, shared_sequence=True)
        result = db.execute("select * from evidence order by stamp")
        fields = [c[0] for c in result.description]
        rows = [dict(zip(fields, r, strict=True)) for r in result.fetchall()]
    assert [(r["i"], r["target"]) for r in rows] == [(1, 3), (2, 3)]
    counts = certify(rows, tmp_path / "Suffix.lean")
    assert counts["same_group_4"] == 0
    assert counts["different_suffix_across_groups"] == counts["positional_3"] == 1
