from itertools import product

import duckdb
import pytest
from research.station.sigma_alignment import subsequence
from research.station.sigma_effects import candidates, windows
from research.station.sigma_mixture import QUERY
from research.station.sigma_positions import validate_order


def test_order_and_anonymous_slots(tmp_path):
    assert subsequence([3, 0, 9], [3, 7, 0, 9])
    assert not subsequence([3, 9, 0], [3, 7, 0, 9])
    assert not subsequence([3, 3], [3, 7, 0, 9])
    path = str(tmp_path / "input.parquet")
    with duckdb.connect() as db:
        db.sql("select 1 as cycle, 1 as num, '-' as bbb,'002' as seq,'TEST' as org,'ISAI01' as bu from range(2)").write_parquet(path)
        with pytest.raises(ValueError, match="ambiguous"):
            validate_order(db, path)


def test_uncertain_versions():
    row = dict(station_key="('A',1,1)", stamp="202612010000", wind="match", obs="(0,0,0,None)", pred="(0,0,0,None)", own="(5,0,0,None)")
    assert len(candidates([row, row])[0]) == 1
    assert not candidates([row, dict(row, own="(7,0,0,None)")])[0]


def test_bounds_all_assignments(tmp_path):
    path = str(tmp_path / "rows.parquet")
    with duckdb.connect() as db:
        db.sql("""select 'A' station,1 file_no,i row_no,'temperature' variable,'FM94_1' report,
          'WMO-12345' native_id,'2026-12-01T0'||i||':00:00' utc,'202612010'||i||'00' stamp,
          null mc,null qc, v as value_raw from (values (1,'-2'),(2,'3'),(3,'1')) t(i,v)""").write_parquet(path)
        edits = {("A", "202612010100", 1, 1, "temperature"): (-2000, 5000), ("A", "202612010200", 1, 2, "temperature"): (3000, -3000)}
        rows = list(windows(db, [path], edits))
        assert len(rows) == 2
        options = list(product([-2000, 5000], [3000, -3000], [1000]))
        expected = [op(fn(a) for a in options) for fn in (sum, min, max) for op in (min, max)]
        for row in rows:
            assert row[3:6] == (3, 2, "conditional")
            assert list(row[-6:]) == expected


def test_mixed_fields_do_not_cross_ambiguous_donor():
    with duckdb.connect() as db:
        db.execute("""create temp table pub as select '202612190700' stamp,'A' station,1 file_no,2 row_no,* from
            (values ('temperature',23500),('wind_speed',0),('wind_direction',60000),('station_level_pressure',947800)) t(variable,v)""")
        db.execute("""create temp table raw as select '202612190700' stamp,* from
            (values (86695,'CCD',29665,9478,-1,-1),(81831,'-',29895,9854,0,60)) t(sid,bbb,t,p,w,wd)""")

        def result():
            return db.execute("select outcome from (" + QUERY + ") where h=0").fetchall()

        assert result() == [("pair_match",)]
        db.execute("insert into raw select * from raw where sid=81831")
        assert result() == [("unresolved_donor",)]
