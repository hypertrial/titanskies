"""Synthetic tests for acquisition of frozen study sources.

Every response is supplied by the test. No network requests are made.
"""

import hashlib
import http.client
import importlib
import io
import json
import os
import sys
from pathlib import Path
from urllib.error import URLError

import pytest

sys.path.insert(0, str(Path(__file__).parent))
acquisition = importlib.import_module("acquire_sources")


class Response:
    def __init__(self, content=b"", status=200, headers=None):
        self.status = status
        self.headers = headers or {}
        self.stream = io.BytesIO(content)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stream.close()

    def read(self, size=-1):
        return self.stream.read(size)


class Transport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        if not self.responses:
            raise AssertionError("unexpected request")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def case(tmp_path, monkeypatch):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    ledger = tmp_path / "ledger.csv"
    ledger.write_text("synthetic ledger", encoding="utf-8")
    content = b"synthetic weather observation\n"
    row = {
        "source": "JMA",
        "file": "widget.html",
        "capture_date_utc": "2026-01-01",
        "basis": "synthetic",
        "http_date_utc": "",
        "bytes": str(len(content)),
        "sha256": hashlib.sha256(content).hexdigest(),
        "locator": "https://www.data.jma.go.jp/widget.html",
        "detail": "",
    }
    monkeypatch.setattr(acquisition.inventory, "load_ledger", lambda _path: [dict(row)])
    path = root / "titanskies-data/impact-audit/jma/widget.html"
    return root, ledger, content, row, path


def test_verified_response_is_installed_and_second_run_reuses_it(case):
    root, ledger, content, _, path = case
    transport = Transport(Response(content, headers={"Content-Length": str(len(content))}))
    result = acquisition.acquire(root, ledger, transport=transport)
    assert [entry["status"] for entry in result] == ["verified"]
    assert path.read_bytes() == content
    assert path.stat().st_mode & 0o077 == 0
    assert transport.requests[0][1] > 0

    no_network = Transport()
    assert [entry["status"] for entry in acquisition.acquire(root, ledger, transport=no_network)] == ["reused"]
    assert not no_network.requests


def test_matching_size_with_changed_bytes_is_quarantined(case):
    root, ledger, content, _, path = case
    wrong = bytes([content[0] ^ 1]) + content[1:]
    result = acquisition.acquire(root, ledger, transport=Transport(Response(wrong)))
    assert [entry["status"] for entry in result] == ["mismatch"]
    assert not path.exists()
    assert any(p.is_file() and p.read_bytes() == wrong for p in root.rglob("*"))


@pytest.mark.parametrize("body", [b"", b"short", b"x" * 100])
def test_wrong_length_never_installs_a_source(case, body):
    root, ledger, _, _, path = case
    transport = Transport(*(Response(body) for _ in range(5)))
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] in {"mismatch", "error"}
    assert not path.exists()


def test_existing_tampered_source_is_not_reused(case):
    root, ledger, content, _, path = case
    path.parent.mkdir(parents=True)
    path.write_bytes(b"!" * len(content))
    path.chmod(0o600)
    result = acquisition.acquire(root, ledger, transport=Transport(Response(content)))
    assert result[0]["status"] == "error"
    assert path.read_bytes() == b"!" * len(content)


def test_matching_source_without_durable_receipt_is_not_reused(case):
    root, ledger, content, _, path = case
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    path.chmod(0o600)
    transport = Transport()
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] == "error"
    assert not transport.requests
    assert path.read_bytes() == content


def test_changed_receipt_does_not_authorize_reuse(case):
    root, ledger, content, _, path = case
    result = acquisition.acquire(root, ledger, transport=Transport(Response(content)))
    receipt_path = Path(result[0]["receipt"])
    receipt = json.loads(receipt_path.read_text())
    receipt["expected_sha256"] = "0" * 64
    receipt_path.write_text(json.dumps(receipt))
    result = acquisition.acquire(root, ledger, transport=Transport())
    assert result[0]["status"] == "error"
    assert path.read_bytes() == content


