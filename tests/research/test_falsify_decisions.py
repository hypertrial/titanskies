"""Small adversarial tests for source-aware reconstruction and input-only validation."""

import json
import tarfile
from collections.abc import Iterator
from itertools import product
from pathlib import Path
from typing import Any

import pytest
from research.station import decision_history as history
from research.station import decision_pilot as pilot
from research.station import decision_rivals as rivals
from research.station import decision_rules as rules
from research.station import decision_timing as timing
from research.station.decision_overlap import compare
from research.station.decision_sources import addresses, source_pattern


def test_source_contract_requires_all_metadata() -> None:
    cell = ["0", "", "", "FM94_1", "412", "WMO-00012"]
    assert rules.classify(cell, 12) == ("numeric", 0)
    assert rules.classify(cell, 11) == ("unresolved", None)
    assert rules.classify([""] * 6, 12) == ("blank", None)
    assert rules.classify(["", *cell[1:]], 12) == ("unresolved", None)
    assert rules.classify(["0", "", "Q", *cell[3:]], 12) == ("unresolved", None)
    metar = ["-0.02", "", "", "FM15", "413", "ICAO-SBME"]
    assert rules.classify(metar, 12) == ("alternate", -20)
    assert rules.classify([*metar[:5], "WMO-00012"], 12) == ("unresolved", None)
    assert source_pattern([cell, metar, [""] * 6, ["1", "", "", "", "", ""]]) == "412/413/blank/unknown"


def test_exhaustive_four_rules_preserve_zeros_and_blanks() -> None:
    for a, b, o in product(product([0, 1, None], repeat=2), repeat=3):
        x, y, v = [list(q) * 2 for q in (a, b, o)]
        fields = [("blank" if z is None else "numeric", z) for z in v]

        def fill(u: list[int | None], w: list[int | None]) -> list[int | None]:
            return [w[i] if z is None else z for i, z in enumerate(u)]

        expected = [k for k, p in zip(rules.RULES, (x, y, fill(x, y), fill(y, x)), strict=True) if p == v]
        assert rules.compatible(x, y, fields) == expected


def test_only_confirmed_other_source_can_be_censored() -> None:
    a: list[int | None] = [1] * 4
    fields = [("alternate", 2)] * 4
    assert len(rules.compatible(a, a, fields)) == 4
    assert not rules.compatible(a, a, fields, False)
    assert not rules.compatible(a, a, [("unresolved", None)] * 4)


def test_one_choice_for_all_station_minutes_and_prior_only() -> None:
    inputs = [dict(pred={"flat": [n] * 4}) for n in (1, 2)]
    rows = [dict(inputs=inputs, fields=[("numeric", n)] * 4) for n in (1, 2)]
    assert not rules.option_sets(rows)
    ps = [dict(family="x", suffix="CCA", stamp=t, options=["original"]) for t in ("a", "a", "b")]
    counts = rules.forward(ps)
    assert counts["unseen"] == 2 and counts["correct"] == 1
    assert ps[-1]["forward"] == "original"


def test_rival_orders_are_distinct_nonempty_and_preserve_missingness() -> None:
    assert [len(set(rivals.orders(n))) for n in range(1, 5)] == [1, 4, 15, 64]
    frames = [dict(pred={"flat": x}) for x in ([None, 0, 2, None], [3, 4, 5, None])]
    assert rivals.replay(frames, "flat", (0, 1)) == [3, 0, 2, None]
    assert rivals.replay(frames, "flat", (1, 0)) == [3, 4, 5, None]
    with pytest.raises(ValueError):
        rivals.orders(5)


def test_equal_delay_and_unseen_group() -> None:
    gs = [dict(delay=95, fits_numeric=[True, False]), dict(delay=95, fits_numeric=[False, True])]
    for early in (True, False):
        assert timing.fit(gs, "delay", early)["best"] == 1
    assert timing.fit([], "delay")["total"] == 0


def test_address_requires_one_physical_row_and_preserves_line_number() -> None:
    r: dict[str, Any] = dict(sid=86695, stamp="t", source=[[["station", 4, 19], 0, 1, "numeric"]])
    assert addresses([r])[0] == {(4, 19): [("station", "t", 86695)]}
    r["source"].append([["station", 4, 20], 1, 1, "numeric"])
    with pytest.raises(ValueError):
        addresses([r])


def test_revisions_include_metadata_changes() -> None:
    a = ["0", "", "", "FM15", "413", "ICAO-SBME"]
    b = [*a[:2], "Q", *a[3:]]
    x = {"t": dict(fields=[a] * 4)}
    y = {"t": dict(fields=[b, a, a, a]), "late": dict(fields=[a] * 4)}
    result = compare(x, y)
    assert result["late_only"] == 1 and result["field_changes"] == {"0/413/413": 1}


