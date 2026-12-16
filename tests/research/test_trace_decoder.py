import hashlib

from research.wind_trace import decoder


def test_digest_mismatch_is_reported_without_decoder(tmp_path):
    source = tmp_path / "input.bufr"
    source.write_bytes(b"BUFR")
    result = decoder.decode(tmp_path, [{"path": str(source), "sha": "0" * 64}], workers=1)
    assert result["files"][0]["status"] == "unavailable"
    assert "digest mismatch" in result["files"][0]["reason"]


def test_missing_noaa_reader_is_reported(tmp_path):
    source = tmp_path / "input.bufr"
    source.write_bytes(b"BUFR")
    result = decoder.decode(tmp_path, [{"path": str(source), "sha": hashlib.sha256(source.read_bytes()).hexdigest()}], workers=1)
    assert result["files"][0]["status"] == "unavailable"
    assert "NCEPLIBS" in result["files"][0]["reason"]


def test_cached_output_requires_verified_receipt(tmp_path, monkeypatch):
    import gzip
    import json
    from types import SimpleNamespace

    source = tmp_path / "input.bufr"
    source.write_bytes(b"BUFR")
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    executable = tmp_path / "tools/ncep/bin/python"
    executable.parent.mkdir(parents=True)
    executable.write_text("placeholder")
    calls = []

    def fake_process(command, **kwargs):
        calls.append(command)
        with gzip.open(command[-1], "wt") as output:
            output.write(
                json.dumps(
                    dict(
                        satellite="G19",
                        band=14,
                        lat=10.1,
                        lon=-20.2,
                        pressure=500.0,
                        speed=7.0,
                        direction=90.0,
                        time=123456.0,
                        message=1,
                        subset=1,
                        report_type="NC005030",
                    )
                )
                + "\n"
            )
        return SimpleNamespace(returncode=0, stdout='{"messages":1,"rows":1}\n', stderr="")

    monkeypatch.setattr(decoder.subprocess, "run", fake_process)
    job = {"path": str(source), "sha": sha}
    assert decoder.decode(tmp_path, [job], workers=1)["files"][0]["status"] == "decoded"
    assert decoder.decode(tmp_path, [job], workers=1)["files"][0]["status"] == "cached"
    result = tmp_path / "decoded" / (sha + ".parquet")
    result.write_bytes(b"corrupted")
    assert decoder.decode(tmp_path, [job], workers=1)["files"][0]["status"] == "decoded"
    assert len(calls) == 2

    (tmp_path / "secondary").mkdir()
    secondary = tmp_path / "secondary" / (sha + ".json")
    secondary.write_text("previous agreement")
    monkeypatch.setattr(decoder.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1, stderr="worker failed"))
    assert decoder.decode(tmp_path, [dict(job, stream="satwhr")], 1)["files"][0]["status"] == "unavailable"
    assert not result.with_suffix(".json").exists() and not secondary.exists()