@pytest.mark.parametrize("fault", ["url", "range", "status", "mode", "id"])
def test_reuse_rejects_receipt_with_invalid_provenance(case, fault):
    root, ledger, content, _, path = case
    result = acquisition.acquire(root, ledger, transport=Transport(Response(content)))
    receipt_path = Path(result[0]["receipt"])
    receipt = json.loads(receipt_path.read_text())
    if fault == "mode":
        receipt_path.chmod(0o644)
    else:
        key, value = {
            "url": ("provider_url", "https://bad.example/file"),
            "range": ("range", "bytes=0-9"),
            "status": ("http_status", 302),
            "id": ("id", "0" * 32),
        }[fault]
        receipt[key] = value
        receipt_path.write_text(json.dumps(receipt))
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests
    assert path.read_bytes() == content


def test_source_filter_does_not_fetch_unselected_entries(case):
    root, ledger, _, _, path = case
    transport = Transport()
    result = acquisition.acquire(root, ledger, sources=["GFS"], transport=transport)
    assert result == []
    assert not transport.requests
    assert not path.exists()


def test_transient_failure_retries_without_publishing_partial_file(case):
    root, ledger, content, _, path = case
    transport = Transport(URLError("temporary"), Response(content))
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] == "verified"
    assert len(transport.requests) == 2
    assert path.read_bytes() == content


@pytest.mark.parametrize("mode", [0o755, 0o750])
def test_public_root_is_rejected(case, mode):
    root, ledger, _, _, path = case
    root.chmod(mode)
    with pytest.raises((acquisition.AcquisitionError, ValueError, PermissionError, OSError)):
        acquisition.acquire(root, ledger, transport=Transport())
    assert not path.exists()


def test_symlinked_destination_is_never_followed(case, tmp_path):
    root, ledger, content, _, path = case
    path.parent.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.write_bytes(b"untouched")
    os.symlink(outside, path)
    try:
        result = acquisition.acquire(root, ledger, transport=Transport(Response(content)))
    except (acquisition.AcquisitionError, ValueError, PermissionError, OSError):
        pass
    else:
        assert result[0]["status"] == "error"
    assert outside.read_bytes() == b"untouched"


@pytest.fixture
def range_case(case):
    root, ledger, content, row, _ = case
    row.update(
        source="GFS",
        file="widget.grb",
        locator="https://noaa-gfs-bdp-pds.s3.amazonaws.com/widget.grb",
        detail=f"bytes=11-{10 + len(content)}",
    )
    path = root / "output/source412-impact/raw/widget.grb"
    return root, ledger, content, row, path


def test_range_response_requires_exact_206_and_range(range_case):
    root, ledger, content, _, path = range_case
    headers = {"Content-Range": f"bytes 11-{10 + len(content)}/1000", "Content-Length": str(len(content))}
    transport = Transport(Response(content, 206, headers))
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] == "verified"
    assert path.read_bytes() == content
    assert transport.requests[0][0].get_header("Range") == f"bytes=11-{10 + len(content)}"


@pytest.mark.parametrize("status,range_value", [(200, None), (206, None), (206, "bytes 0-27/1000")])
def test_wrong_range_is_never_accepted_even_when_payload_matches(range_case, status, range_value):
    root, ledger, content, _, path = range_case
    headers = {} if range_value is None else {"Content-Range": range_value}
    transport = Transport(*(Response(content, status, headers) for _ in range(5)))
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] == "error"
    assert not path.exists()


def test_range_requires_partial_content_even_when_headers_and_payload_match(range_case):
    root, ledger, content, _, path = range_case
    headers = {"Content-Range": f"bytes 11-{10 + len(content)}/1000", "Content-Length": str(len(content))}
    result = acquisition.acquire(root, ledger, transport=Transport(Response(content, 200, headers)))
    assert result[0]["status"] == "error"
    assert not path.exists()


def test_redirect_is_not_followed(case):
    root, ledger, _, _, path = case
    transport = Transport(*(Response(status=302, headers={"Location": "https://bad.example/file"}) for _ in range(5)))
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] == "error"
    assert not path.exists()
    assert all(request.full_url.startswith("https://www.data.jma.go.jp/") for request, _ in transport.requests)