def test_historical_secondary_is_not_a_primary_match() -> None:
    stamp = "202610100400"
    cell = [27315, 0, 90, 10000]
    rows = [[1, stamp, 9, [cell, cell]], [86971, stamp, None, [cell]]]
    c = dict(stamp=stamp, donor_record=dict(sid=1, values=[0, 0, 90000, 1000000]))
    r = history.compare(rows, c, dict(candidates=[], projected=[1, 86971]))
    assert r["historical_values_match"] and not r["historical_identity_match"]
    assert r["predicted_address_match"] is None
    assert history.compare(rows + rows, c, dict(candidates=[], projected=[1, 86971]))["status"].startswith("inconclusive")


def test_cross_capture_exclusions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from research.station.falsify_joint import CORE

    stamp = "202612202200"

    def load(folder: Path, pin: str, raw: Path) -> tuple[Any, ...]:
        rows = [
            dict(stamp=stamp, sid=s, variable=k, variants=[[1, 1, None, 0, 1 if s == 1 and pin == "b" else None]])
            for k in CORE
            for s in (1, 2, 3)
        ]
        return rows, ({(stamp, 2)} if pin == "b" else set()), {(stamp, 3): {("ISAI01", "SBBR")}}, dict(verified_header_families=[])

    monkeypatch.setattr(pilot, "load", load)
    out = tmp_path / "pool"
    pilot.run([("x", "a", "z"), ("y", "b", "w")], out)
    r = json.loads((out / "report.json").read_bytes())
    assert r["counts"]["paired"] == r["counts"]["singleton"] == r["cross_capture_conflict_station_minutes"] == 1
    assert not r["confirmatory_credit"]


def test_release_census_retains_unselected_413_and_checks_exact_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from io import BytesIO

    from research.station import decision_sources as source

    member = tarfile.TarInfo("GHCNh_A_2026.psv")
    cells = ["0", "", "", "FM94_1", "412", "WMO-00012"]
    other = ["1", "", "", "FM15", "413", "ICAO-SBME"]

    def line(hour: int, fields: list[str]) -> bytes:
        return ("|".join(["A", "a", f"2026-12-01T{hour:02}:00:00", *fields]) + "\n").encode()

    path = tmp_path / "fixture.tar"
    data = b"header\n" + line(0, other * 4) + line(1, other * 3 + cells)
    member.size = len(data)
    with tarfile.open(path, "w") as archive:
        archive.addfile(member, BytesIO(data))

    monkeypatch.setattr(source, "columns", lambda _: [3, 9, 15, 21])
    ref = [("A", "202612010100", 12)]
    d = tmp_path / "ok"
    d.mkdir()
    with tarfile.open(path) as archive:
        result = source.extract(archive, {(1, 3): ref}, set(), d)
    assert result["counts"]["413"] == result["counts"]["both"] == 1
    assert json.loads((d / "joined.json").read_bytes())[0]["line"] == 3
    with pytest.raises(ValueError, match="row identity"):
        with tarfile.open(path) as archive:
            source.extract(archive, {(1, 2): ref}, set(), tmp_path)


def test_historical_watch_ignores_unrelated_and_repeated_receipts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger = tmp_path / ".sigma-collect.json"
    ledger.write_text('{"files":{}}')
    updates: Iterator[dict[str, dict[str, Any]]] = iter([{"a": {}}, {"a": {}}, {"historical/file": {}}])

    def advance(_: int) -> None:
        ledger.write_text(json.dumps({"files": next(updates)}))

    paths = []

    def reconcile(*args: Path) -> None:
        path = args[-1]
        paths.append(path)
        path.write_text(json.dumps({"counts": {"pending": int(len(paths) == 1)}}))

    monkeypatch.setattr(history.time, "sleep", advance)
    monkeypatch.setattr(history, "run", reconcile)
    history.watch(tmp_path, tmp_path, tmp_path, tmp_path, tmp_path / "output")
    assert [p.name for p in paths] == ["0000.json", "0001.json"]


def test_pressure_rejects_another_icao_before_reading_packets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from research.station import decision_overlap, falsify, falsify_cert, falsify_policy, falsify_proof, falsify_recovery

    cells = [["1", "", "", "FM15", "413", "ICAO-XXXX"]] * 3 + [["998", "", "", "FM94_1", "412", "WMO-86891"]]
    record = dict(stamp="t", sid=86891, fields=cells, station=decision_overlap.STATION)
    monkeypatch.setattr(falsify_recovery, "verified_bytes", lambda *_: b"")
    monkeypatch.setattr(falsify_proof, "checked", lambda *_: [record])
    monkeypatch.setattr(falsify, "frozen_report", lambda *_: {})
    monkeypatch.setattr(falsify_cert, "verified_rows", lambda *_: [record])
    monkeypatch.setattr(falsify_policy, "pair", lambda *_: ("pair", ({}, {})))
    with pytest.raises(ValueError, match="source pattern"):
        decision_overlap.pressure(tmp_path, tmp_path, tmp_path, tmp_path / "untrusted")
    assert not (tmp_path / "untrusted").exists()


