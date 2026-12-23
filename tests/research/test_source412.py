import subprocess
from itertools import product
from pathlib import Path

import duckdb
import pytest
from research.source412 import compare


def test_exhaustive_small_candidates():
    lines = []
    for size in range(4):
        for pairs in product([(1, -9999), (1, 0), (1, 1), (3, 2)], repeat=size):
            for target in [0, 100, 200]:
                values = {100 * v for h, v in pairs if h == 1 and v >= 0}
                code = 0 if not values else 3 if len(values) > 1 else 1 if target in values else 2
                lines.append(" ".join(map(str, [1, target, code, *[x for pair in pairs for x in pair]])))
    lines.extend(["-1 -150 1 -1 27300", "-2 0 1 -2 0", "-3 1010100 1 -3 10101"])
    assert int(subprocess.check_output([compare.CHECKER], input="\n".join(lines) + "\n", text=True)) == len(lines)
    for line in ["", "1 0 1 1", "1 0 1 1 1", "1 0 1 1 0 1 1", "1 0 2", "1 bad 1"]:
        assert subprocess.run([compare.CHECKER], input=line, text=True).returncode


@pytest.mark.parametrize("rain", [True, False])
def test_join(tmp_path, monkeypatch, rain):
    monkeypatch.chdir(tmp_path)
    with duckdb.connect() as db:
        db.execute("""copy (select 'a' filename, '00042' sid,'202604030100' stamp,
          [1,0,3,7,1,x::int] pairs, 27315::int+x::int t, 3 w, 10100 p, 2038 d
          from range(2) r(x)) to 'weather.parquet' (format parquet)""")
        sql = (
            """select i file_no,1 row_no, 'X' station,'2026-04-03T01:00:00' utc,
        if(i=2,'00043','00042') sid,'202604030100' stamp,if(i=3,'FM12','FM94_1') report,
        null mc,null qc,0 published, """
            + ("1" if rain else "-1")
            + " tag from range(1,4) r(i)"
        )
        monkeypatch.setattr(compare, "RAIN" if rain else "OTHER", sql)
        path = Path("result.parquet")
        db.execute(f"copy ({compare.query(rain, '202604')}) to '{path}' (format parquet)")
        assert db.execute("select reports,verdict from 'result.parquet' order by file_no").fetchall() == [(2, 3), (0, 0), (2, None)]
        assert compare.certify(db, path) == 2


def test_triple_filter_and_multiplicity():
    executable = compare.CHECKER.with_name("titanskies_triples")
    q = "42 -100 200 990000"
    candidate = "43 -100 200 990000"
    batch = [f"-1 {q} {q}", f"43 {q} {q} {candidate}", f"-2 {q} {candidate} {candidate}"]
    for index in range(1, 4):
        fields = candidate.split()
        fields[index] = "0"
        batch.append(f"-1 {q} {' '.join(fields)}")
    assert int(subprocess.check_output([executable], input="\n".join(batch) + "\n", text=True)) == len(batch)
    for line in [f"43 {q} {candidate} {candidate}", f"43 {q} {q}", f"43 {q} 43 -100 200", f"-1 {q} -1 0 0 0"]:
        assert subprocess.run([executable], input=line, text=True).returncode
