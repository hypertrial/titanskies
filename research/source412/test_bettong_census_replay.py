"""Synthetic checks of raw census replay boundaries."""

import hashlib
import importlib.util
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("census_replay_test", Path(__file__).with_name("bettong_census_replay.py"))
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_member_index_rejects_bad_digest_and_truncation(monkeypatch):
    raw = b"1\t.\tdir\t0\t-\t-\n"
    monkeypatch.setattr(replay, "MEMBERS", sha(raw))
    with pytest.raises(ValueError):
        replay._expected(raw)
    with pytest.raises(ValueError):
        replay._expected(raw[:-1])


def test_member_index_exact_order_and_fields(monkeypatch):
    total, count = 110_394_943_970, 12581
    base, extra = divmod(total, count)
    lines = ["1\t.\tdir\t0\t-\t-\n"]
    for i in range(count):
        lines.append(f"{i + 2}\t./GHCNh_{i:011d}_2026.psv\tfile\t{base + (i < extra)}\t{replay.HEADER}\tLF\n")
    raw = "".join(lines).encode()
    monkeypatch.setattr(replay, "MEMBERS", sha(raw))
    result = replay._expected(raw)
    assert result.startswith(f"member\t1\t{base + 1}\t00000000000\n".encode())
    assert len(result.splitlines()) == count
    for broken in (lines[:2] + [lines[1]] + lines[3:], lines[:1] + [lines[1].replace("\tLF\n", "\tCRLF\n")] + lines[2:]):
        payload = "".join(broken).encode()
        monkeypatch.setattr(replay, "MEMBERS", sha(payload))
        with pytest.raises(ValueError):
            replay._expected(payload)


def script(path, body):
    path.write_text("#!" + str(Path(sys.executable).resolve()) + "\n" + body)
    path.chmod(0o700)
    return path


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    tar = script(tmp_path / "extract", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())\n")
    reader = tmp_path / "reader"
    archive = tmp_path / "archive"
    archive.write_bytes(b"input")
    monkeypatch.setattr(replay, "TAR_PATH", tar)
    monkeypatch.setattr(replay, "CENSUS_SIZE", 5)
    monkeypatch.setattr(replay, "CENSUS", sha(b"hello"))
    monkeypatch.setattr(replay, "COUNTS", sha(b"x" * 1904))
    return tar, reader, archive


def invoke(pipeline, body, expected=b"member\t1\n", seconds=5):
    _, reader, archive = pipeline
    script(reader, body)
    with archive.open("rb") as stream:
        return replay._pipeline(stream.fileno(), reader, expected, time.monotonic() + seconds)


def test_pipeline_checks_exact_output_and_member_log(pipeline):
    invoke(
        pipeline,
        "import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(b'hello'); sys.stderr.buffer.write(b'member\\t1\\n' + b'x'*1904)\n",
    )


@pytest.mark.parametrize(
    "body",
    [
        "import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(b'hell'); sys.stderr.buffer.write(b'member\\t1\\n'+b'x'*1904)\n",
        "import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(b'hellO'); sys.stderr.buffer.write(b'member\\t1\\n'+b'x'*1904)\n",
        "import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(b'hello'); sys.stderr.buffer.write(b'member\\t2\\n'+b'x'*1904)\n",
        "import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(b'hello!'); sys.stderr.buffer.write(b'member\\t1\\n'+b'x'*1904)\n",
        "import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(b'hello'); "
        "sys.stderr.buffer.write(b'member\\t1\\n'+b'x'*1904); sys.exit(2)\n",
    ],
)
def test_pipeline_rejects_short_changed_reordered_excess_and_failure(pipeline, body):
    with pytest.raises((ValueError, OSError)):
        invoke(pipeline, body)


def test_tar_stderr_and_timeout_refused_and_child_stopped(pipeline, tmp_path):
    tar, _, _ = pipeline
    script(tar, "import sys; sys.stderr.write('unexpected diagnostic')\n")
    with pytest.raises(ValueError, match="diagnostic"):
        invoke(pipeline, "import sys; sys.stdin.buffer.read()\n")
    script(tar, "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())\n")
    pidfile = tmp_path / "pid"
    with pytest.raises(TimeoutError):
        invoke(pipeline, f"import os,time; open({str(pidfile)!r},'w').write(str(os.getpid())); time.sleep(20)\n", seconds=0.5)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


def test_pin_rejects_digest_short_reads_and_aliases(tmp_path, monkeypatch):
    path = tmp_path / "input"
    path.write_bytes(b"abc")
    with path.open("rb") as stream:
        replay._pin(stream, path, sha(b"abc"), 3, time.monotonic() + 5)
        with pytest.raises(ValueError):
            replay._pin(stream, path, sha(b"bad"), 3, time.monotonic() + 5)
        original = os.pread
        monkeypatch.setattr(replay.os, "pread", lambda fd, size, offset: b"" if offset == 0 else original(fd, size, offset))
        with pytest.raises(ValueError, match="short"):
            replay._pin(stream, path, sha(b"abc"), 3, time.monotonic() + 5)
    monkeypatch.undo()
    os.link(path, tmp_path / "alias")
    with path.open("rb") as stream, pytest.raises(ValueError):
        replay._pin(stream, path, sha(b"abc"), 3, time.monotonic() + 5)


