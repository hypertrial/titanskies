"""Synthetic tests of bounded decoded census materialization."""

import duckdb
import pytest
from test_bettong_target_audit import audit, database


@pytest.mark.parametrize("fault", [None, "duplicate", "projection"])
def test_materialized_classification_matches_original(tmp_path, fault):
    source = tmp_path / "census.psv"
    with database() as seed:
        if fault == "duplicate":
            seed.execute("insert into raw select * from raw where row_no='2'")
        seed.execute(f"copy raw to '{source}' (delimiter '|', header true)")
    outcomes = []
    materialized = []
    for cached in (False, True):
        with database() as db, source.open("rb") as stream:
            if fault == "projection":
                db.execute("delete from expected")
            db.execute("drop table raw")
            db.read_csv(audit._descriptor(stream), delimiter="|", quotechar="", header=True, all_varchar=True, parallel=False).create_view(
                "raw"
            )

            def cache():
                materialized.append(True)
                audit._materialize_raw(db, tmp_path / "raw.parquet")

            try:
                outcomes.append(audit.classify(db, materialize=cache if cached else None))
            except ValueError:
                outcomes.append("refused")
    assert outcomes[0] == outcomes[1]
    assert (outcomes[0] == "refused") == (fault is not None)
    assert bool(materialized) == (fault != "duplicate")


def test_oversized_cache_refused_without_replacing_view(tmp_path):
    with duckdb.connect() as db:
        db.execute("create view raw as select 'value'::varchar x")
        with pytest.raises(ValueError):
            audit._materialize_raw(db, tmp_path / "raw.parquet", limit=1)
        assert db.execute("select * from raw").fetchall() == [("value",)]


@pytest.mark.parametrize("value", [1, None, "yes"])
def test_materialize_option_requires_boolean(value, tmp_path):
    with pytest.raises(ValueError):
        audit.audit(tmp_path, tmp_path, tmp_path, tmp_path, materialize=value)
