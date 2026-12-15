import pytest
from research.protocol import parse, windows


def test_windows():
    assert sum(w.limit for w in windows("environmental-pilot")) == 1200
    assert len(list(windows("may-2025"))) == 12


def test_source():
    with pytest.raises(ValueError):
        parse("https://example.invalid/bad")
