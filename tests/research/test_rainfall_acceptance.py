"""Offline regressions for frozen rainfall selection and independent quality checks."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import h5py
import numpy as np
import pytest
from research.rainfall import ground, pairing, pipeline, replay, store


@pytest.fixture
def archive(tmp_path, monkeypatch):
    monkeypatch.setattr(store.storage, "safe", lambda *args: True)
    root = tmp_path / "rainfall-1"
    store.init(root)
    return root


def test_storm_membership_takes_precedence_over_existing_source_phase(archive):
    with store.db(archive) as db:
        for i in range(12):
            slot = f"2025-05-21T{i:02d}:00:00+00:00"
            for product in ("legacy", "enterprise"):
                url = f"https://example.org/{product}/{i}"
                db.execute(
                    "insert into sources values(?,?,?,?,?,?,?,?,?,?,?)",
                    (url, product, "G18", slot, slot, slot, slot, 1, "", "screen", None),
                )
                db.execute("insert into slots values(?,?,?,?,?)", (product, "G18", slot, "storm", url))
    pairs = pairing.planned(archive)
    assert len(pairs) == 12
    assert all(kind == "event" for _, _, kind, _ in pairs)


def test_quality_replay_excludes_fill_and_rejects_tampered_fraction(tmp_path):
    path = tmp_path / "quality.h5"
    with h5py.File(path, "w") as f:
        attrs = f.create_dataset("DQF", data=np.array([0, 0, 1, 255], dtype="u1")).attrs
        attrs["_FillValue"] = np.uint8(255)
        attrs["flag_meanings"] = "good bad"
        attrs["flag_masks"] = np.array([1, 1], dtype="u1")
        attrs["flag_values"] = np.array([0, 1], dtype="u1")
        attrs["percent_good"] = 0.6
        attrs["percent_bad"] = 0.4
    counts = [0] * 256
    counts[0], counts[1], counts[255] = 2, 1, 1
    reported = {"percent_good": {"raw": 0.6, "fraction": 2 / 3}, "percent_bad": {"raw": 0.4, "fraction": 1 / 3}}
    assert replay.flag_check(path, counts, reported) == {"valid": 3, "fill": 1, "counts": {"percent_good": 2, "percent_bad": 1}}
    reported["percent_bad"]["fraction"] = 1 / 4
    with pytest.raises(ValueError, match="quality disagreement"):
        replay.flag_check(path, counts, reported)


def test_midnight_gauge_query_includes_previous_day(archive, monkeypatch, tmp_path):
    calls = []
    source = tmp_path / "gauge.csv"
    source.write_text("valid,p01i,lat,lon\n")

    def fetch(root, url, *args, **kwargs):
        calls.append(url)
        return source

    monkeypatch.setattr(ground.store, "fetch", fetch)
    result = ground._gauge(archive, "gulf_coast", datetime(2025, 1, 1, tzinfo=UTC), tmp_path, tmp_path)
    query = parse_qs(urlsplit(calls[0]).query)
    assert (query["year1"], query["month1"], query["day1"]) == (["2024"], ["12"], ["31"])
    assert result["status"] == "unavailable"


def test_expansion_reuses_frozen_slots_on_resume(archive, monkeypatch):
    from research.rainfall import evaluate, study

    event = {"sat": "G18", "product": "legacy", "first": "2025-07-01T00:00:00+00:00", "persistent": False}
    store.seal(archive / "expansion.json", {"signals": [event], "policy": evaluate.policy()})
    store.seal(archive / "plan.json", {"end": "2025-07-03T00:00:00+00:00"})
    chosen = []
    monkeypatch.setattr(study, "inventory", lambda *args: None)
    monkeypatch.setattr(study, "choose", lambda root, requests: chosen.append(requests))
    first = pipeline.expand(archive)
    second = pipeline.expand(archive)
    assert first == second
    assert len(chosen[0]) > 0
    assert chosen[0] == chosen[1]
