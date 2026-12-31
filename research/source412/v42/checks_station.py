"""Synthetic checks for the private station preparation adapter.

Run explicitly with the development Bettong package on PYTHONPATH.
"""

from contextlib import contextmanager
from copy import deepcopy

import pytest
from bettong.canonical import canonical_json_bytes, digest_of
from bettong.errors import BettongError, PolicyDeniedError
from research.source412.v42.station import FIELDS, MINUTE, StationPreparation, tenths, validate


def sample(swapped=False):
    raw = [
        ["20.0", "3.0", "1000.0", "1010.0"],
        ["29315", "30", "100000", "101000"],
        ["29315", "30", "100000", "101000"],
    ]
    if swapped:
        raw[1][2], raw[1][3] = raw[1][3], raw[1][2]
    rows = [
        {"station": station, "subset": subset, "raw": values, "tenths": tenths(values, subset is None)}
        for (station, subset), values in zip([("26544", None), ("26346", 911), ("26544", 913)], raw, strict=True)
    ]
    return {
        "fields": FIELDS[:],
        "minute": MINUTE,
        "rows": rows,
        "differences": [[a - b for a, b in zip(rows[0]["tenths"], row["tenths"], strict=True)] for row in rows[1:]],
        "members": ["a" * 64, "b" * 64],
    }


class Host:
    def __init__(self):
        self.state = {"assignment": "assignment", "independence_lost": False, "roles": {}, "receipts": {}, "head": None}
        self.views = {
            r: {"assignment": "assignment", "role": r, "principal": r, "session": r + "-session", "common": {"edition": "synthetic"}}
            for r in ("operator", "verifier")
        }
        self.grants = {
            r: {
                "case": "case",
                "source": "source",
                "edition": "synthetic",
                "principal": r,
                "session": r + "-session",
                "assignment": "assignment",
                "grant": r + "-grant",
                "view": digest_of(self.views[r]),
                "members": ["hourly", "daily"],
            }
            for r in self.views
        }
        self.grants["supervisor"] = {"case": "case", "principal": "supervisor", "session": "supervisor-session", "assignment": "assignment"}
        self.readers = {"operator": "c" * 64, "verifier": "d" * 64}
        self.sources = {"hourly": "e" * 64, "daily": "f" * 64}
        self.results = {r: sample() for r in self.views}
        self.launches = []
        self.writes = 0
        self.crash = None
        self.denied = False

    @contextmanager
    def transaction(self):
        yield self

    def load(self):
        return deepcopy(self.state)

    def commit(self, state):
        # Interrupt only the first role commitment, after exposures were recorded.
        committing = bool(state["receipts"]) and not self.state["receipts"]
        if committing and self.crash == "before":
            self.crash = None
            raise KeyboardInterrupt
        self.state = deepcopy(state)
        self.writes += 1
        if committing and self.crash == "after":
            self.crash = None
            raise KeyboardInterrupt

    def authorize(self, operation, role, member):
        if self.denied:
            raise PolicyDeniedError("denied", code="host_denied")
        return deepcopy(self.grants[role])

    def launch(self, role, reader, handles):
        self.launches.append((role, reader, deepcopy(handles)))
        return canonical_json_bytes(self.results[role])

    def instance(self):
        return StationPreparation(
            journal=self, authorize=self.authorize, views=self.views, readers=self.readers, sources=self.sources, launch=self.launch
        )


def test_scale_conversion_and_pressure_swap():
    result = sample(swapped=True)
    validate(result)
    assert result["rows"][0]["tenths"] == [200, 30, 10000, 10100]
    assert result["differences"] == [[0, 0, -100, 100], [0, 0, 0, 0]]
    result["rows"][1]["tenths"][2:] = result["rows"][1]["tenths"][2:][::-1]
    with pytest.raises(ValueError):
        validate(result)


@pytest.mark.parametrize(
    "raw,published",
    [
        (["20.01", "3", "1000", "1010"], True),
        (["29316", "30", "100000", "101000"], False),
        (["29315", "-1", "100000", "101000"], False),
        (["NaN", "3", "1000", "1010"], True),
    ],
)
def test_nonintegral_or_invalid_values_are_refused(raw, published):
    with pytest.raises(ValueError):
        tenths(raw, published)


def test_comparison_is_sealed_diagnostic_and_detects_pressure_swap():
    host = Host()
    host.results["verifier"] = sample(swapped=True)
    prep = host.instance()
    with pytest.raises(BettongError):
        prep.comparison()
    operator = prep.prepare("operator")
    verifier = prep.prepare("verifier")
    result = prep.comparison()
    assert result["operator"] == operator["commitment"]
    assert result["verifier"] == verifier["commitment"]
    assert result["agreed"] is False and result["accepted"] is False
    assert result["diagnostic"] is None
    assert set(result["differences"]) == {"rows", "differences"}
    before = deepcopy(host.state), host.writes
    assert host.instance().comparison() == result
    assert (host.state, host.writes) == before


def test_committed_retry_is_read_only():
    host = Host()
    receipt = host.instance().prepare("operator")
    assert len(host.launches) == 1 and len(host.state["exposures"]) == 2
    before = deepcopy(host.state), host.writes, len(host.launches)
    assert host.instance().prepare("operator") == receipt
    assert (host.state, host.writes, len(host.launches)) == before


@pytest.mark.parametrize("crash", ["before", "after"])
def test_interrupted_commit_recovers(crash):
    host = Host()
    host.crash = crash
    with pytest.raises(KeyboardInterrupt):
        host.instance().prepare("operator")
    before = deepcopy(host.state), host.writes, len(host.launches)
    receipt = host.instance().prepare("operator")
    assert receipt["commitment"] == digest_of(host.state["roles"]["operator"]["commitment"])
    if crash == "after":
        assert (host.state, host.writes, len(host.launches)) == before
    else:
        assert len(host.launches) == 2
    assert len(host.state["receipts"]) == 1


@pytest.mark.parametrize("change", ["reader", "source", "revoked"])
def test_recovery_refuses_changed_binding_or_revoked_authority(change):
    host = Host()
    host.instance().prepare("operator")
    if change == "reader":
        host.readers["operator"] = "1" * 64
    elif change == "source":
        host.sources["hourly"] = "2" * 64
    else:
        host.denied = True
    before = deepcopy(host.state), host.writes, len(host.launches)
    with pytest.raises((BettongError, ValueError, PermissionError)):
        host.instance().prepare("operator")
    assert (host.state, host.writes, len(host.launches)) == before