def test_cumulative_budget_stops_work_before_request(case, monkeypatch):
    root, ledger, content, _, path = case
    monkeypatch.setattr(acquisition, "MARGIN", 0)
    monkeypatch.setattr(acquisition, "CAP", len(content) - 1)
    transport = Transport()
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] == "error"
    assert not transport.requests
    assert not path.exists()


def test_budget_limit_is_inclusive_and_persists_across_restart(case, monkeypatch):
    root, ledger, content, row, path = case
    monkeypatch.setattr(acquisition, "MARGIN", 0)
    monkeypatch.setattr(acquisition, "CAP", len(content) + 1)
    assert acquisition.acquire(root, ledger, transport=Transport(Response(content)))[0]["status"] == "verified"
    assert path.read_bytes() == content
    row["file"] = "second.html"
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests


def test_insufficient_free_space_stops_work_before_request(case, monkeypatch):
    root, ledger, _, _, path = case
    monkeypatch.setattr(acquisition, "FREE_FLOOR", 10**30)
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests
    assert not path.exists()


def test_interrupted_reservation_is_charged_on_restart(case, monkeypatch):
    root, ledger, content, _, path = case
    budget = root / "budget.json"
    budget.write_text(json.dumps({"schema": "source412.acquisition-budget/1", "charged": 0, "pending": {"interrupted": len(content)}}))
    budget.chmod(0o600)
    monkeypatch.setattr(acquisition, "MARGIN", 0)
    monkeypatch.setattr(acquisition, "CAP", len(content))
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests
    assert not path.exists()
    state = json.loads(budget.read_text())
    assert state["charged"] == len(content)
    assert state["pending"] == {}


@pytest.mark.parametrize("workers", [0, 5, True])
def test_invalid_worker_count_rejected_before_fetch(case, workers):
    root, ledger, _, _, path = case
    transport = Transport()
    with pytest.raises(acquisition.AcquisitionError):
        acquisition.acquire(root, ledger, workers=workers, transport=transport)
    assert not transport.requests
    assert not path.exists()


def test_oversized_ledger_object_is_rejected_before_fetch(case, monkeypatch):
    root, ledger, content, _, path = case
    monkeypatch.setattr(acquisition, "MAX_OBJECT", len(content) - 1)
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests
    assert not path.exists()


def test_oversized_response_does_not_publish(case, monkeypatch):
    root, ledger, content, _, path = case
    monkeypatch.setattr(acquisition, "MARGIN", 0)
    result = acquisition.acquire(root, ledger, transport=Transport(Response(content + b"x")))
    assert result[0]["status"] == "error"
    assert not path.exists()


def test_unapproved_host_is_refused_before_any_request(case):
    root, ledger, _, row, path = case
    row["locator"] = "https://bad.example/widget.html"
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests
    assert not path.exists()


def test_short_transfer_preserves_partial_bytes_receipt_and_cost(case, monkeypatch):
    root, ledger, content, _, path = case
    partial = content[:8]

    class InterruptedResponse(Response):
        def read(self, size=-1):
            raise http.client.IncompleteRead(partial, len(content) - len(partial))

    monkeypatch.setattr(acquisition, "RETRIES", 1)
    result = acquisition.acquire(root, ledger, transport=Transport(InterruptedResponse()))
    assert result[0]["status"] == "error"
    assert not path.exists()
    receipt = json.loads(Path(result[0]["receipt"]).read_text())
    assert receipt["actual_bytes"] == len(partial)
    assert receipt["actual_sha256"] == hashlib.sha256(partial).hexdigest()
    assert (root / "attempts" / receipt["quarantine"]).read_bytes() == partial
    assert json.loads((root / "budget.json").read_text())["charged"] == len(partial)


def test_false_content_length_refused_even_when_payload_matches(case):
    root, ledger, content, _, path = case
    result = acquisition.acquire(root, ledger, transport=Transport(Response(content, headers={"Content-Length": "1"})))
    assert result[0]["status"] == "error"
    assert not path.exists()
    receipt = json.loads(Path(result[0]["receipt"]).read_text())
    assert receipt["actual_bytes"] == len(content)
    assert (root / "attempts" / receipt["quarantine"]).read_bytes() == content


