"""Synthetic member-index and independent reader-boundary checks."""

import hashlib
import runpy
import subprocess
import sys
import time
from pathlib import Path

import pytest
from research.source412 import study_census21 as census


def digest(value):
    return hashlib.sha256(value).hexdigest()


@pytest.fixture
def members(monkeypatch):
    header = "a" * 64
    monkeypatch.setattr(census, "FILES", 2)
    monkeypatch.setattr(census, "HEADER", header)
    counts = b"rows\t2\n"
    monkeypatch.setattr(census, "COUNTS", digest(counts))
    lines = [
        "1\t.\tdir\t0\t-\t-",
        f"2\t./GHCNh_ABCDEFGHIJK_2026.psv\tfile\t31\t{header}\tLF",
        f"3\t./GHCNh_LMNOPQRSTUV_2026.psv\tfile\t47\t{header}\tLF",
    ]
    index = ("\n".join(lines) + "\n").encode()
    boundaries = b"member\t1\t31\tABCDEFGHIJK\nmember\t2\t47\tLMNOPQRSTUV\n"
    receipt = {"index_sha256": digest(index), "members": 3, "files": 2, "payload_bytes": 78, "decompressed_bytes": 10240}
    return lines, index, boundaries, counts, receipt


def test_exact_index_and_two_reader_boundaries(members):
    _, index, boundaries, counts, receipt = members
    assert census._check_members(index, receipt, boundaries + counts, boundaries + counts, counts) == digest(boundaries)


@pytest.mark.parametrize(
    "fault",
    [
        "reordered",
        "dropped",
        "repeated",
        "header",
        "index-hash",
        "counts-hash",
        "first-boundary",
        "second-boundary",
        "both-boundaries",
        "missing-lf",
        "totals",
    ],
)
def test_member_index_or_reader_disagreement_refused(members, fault):
    lines, index, boundaries, counts, receipt = members
    first = second = boundaries + counts
    if fault == "reordered":
        lines[1:] = reversed(lines[1:])
    elif fault == "dropped":
        lines.pop()
    elif fault == "repeated":
        lines[2] = lines[1].replace("2\t", "3\t", 1)
    elif fault == "header":
        lines[1] = lines[1].replace("a" * 64, "b" * 64)
    elif fault == "counts-hash":
        counts = b"rows\t3\n"
    elif fault in ("first-boundary", "second-boundary", "both-boundaries"):
        bad = boundaries.replace(b"31", b"32") + counts
        if fault != "second-boundary":
            first = bad
        if fault != "first-boundary":
            second = bad
    elif fault == "totals":
        receipt["payload_bytes"] += 1
    index = ("\n".join(lines) + ("" if fault == "missing-lf" else "\n")).encode()
    receipt["index_sha256"] = "0" * 64 if fault == "index-hash" else digest(index)
    with pytest.raises((ValueError, UnicodeError)):
        census._check_members(index, receipt, first, second, counts)


def test_expired_deadline_refused_without_subprocess(monkeypatch):
    monkeypatch.setattr(census.time, "monotonic", lambda: 10.0)
    with pytest.raises(TimeoutError):
        census._left(10.0)


def test_station_index_cli_refuses_existing_file(tmp_path, monkeypatch):
    index = tmp_path / "index.tsv"
    index.write_bytes(b"keep")
    script = Path(__file__).with_name("bettong_station_stream21.py")
    monkeypatch.setattr(sys, "argv", [str(script), str(index)])
    with pytest.raises(FileExistsError):
        runpy.run_path(str(script), run_name="__main__")
    assert index.read_bytes() == b"keep"


@pytest.mark.parametrize("fault", ["ok", "extractor", "decoder", "oversize", "timeout"])
def test_pipeline_closes_both_processes(tmp_path, monkeypatch, fault):
    source = tmp_path / "synthetic"
    source.write_bytes(b"abc")
    monkeypatch.setattr(census, "SIZE", 2 if fault == "oversize" else 3)
    monkeypatch.setattr(census, "CENSUS", digest(b"abc"))
    children = []
    start = subprocess.Popen

    def launch(argv, **kwargs):
        if argv == ["synthetic-reader", "--members"]:
            script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
            if fault == "decoder":
                script += "; sys.exit(3)"
            argv = [sys.executable, "-IBS", "-c", script]
        child = start(argv, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(subprocess, "Popen", launch)
    script = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    if fault == "extractor":
        script += "; sys.exit(3)"
    if fault == "timeout":
        script = "import time; time.sleep(20)"
    command = [sys.executable, "-IBS", "-c", script]
    deadline = time.monotonic() + (0.5 if fault == "timeout" else 10)
    args = (source, command, "synthetic-reader", tmp_path, "probe", deadline)
    if fault == "ok":
        census._decode(*args)
    else:
        with pytest.raises(TimeoutError if fault == "timeout" else ValueError):
            census._decode(*args)
    assert len(children) == 2 and all(child.poll() is not None for child in children)
