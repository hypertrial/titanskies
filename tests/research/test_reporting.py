from research.reporting import report


class DB:
    def execute(self, sql, params):
        self.sql = sql
        assert params == ["example"]
        return self

    def fetchmany(self, size):
        if getattr(self, "done", False):
            return []
        self.done = True
        return [("G19", "FDCC", "2025-05-21", "power", "minimum", "contradictory", 0, 4, 1, "<unsafe>", "hash", "url", False, True, True)]

    def fetchall(self):
        return [(1,)]


def test_report_escapes_data_and_writes_csv(tmp_path):
    result = report(DB(), "example", tmp_path)
    assert result["observations"] == 1
    assert result["statuses"] == {"contradictory": 1}
    assert "<unsafe>" not in (tmp_path / "index.html").read_text()
    assert "<unsafe>" in (tmp_path / "checks.csv").read_text()


def test_report_real_warehouse_excludes_discovery_and_exports_daily(tmp_path):
    import duckdb

    db = duckdb.connect()
    db.execute("""create table observations(study varchar,id varchar,satellite varchar,product varchar,start_utc timestamptz,
               sha256 varchar,url varchar,discovery boolean,operational boolean,latest boolean)""")
    db.execute("""create table checks(id varchar,quantity varchar,stat varchar,status varchar,reported double,
               calculated double,"count" bigint,detail varchar)""")
    db.execute("create table pixels(id varchar,lat double,lon double,power double,mask int,dqf int)")
    db.execute("""insert into observations values
       ('may-2025','a','G19','ABI-L2-FDCC','2025-05-21T17:56Z','a','https://example.invalid',false,true,true),
       ('may-2025','b','G19','ABI-L2-FDCC','2025-05-21T18:01Z','b','https://example.invalid',true,true,true)""")
    db.execute("""insert into checks values ('a','power','minimum','contradictory',0,21,4,'x'),
               ('b','power','minimum','consistent',4,4,1,'y')""")
    db.execute("insert into pixels values ('a',40,-90,21,10,0)")
    result = report(db, "may-2025", tmp_path)
    assert result["primary_checks"] == 1 and result["discovery_checks"] == 1
    assert result["statuses"] == {"contradictory": 1}
    assert (tmp_path / "daily-verification.parquet").exists()
    assert (tmp_path / "pixel-centres.svg").exists()
    assert len((tmp_path / "checks.csv").read_text().splitlines()) == 3


def test_large_study_aggregates_all_and_has_bounded_detail_pages(tmp_path):
    import duckdb

    db = duckdb.connect()
    db.execute("""create table observations(study varchar,id varchar,satellite varchar,product varchar,start_utc timestamptz,
               sha256 varchar,url varchar,discovery boolean,operational boolean,latest boolean)""")
    db.execute("""create table checks(id varchar,quantity varchar,stat varchar,status varchar,reported double,
               calculated double,"count" bigint,detail varchar)""")
    db.execute("create table pixels(id varchar,lat double,lon double,power double,mask int,dqf int)")
    db.execute("""insert into observations select 'fire-history',i::varchar,'G19','ABI-L2-FDCC',
        '2026-01-01T00:00:00Z'::timestamptz + i * interval '5 minutes', 'hash','url',false,true,true
        from range(10005) t(i)""")
    db.execute("""insert into checks select i::varchar,'power','minimum',
        case when i<10000 then 'consistent' else 'contradictory' end,0,case when i<10000 then 0 else 10 end,1,
        case when i=10001 then '<script>alert(1)</script>' else 'ok' end from range(10005) t(i)""")
    result = report(db, "fire-history", tmp_path)
    assert result["checks"] == 10005
    assert result["statuses"] == {"consistent": 10000, "contradictory": 5}
    assert (tmp_path / "detail-00006.html").exists()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in (tmp_path / "detail-00006.html").read_text()
    assert "detail-00007.html" not in (tmp_path / "detail-00006.html").read_text()
    assert "10,005 comparable scan minima" in (tmp_path / "index.html").read_text()