def test_deadline_exhaustion_preserves_partial_result(case, monkeypatch):
    root, ledger, content, _, path = case
    monkeypatch.setattr(acquisition, "RETRIES", 1)
    monkeypatch.setattr(acquisition, "OBJECT_DEADLINE", 1)
    moments = iter([0.0, 0.5, 2.0])
    monkeypatch.setattr(acquisition.time, "monotonic", lambda: next(moments))

    class Chunked(Response):
        def read(self, size=-1):
            return self.stream.read(4)

    result = acquisition.acquire(root, ledger, transport=Transport(Chunked(content)))
    assert result[0]["status"] == "error"
    assert not path.exists()
    receipt = json.loads(Path(result[0]["receipt"]).read_text())
    assert receipt["error"] == "TimeoutError"
    assert receipt["actual_bytes"] == 4
    assert (root / "attempts" / receipt["quarantine"]).read_bytes() == content[:4]
    assert json.loads((root / "budget.json").read_text())["charged"] == 4


@pytest.fixture
def multipart_case(case, monkeypatch):
    root, ledger, content, row, _ = case
    row.update(source="GHCNh", file="widget.tar.gz", locator="https://noaa-ghcnh-pds.s3.amazonaws.com/widget.tar.gz")
    monkeypatch.setattr(acquisition, "PART_BYTES", 10)
    monkeypatch.setattr(acquisition, "RETRIES", 1)
    path = root / "titanskies-data/observations-20261221/stations/widget.tar.gz"
    return root, ledger, content, row, path


def part_response(content, start, end, *, status=206, total=None):
    total = len(content) if total is None else total
    body = content[start : end + 1]
    return Response(body, status, {"Content-Range": f"bytes {start}-{end}/{total}", "Content-Length": str(len(body))})


def test_multipart_exact_coverage_and_verified_assembly(multipart_case):
    root, ledger, content, _, path = multipart_case
    transport = Transport(*(part_response(content, start, min(start + 9, len(content) - 1)) for start in range(0, len(content), 10)))
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] == "verified"
    assert path.read_bytes() == content
    assert [r.get_header("Range") for r, _ in transport.requests] == ["bytes=0-9", "bytes=10-19", "bytes=20-29"]
    charged = json.loads((root / "budget.json").read_text())["charged"]
    assert charged >= len(content)
    assert acquisition.acquire(root, ledger, transport=Transport())[0]["status"] == "reused"
    assert json.loads((root / "budget.json").read_text())["charged"] == charged


@pytest.mark.parametrize("status,total", [(200, 30), (206, 31)])
def test_multipart_rejects_wrong_status_or_total(multipart_case, status, total):
    root, ledger, content, _, path = multipart_case
    result = acquisition.acquire(root, ledger, transport=Transport(part_response(content, 0, 9, status=status, total=total)))
    assert result[0]["status"] == "error"
    assert not path.exists()


def test_multipart_resume_reuses_only_committed_parts(multipart_case):
    root, ledger, content, _, path = multipart_case
    first = Transport(part_response(content, 0, 9), URLError("interrupted"))
    assert acquisition.acquire(root, ledger, transport=first)[0]["status"] == "error"
    assert not path.exists()
    old_charge = json.loads((root / "budget.json").read_text())["charged"]
    second = Transport(part_response(content, 10, 19), part_response(content, 20, 29))
    assert acquisition.acquire(root, ledger, transport=second)[0]["status"] == "verified"
    assert [r.get_header("Range") for r, _ in second.requests] == ["bytes=10-19", "bytes=20-29"]
    assert path.read_bytes() == content
    assert json.loads((root / "budget.json").read_text())["charged"] >= old_charge + 20


def test_multipart_wrong_full_digest_cannot_be_accepted(multipart_case):
    root, ledger, content, _, path = multipart_case
    altered = b"!" + content[1:]
    transport = Transport(*(part_response(altered, start, min(start + 9, len(content) - 1)) for start in range(0, len(content), 10)))
    result = acquisition.acquire(root, ledger, transport=transport)
    assert result[0]["status"] in {"mismatch", "error"}
    assert not path.exists()


