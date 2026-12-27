import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
spec = importlib.util.spec_from_file_location("bettong_provider", Path(__file__).with_name("bettong_provider.py"))
provider = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provider)


def fixture():
    ledger = provider.bettong_inventory.load_ledger()
    gdex, noaa = [], []
    for e in ledger:
        if e["source"] == "GDAS":
            gdex.append(
                dict(
                    day=e["file"][:8],
                    url="https://data.gdex.ucar.edu/" + e["locator"],
                    detail=e["detail"],
                    length=int(e["bytes"]),
                    received=int(e["bytes"]),
                    expected=e["sha256"],
                    actual=e["sha256"],
                    matched=True,
                    status=200,
                    start="2026-12-27T10:00:00+00:00",
                    end="2026-12-27T10:01:00+00:00",
                    server_date="Sun, 27 Dec 2026 10:00:00 GMT",
                )
            )
        if e["source"] == "GHCNh":
            noaa.append(
                dict(
                    url=e["locator"],
                    expected_size=int(e["bytes"]),
                    received=int(e["bytes"]),
                    expected=e["sha256"],
                    actual=e["sha256"],
                    matched=True,
                    start="2026-12-27T10:00:00+00:00",
                    date="Sun, 27 Dec 2026 10:00:00 GMT",
                )
            )
    return gdex, noaa, ledger


def test_valid_and_missing_duplicate():
    g, n, ledger = fixture()
    provider.validate(g, n, ledger)
    for gs, ns in ((g[:-1], n), (g + [g[0]], n), (g, n[:-1]), (g, n + [n[0]])):
        with pytest.raises(ValueError):
            provider.validate(gs, ns, ledger)


@pytest.mark.parametrize(
    "field,value",
    [
        ("matched", False),
        ("status", 500),
        ("received", 0),
        ("actual", "0" * 64),
        ("url", "https://evil.test"),
        ("error", ""),
        ("start", "bad"),
        ("end", "2026-01-01T00:00:00+00:00"),
    ],
)
def test_bad_gdex(field, value):
    g, n, ledger = fixture()
    g = copy.deepcopy(g)
    g[0][field] = value
    with pytest.raises(ValueError):
        provider.validate(g, n, ledger)


def test_stream_rejects_duplicate_keys_and_truncation(tmp_path):
    p = tmp_path / "r"
    p.write_bytes(b'{"x": 1}')
    with pytest.raises(ValueError):
        provider.read_stream(p)
    p.write_bytes(b'{"x": 1, "x": 2}\n')
    with pytest.raises(ValueError):
        provider.read_stream(p)
    p.write_text(json.dumps({"x": 1}) + "\n")
    assert provider.read_stream(p)[0] == [{"x": 1}]


def test_timeout_retry_preserves_original_and_never_replaces_completed_hash():
    g, n, ledger = fixture()
    success = g[0]
    failure = dict(success, matched=False, error="The read operation timed out",
                   start="2026-12-26T00:00:00Z", end="2026-12-26T00:01:00Z")
    del failure["actual"], failure["received"]
    first = [failure, *g[1:]]
    provider.validate(provider.reconcile_timeouts(first, [success]), n, ledger)
    assert first[0]["matched"] is False
    for bad in (dict(failure, actual="0"*64), dict(failure, received=3), dict(failure, url="changed"),
                dict(failure, end="2027-01-01T00:00:00Z"), success):
        with pytest.raises(ValueError):
            provider.reconcile_timeouts([bad], [success])
    with pytest.raises(ValueError):
        provider.reconcile_timeouts(first, [success, success])