def test_portable_wrong_edition_and_private_inventory_error(monkeypatch, tmp_path):
    module = SimpleNamespace(portable_paths=lambda *args, **kwargs: {("GHCNh", replay.ARCHIVE_NAME): tmp_path / ("f" * 64)})
    monkeypatch.setitem(sys.modules, "bettong_sources", module)
    with pytest.raises(ValueError, match="edition"):
        replay.replay_portable(
            tmp_path, tmp_path / "ledger", "a" * 64, tmp_path / "reader", tmp_path / "index", deadline=time.monotonic() + 5
        )

    def refused(*args, **kwargs):
        raise ValueError("private inventory")

    module.portable_paths = refused
    with pytest.raises(ValueError, match="private inventory"):
        replay.replay_portable(
            tmp_path, tmp_path / "ledger", "a" * 64, tmp_path / "reader", tmp_path / "index", deadline=time.monotonic() + 5
        )


def test_cancellation_reaps_both_children(pipeline, monkeypatch):
    real_popen = replay.subprocess.Popen
    real_selector = replay.selectors.DefaultSelector
    children = []

    def launch(*args, **kwargs):
        child = real_popen(*args, **kwargs)
        children.append(child)
        return child

    def selector():
        instance = real_selector()

        def interrupt(timeout=None):
            raise KeyboardInterrupt()

        instance.select = interrupt
        return instance

    monkeypatch.setattr(replay.subprocess, "Popen", launch)
    monkeypatch.setattr(replay.selectors, "DefaultSelector", selector)
    with pytest.raises(KeyboardInterrupt):
        invoke(pipeline, "import time; time.sleep(20)\n")
    assert len(children) == 2 and all(child.poll() is not None for child in children)


def test_launch_uses_same_normalized_path_as_reader_pin(tmp_path, monkeypatch):
    trusted = tmp_path / "trusted"
    trusted.write_bytes(b"fixture")

    class ReaderPath:
        def __fspath__(self):
            return str(trusted)

        def __str__(self):
            return str(tmp_path / "untrusted")

    held = []
    launched = []

    def pin(stream, path, expected, size, deadline):
        held.append(path)

    monkeypatch.setattr(replay, "TAR_PATH", trusted)
    monkeypatch.setattr(replay, "_pin", pin)
    monkeypatch.setattr(replay, "_expected", lambda raw: b"index")
    monkeypatch.setattr(replay, "_pipeline", lambda fd, reader, *args: launched.append(str(reader)))
    replay.replay(trusted, ReaderPath(), trusted, deadline=time.monotonic() + 10)
    assert launched == [str(held[2])] == [str(trusted)]


def test_second_reader_pin_snapshot(tmp_path, monkeypatch):
    paths = [tmp_path / name for name in ("archive", "reader", "index")]
    for path in paths:
        path.write_bytes(b"fixture")
    assets = {name: {"bytes": 7, "sha256": "a" * 64} for name in ("reader", "feeder", "source")}

    def pin(stream, path, expected, size, deadline):
        return (path, size)

    def pipeline(*args, **kwargs):
        assets["reader"]["sha256"] = "b" * 64

    monkeypatch.setattr(replay, "_pin", pin)
    monkeypatch.setattr(replay, "_expected", lambda raw: b"index")
    monkeypatch.setattr(replay, "_pipeline", pipeline)
    result = replay.second_census(*paths, assets=assets, deadline=time.monotonic() + 10)
    assets["source"].clear()
    assert result["assets"]["reader"]["sha256"] == "a" * 64
    assert result["assets"]["source"]["bytes"] == 7


def test_cancelled_before_pin_and_public_entrypoints(tmp_path):
    import threading
    from concurrent.futures import CancelledError

    cancel = threading.Event()
    cancel.set()
    path = tmp_path / "input"
    path.write_bytes(b"abc")
    with path.open("rb") as stream, pytest.raises(CancelledError):
        replay._pin(stream, path, sha(b"abc"), 3, time.monotonic() + 10, cancel=cancel)
    with pytest.raises(CancelledError):
        replay.replay(path, path, path, deadline=time.monotonic() + 10, cancel=cancel)
    with pytest.raises(CancelledError):
        replay.second_census(path, path, path, assets={}, deadline=time.monotonic() + 10, cancel=cancel)


def test_event_cancellation_interrupts_blocked_pipe_and_reaps(pipeline, tmp_path, monkeypatch):
    import threading
    from concurrent.futures import CancelledError

    _, reader, archive = pipeline
    marker = tmp_path / "ready"
    script(reader, f"import os,time; open({str(marker)!r},'w').write(str(os.getpid())); time.sleep(20)\n")
    children = []
    launch = replay.subprocess.Popen

    def record(*args, **kwargs):
        child = launch(*args, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(replay.subprocess, "Popen", record)
    event = threading.Event()
    errors = []

    def run():
        try:
            with archive.open("rb") as stream:
                replay._pipeline(stream.fileno(), reader, b"member\t1\n", time.monotonic() + 10, cancel=event)
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    try:
        until = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < until:
            time.sleep(0.01)
        assert marker.exists()
        event.set()
        thread.join(timeout=2)
        assert not thread.is_alive()
        assert len(errors) == 1 and isinstance(errors[0], CancelledError)
        assert len(children) == 2 and all(child.poll() is not None for child in children)
    finally:
        event.set()
        thread.join(timeout=5)