@pytest.mark.parametrize("fault", ["missing_receipt", "changed_part"])
def test_multipart_uncommitted_or_changed_part_never_accepted(multipart_case, fault):
    root, ledger, content, _, path = multipart_case
    assert (
        acquisition.acquire(root, ledger, transport=Transport(part_response(content, 0, 9), URLError("interrupted")))[0]["status"]
        == "error"
    )
    if fault == "missing_receipt":
        for receipt in (root / "attempts").glob("*.json"):
            if json.loads(receipt.read_text()).get("status") == "part_verified":
                receipt.unlink()
    else:
        part = root / "parts/GHCNh/widget.tar.gz/0-9.part"
        part.write_bytes(b"!" * 10)
    result = acquisition.acquire(root, ledger, transport=Transport())
    assert result[0]["status"] == "error"
    assert not path.exists()


@pytest.mark.parametrize("fault", ["missing_receipt", "changed_receipt"])
def test_multipart_assembled_reuse_requires_part_receipts(multipart_case, fault):
    root, ledger, content, _, path = multipart_case
    transport = Transport(*(part_response(content, start, start + 9) for start in range(0, len(content), 10)))
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "verified"
    receipts = [p for p in (root / "attempts").glob("*.json") if json.loads(p.read_text()).get("status") == "part_verified"]
    assert len(receipts) == 3
    if fault == "missing_receipt":
        receipts[0].unlink()
    else:
        record = json.loads(receipts[0].read_text())
        record["actual_sha256"] = "0" * 64
        receipts[0].write_text(json.dumps(record))
    assert acquisition.acquire(root, ledger, transport=Transport())[0]["status"] == "error"
    assert path.read_bytes() == content


def test_multipart_disk_reservation_refuses_before_fetch(multipart_case, monkeypatch):
    root, ledger, _, _, path = multipart_case
    monkeypatch.setattr(acquisition, "FREE_FLOOR", 10**30)
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests
    assert not path.exists()


def test_probe_is_reserved_and_oversize_is_charged_across_restarts(case, monkeypatch):
    root, ledger, content, _, _ = case
    monkeypatch.setattr(acquisition, "MARGIN", 0)
    monkeypatch.setattr(acquisition, "CAP", 2 * (len(content) + 1))
    for _ in range(2):
        result = acquisition.acquire(root, ledger, transport=Transport(Response(content + b"x")))
        assert result[0]["status"] == "error"
    state = json.loads((root / "budget.json").read_text())
    assert state["charged"] == 2 * (len(content) + 1)
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests


def test_exact_payload_budget_cannot_cover_probe(case, monkeypatch):
    root, ledger, content, _, _ = case
    monkeypatch.setattr(acquisition, "MARGIN", 0)
    monkeypatch.setattr(acquisition, "CAP", len(content))
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests


def test_oversized_incomplete_read_charges_probe(case, monkeypatch):
    root, ledger, content, _, _ = case
    monkeypatch.setattr(acquisition, "MARGIN", 0)

    class InterruptedResponse(Response):
        def read(self, size=-1):
            raise http.client.IncompleteRead(content + b"x")

    result = acquisition.acquire(root, ledger, transport=Transport(InterruptedResponse()))
    receipt = json.loads(Path(result[0]["receipt"]).read_text())
    assert receipt["actual_bytes"] == 0
    assert receipt["actual_sha256"] == hashlib.sha256(b"").hexdigest()
    assert json.loads((root / "budget.json").read_text())["charged"] == len(content) + 1


def fail_part_write(monkeypatch, *, skip=0, short=False):
    original_fdopen = acquisition.os.fdopen
    original_open = acquisition.os.open
    part_fds = set()

    def track_open(path, flags, *args, **kwargs):
        fd = original_open(path, flags, *args, **kwargs)
        if str(path).endswith(".part") and flags & os.O_CREAT:
            part_fds.add(fd)
        return fd

    class FailingWriter:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def write(self, data):
            written = self.stream.write(data[:4])
            if short:
                return written
            raise OSError("disk write failed")

        def __getattr__(self, name):
            return getattr(self.stream, name)

    def fdopen(fd, mode, *args, **kwargs):
        stream = original_fdopen(fd, mode, *args, **kwargs)
        if mode == "wb" and fd in part_fds:
            nonlocal skip
            part_fds.remove(fd)
            if skip:
                skip -= 1
                return stream
            return FailingWriter(stream)
        return stream

    monkeypatch.setattr(acquisition.os, "open", track_open)
    monkeypatch.setattr(acquisition.os, "fdopen", fdopen)