def test_presence_cutoff_is_inclusive_and_preserves_alternate_sources() -> None:
    from research.station import decision_limits as screen

    def row(value: int | None, kind: str, actual: int | None) -> dict[str, Any]:
        return dict(pred=[value, 0, None, None], fields=[(kind, actual), ("numeric", 0), ("blank", None), ("blank", None)], code=9)

    rows = [row(-2, "blank", None), row(0, "numeric", 0), row(-3, "alternate", 9), row(None, "blank", None)]
    assert screen.limits(rows, 0) == (-2, 0, [(-2, False), (0, True)])
    for cut in (-1, 0):
        counts = screen.evaluate(rows, {0: cut})
        assert (counts["before"], counts["after"], counts["gained_code9"], counts["0/suppressed"]) == (3, 4, 1, 1)
    assert screen.evaluate(rows, {0: -2})["after"] == 3
    assert screen.evaluate(rows, {0: 1})["lost"] == 1
    assert screen.evaluate([row(None, "numeric", 2)], {0: 0})["numeric_conflicts"] == 1
    with pytest.raises(ValueError, match="unexpected screening"):
        screen.certificate(rows, {0: 1, 3: 0}, [], "bad")


def test_recovered_roster_fails_on_order_width_donor_or_missing_value() -> None:
    from copy import deepcopy

    from research.station.decision_recovered import STAMP, validate

    roster = list(range(80000, 80011))
    rows: list[Any] = [[sid, STAMP, 9, [[27315, 0, None, 10000], [0] * 4]] for sid in roster]
    choice = dict(
        roster=roster,
        predictions=[
            dict(position=2 * j + 1, origin=j + 1, sid=roster[2 * j], donor=roster[j], values=[0, 0, None, 1000000]) for j in range(6)
        ],
    )
    validate(rows, choice)
    with pytest.raises(ValueError, match="roster"):
        validate(rows[::-1], choice)
    bad = deepcopy(rows)
    bad[-1][3].pop()
    with pytest.raises(ValueError, match="width"):
        validate(bad, choice)
    bad = deepcopy(rows)
    bad[5][3][0][2] = 0
    with pytest.raises(ValueError, match="quartet"):
        validate(bad, choice)
    changed: dict[str, Any] = deepcopy(choice)
    changed["predictions"][5]["donor"] = roster[-1]
    with pytest.raises(ValueError, match="positional"):
        validate(rows, changed)


@pytest.mark.parametrize(
    ("published", "expected"),
    [(1, (True, False)), (2, (False, True)), (3, (False, False))],
)
def test_rival_scores_keep_counterexamples_and_failures(published: int, expected: tuple[bool, bool]) -> None:
    fields = [("numeric", published), ("blank", None), ("blank", None), ("blank", None)]
    assert rivals.outcomes([1, None, None, None], [2, None, None, None], fields) == {"numeric": expected, "exact": expected}
    fields[0] = ("alternate", published)
    assert rivals.outcomes([1, None, None, None], [2, None, None, None], fields)["numeric"] == (True, True)


def test_delay_lookup_can_outperform_constant_correction(tmp_path: Path) -> None:
    path = tmp_path / "Delay.lean"
    result = timing.delay_certificate([(5, [False, True, False]), (8, [True, False]), (9, [True])], path)
    assert result["best_delay_function"] == 4
    assert result["always_correction"] == 3
    assert result["original_first_delays"] == [5]


def test_pooled_inventory_rejects_changed_index_extra_missing_or_linked_files(tmp_path: Path) -> None:
    from hashlib import sha256, sha512

    index = tmp_path / "index.csv"
    index.write_bytes(b"index")
    raw = tmp_path / "first.bin"
    manifest = dict(index_sha256=sha256(b"index").hexdigest(), payloads=[dict(file=raw.name, sha512=sha512(b"raw").hexdigest())])
    with pytest.raises(ValueError, match="inventory"):
        pilot.check_inventory(tmp_path, manifest)
    raw.write_bytes(b"raw")
    pilot.check_inventory(tmp_path, manifest)
    extra = tmp_path / "second.bin"
    raw.rename(extra)
    raw.symlink_to(extra)
    with pytest.raises(ValueError, match="inventory"):
        pilot.check_inventory(tmp_path, manifest)
    extra.rename(tmp_path / "other")
    with pytest.raises(ValueError, match="inventory"):
        pilot.check_inventory(tmp_path, manifest)
    index.write_bytes(b"changed")
    with pytest.raises(ValueError, match="index digest"):
        pilot.check_inventory(tmp_path, manifest)


def test_additional_rows_require_unchanged_unique_overlap() -> None:
    from research.station.decision_limits import additional_rows

    old = dict(stamp="t", sid=1, fields=[("blank", None)])
    new = dict(old, sid=2)
    assert additional_rows([old], [new, old]) == [new]
    for late in ([new], [dict(old, fields=[("numeric", 0)])], [old, old]):
        with pytest.raises(ValueError):
            additional_rows([old], late)
