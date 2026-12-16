from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import netCDF4
import numpy as np
import pytest
import requests
from research.rainfall import compute, ground, primary, science, secondary, store


class Response:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def iter_content(self, size):
        yield self.data


class Server:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def archive(tmp_path, monkeypatch):
    monkeypatch.setattr(store.storage, "safe", lambda *args: True)
    root = tmp_path / "rainfall-1"
    store.init(root)
    return root


def test_acquisition_interrupted_then_resume(archive, monkeypatch):
    server = Server(requests.ConnectionError("disconnected"), Response(b"complete"))
    monkeypatch.setattr(store.LOCAL, "http", server, raising=False)
    monkeypatch.setattr(store.time, "sleep", lambda _: None)
    url = "https://noaa-goes18.s3.amazonaws.com/test.nc"
    path = store.fetch(archive, url, 20, "legacy", expected=8)
    assert path.read_bytes() == b"complete"
    assert server.calls == 2
    assert store.fetch(archive, url, 20, "legacy") == path
    assert server.calls == 2
    with store.db(archive) as con:
        rows = con.execute("select bytes,finished from transfers order by id").fetchall()
    assert [(x["bytes"], x["finished"]) for x in rows] == [(20, 0), (8, 1)]


def test_released_file_must_refetch_identical_bytes(archive, monkeypatch):
    server = Server(Response(b"first"), Response(b"other"))
    monkeypatch.setattr(store.LOCAL, "http", server, raising=False)
    url = "https://noaa-goes18.s3.amazonaws.com/test.nc"
    path = store.fetch(archive, url, 10, "legacy")
    with pytest.raises(OSError, match="completed independent"):
        store.release(archive, path)
    with store.db(archive) as c:
        c.execute("""insert into results select url, 'test', sha, '{"agreement":true}', 'test' from assets""")
    store.release(archive, path)
    assert not path.exists()
    with pytest.raises(OSError, match="Content changed"):
        store.fetch(archive, url, 10, "legacy")
    assert not path.exists()


def test_protected_file_is_not_evicted(archive, monkeypatch):
    monkeypatch.setattr(store.LOCAL, "http", Server(Response(b"abc")), raising=False)
    path = store.fetch(archive, "https://noaa-goes18.s3.amazonaws.com/test.nc", 10, "legacy", protect=True)
    store.release(archive, path)
    assert path.read_bytes() == b"abc"
    path.write_bytes(b"changed")
    with pytest.raises(OSError, match="checksum"):
        store.fetch(archive, "https://noaa-goes18.s3.amazonaws.com/test.nc", 10, "legacy")


def test_checkpoint_detects_corruption_and_continues(tmp_path):
    path = tmp_path / "checkpoint"
    compute.pack(path, {"value": 42})
    assert compute.unpack(path) == {"value": 42}
    data = bytearray(path.read_bytes())
    data[-1] ^= 1
    path.write_bytes(data)
    with pytest.raises(ValueError, match="Damaged"):
        compute.unpack(path)
    compute.pack(path, {"value": 43})
    assert compute.unpack(path) == {"value": 43}


def test_enterprise_quality_attributes_and_independent_decode(tmp_path):
    path = tmp_path / "enterprise.nc"
    with netCDF4.Dataset(path, "w") as f:
        f.createDimension("y", 2)
        f.createDimension("x", 2)
        rain = f.createVariable("RRQPE", "i2", ("y", "x"), fill_value=-999)
        rain.valid_range = np.array([0, 1000], dtype=np.int16)
        rain.scale_factor = np.float32(0.1)
        rain.set_auto_maskandscale(False)
        rain[:] = [[0, 10], [20, -999]]
        quality = f.createVariable("DQF", "i1", ("y", "x"), fill_value=-1)
        quality[:] = [[0, 0], [1, -1]]
        info = f.createVariable("quality_information", "i4")
        info.total_number_retrievals = 3
        info.percentage_optimal_retrievals = np.float32(2 / 3)
        info.percentage_bad_retrievals = np.float32(1 / 3)
    a, b = primary.read(path, "enterprise"), secondary.read(path, "enterprise")
    result = science.compare(a, b, "enterprise")
    assert result["agreement"]
    assert sum(a["hist"]) == 2
    assert a["scalars"]["quality_information.total_number_retrievals"] == 3


def test_ground_common_mask_excludes_missing_radar_quality(tmp_path, monkeypatch):
    when = datetime(2025, 5, 21, 18, tzinfo=UTC)
    fake = tmp_path / "x"
    monkeypatch.setattr(ground.store, "fetch", lambda *a, **k: fake)
    monkeypatch.setattr(ground.study, "scene", lambda root, product, sat, at: at)

    def dataset(at):
        start = at - timedelta(minutes=5)
        end = at + timedelta(minutes=5)
        return SimpleNamespace(
            __enter__=lambda: None,
            __exit__=lambda *a: None,
            time_coverage_start=start.isoformat(),
            time_coverage_end=end.isoformat(),
        )

    class Dataset:
        def __init__(self, at):
            self.at = at

        def __enter__(self):
            return dataset(self.at)

        def __exit__(self, *a):
            pass

    monkeypatch.setattr(ground.netCDF4, "Dataset", Dataset)
    monkeypatch.setattr(ground, "_satellite", lambda path, lat, lon: np.full(len(lat), 2.0))
    monkeypatch.setattr(ground, "_grid", lambda *a, **k: (np.arange(144), np.arange(144), np.ones(144)))
    calls = {"n": 0}

    def sample(*args):
        calls["n"] += 1
        values = np.ones(144)
        if calls["n"] % 2 == 0 and calls["n"] <= 12:
            values[0] = np.nan
        return values

    monkeypatch.setattr(ground, "_sample_grid", sample)
    monkeypatch.setattr(ground, "_gauge", lambda *a: {"status": "unavailable"})
    result = ground._evaluate(tmp_path, {"time": when.isoformat(), "region": "gulf_coast"})
    assert result["comparisons"]["1"]["radar"]["valid_points"] == 143
    assert result["comparisons"]["1"]["legacy"]["valid_points"] == 143


@pytest.mark.parametrize("bad", [b"<broken", b"<ListBucketResult><IsTruncated>true</IsTruncated></ListBucketResult>"])
def test_catalog_retry_discards_bad_response(archive, monkeypatch, bad):
    from research.rainfall import study

    good = b"<ListBucketResult><IsTruncated>false</IsTruncated><Prefix>ABI-L2-RRQPEF/2025/001/</Prefix></ListBucketResult>"
    server = Server(Response(bad), Response(good))
    monkeypatch.setattr(store.LOCAL, "http", server, raising=False)
    job = ("legacy", "G18", datetime(2025, 1, 1, tzinfo=UTC))
    study.catalog(archive, job)
    study.catalog(archive, job)
    with store.db(archive) as c:
        assert c.execute("select count(*) from catalogs").fetchone()[0] == 1
        assert not c.execute("select * from issues").fetchall()
        assert c.execute("select sum(bytes) from transfers").fetchone()[0] == len(bad) + len(good)
    assert server.calls == 2


def test_stale_selection_stops_before_inventory(archive, monkeypatch):
    from research.rainfall import __main__, pipeline, study

    store.seal(archive / "expansion.json", dict(policy="older"))
    monkeypatch.setattr(study, "freeze", lambda *_: pytest.fail("unexpected mutation"))
    assert pipeline.status(archive)["stale_selection"]
    with pytest.raises(ValueError, match="different policy"):
        __main__.execute(archive, "resume", 1)