def test_failed_write_charges_all_read_bytes_and_receipts_retained_bytes(case, monkeypatch):
    root, ledger, content, _, _ = case
    fail_part_write(monkeypatch)
    result = acquisition.acquire(root, ledger, transport=Transport(Response(content)))
    receipt = json.loads(Path(result[0]["receipt"]).read_text())
    retained = (root / "attempts" / receipt["quarantine"]).read_bytes()
    assert retained == content[:4]
    assert receipt["actual_bytes"] == len(retained)
    assert receipt["actual_sha256"] == hashlib.sha256(retained).hexdigest()
    assert json.loads((root / "budget.json").read_text())["charged"] == len(content)


def test_read_reset_charges_unknown_consumption_across_restart(case, monkeypatch):
    root, ledger, content, _, _ = case
    monkeypatch.setattr(acquisition, "MARGIN", 0)
    monkeypatch.setattr(acquisition, "CAP", len(content) + 1)
    monkeypatch.setattr(acquisition, "RETRIES", 1)

    class ResetResponse(Response):
        def read(self, size=-1):
            self.stream.read(size)
            raise ConnectionResetError("connection reset after consuming bytes")

    result = acquisition.acquire(root, ledger, transport=Transport(ResetResponse(content)))
    receipt = json.loads(Path(result[0]["receipt"]).read_text())
    assert receipt["error"] == "ConnectionResetError"
    assert receipt["actual_bytes"] == 0
    assert receipt["actual_sha256"] == hashlib.sha256(b"").hexdigest()
    assert json.loads((root / "budget.json").read_text())["charged"] == len(content) + 1
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests


def test_truncated_chunked_read_charges_unreported_bytes_across_restart(case, monkeypatch):
    root, ledger, _, row, _ = case
    row["bytes"] = "9999"
    monkeypatch.setattr(acquisition, "MARGIN", 0)
    monkeypatch.setattr(acquisition, "CAP", 10000)
    monkeypatch.setattr(acquisition, "RETRIES", 1)

    class Socket:
        def makefile(self, mode):
            return io.BytesIO(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2710\r\n" + b"a" * 8000)

    response = http.client.HTTPResponse(Socket())
    response.begin()
    result = acquisition.acquire(root, ledger, transport=Transport(response))
    receipt = json.loads(Path(result[0]["receipt"]).read_text())
    assert receipt["error"] == "IncompleteRead"
    assert receipt["actual_bytes"] == 0
    assert receipt["actual_sha256"] == hashlib.sha256(b"").hexdigest()
    assert json.loads((root / "budget.json").read_text())["charged"] == 10000
    transport = Transport()
    assert acquisition.acquire(root, ledger, transport=transport)[0]["status"] == "error"
    assert not transport.requests


@pytest.mark.parametrize("short", [True, False])
def test_assembly_failure_receipts_retained_bytes_and_reuses_parts(multipart_case, monkeypatch, short):
    root, ledger, content, _, path = multipart_case
    parts = [part_response(content, i, min(i + 9, len(content) - 1)) for i in range(0, len(content), 10)]
    with monkeypatch.context() as patch:
        fail_part_write(patch, skip=len(parts), short=short)
        result = acquisition.acquire(root, ledger, transport=Transport(*parts))[0]
    assert result["status"] == "error" and not path.exists()
    receipt = json.loads(Path(result["receipt"]).read_text())
    assert receipt["method"] == "range_assembly"
    saved = (root / "attempts" / receipt["quarantine"]).read_bytes()
    assert saved == content[:4]
    assert receipt["actual_bytes"] == len(saved)
    assert receipt["actual_sha256"] == hashlib.sha256(saved).hexdigest()
    assert acquisition.acquire(root, ledger, transport=Transport())[0]["status"] == "verified"
    assert path.read_bytes() == content
    assert json.loads((root / "budget.json").read_text())["charged"] == len(content)
