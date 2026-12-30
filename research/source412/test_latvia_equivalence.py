"""Synthetic historical and fresh source comparisons, with no network access."""

import copy
import hashlib
import importlib
import json
import struct
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote_plus

import pytest

sys.path.insert(0, str(Path(__file__).parent))
equiv = importlib.import_module("latvia_equivalence")


def encoded(value):
    return json.dumps(value, separators=(",", ":")).encode()


@pytest.fixture
def sources(tmp_path, monkeypatch):
    historical = tmp_path / "historical"
    historical.mkdir()
    root = tmp_path / "fresh"
    root.mkdir(mode=0o700)
    original = root / "titanskies-data/station-audit"
    original.mkdir(parents=True, mode=0o700)
    attempts = root / "attempts"
    attempts.mkdir(mode=0o700)
    ledger = tmp_path / "retrieval.csv"
    ledger.write_text("synthetic")
    pin = "b" * 64
    rows = []
    for i in range(39):
        start = date(2026, 3, 29) + timedelta(days=7 * i)
        end = min(start + timedelta(days=7), date(2026, 12, 22))
        sql = (
            'SELECT * FROM "339f73e4-20cf-4cea-be65-dcfd4b3b742c" '
            "WHERE \"ABBREVIATION\" IN ('PRSS','TDRY','WNS10') "
            f"AND \"DATETIME\" >= '{start}' AND \"DATETIME\" < '{end}' "
            'ORDER BY "DATETIME","STATION_ID","ABBREVIATION" LIMIT 60000'
        )
        url = "https://data.gov.lv/dati/api/3/action/datastore_search_sql?sql=" + quote_plus(sql)
        name = f"lv-{start}.json"
        record = {"STATION_ID": "A", "DATETIME": f"{start}T01:00:00", "ABBREVIATION": "TDRY", "VALUE": 1.25, "_id": i}
        data = encoded({"success": True, "result": {"sql": sql, "records": [record]}})
        (historical / name).write_bytes(data)
        (original / name).write_bytes(data)
        (original / name).chmod(0o600)
        digest = hashlib.sha256(data).hexdigest()
        row = dict(source="Latvia", file=name, bytes=str(len(data)), sha256=digest, locator=url, detail="1 records")
        rows.append(row)
        receipt = dict(
            schema="source412.acquisition-attempt/1",
            id=f"{i:032x}",
            source="Latvia",
            file=name,
            status="verified",
            actual_bytes=len(data),
            actual_sha256=digest,
            expected_bytes=len(data),
            expected_sha256=digest,
            ledger_sha256=pin,
            provider_url=url,
            http_status=200,
            range=None,
        )
        p = attempts / (receipt["id"] + ".json")
        p.write_bytes(encoded(receipt))
        p.chmod(0o600)
    monkeypatch.setattr(equiv.inventory, "LEDGER_SHA256", pin)
    monkeypatch.setattr(equiv.inventory, "load_ledger", lambda _: copy.deepcopy(rows))
    return historical, root, ledger, rows


def test_identical_sources_are_verified(sources):
    historical, root, ledger, _ = sources
    result = equiv.compare(historical, root, ledger)
    assert result["complete"] is True
    assert all(week["status"] == "byte_identical" for week in result["weeks"])


def change_fresh(sources, mutate):
    historical, root, _, rows = sources
    name = rows[0]["file"]
    data = json.loads((historical / name).read_bytes())
    mutate(data)
    raw = encoded(data)
    receipt_path = root / "attempts" / ("0" * 32 + ".json")
    receipt = json.loads(receipt_path.read_text())
    receipt.update(status="mismatch", actual_bytes=len(raw), actual_sha256=hashlib.sha256(raw).hexdigest(), quarantine="0" * 32 + ".part")
    receipt_path.write_bytes(encoded(receipt))
    (root / "attempts" / receipt["quarantine"]).write_bytes(raw)
    (root / "attempts" / receipt["quarantine"]).chmod(0o600)


@pytest.mark.parametrize("fault", ["missing_historical", "altered_historical", "missing_receipt", "missing_fresh"])
def test_missing_or_unpinned_inputs_are_refused(sources, fault):
    historical, root, ledger, rows = sources
    name = rows[0]["file"]
    if fault in ("missing_historical", "altered_historical"):
        change_fresh(sources, lambda data: data["result"]["records"][0].update(VALUE=2))
    if fault == "missing_historical":
        (historical / name).unlink()
    elif fault == "altered_historical":
        (historical / name).write_text("{}")
    elif fault == "missing_receipt":
        (root / "attempts" / ("0" * 32 + ".json")).unlink()
    else:
        (root / "titanskies-data/station-audit" / name).unlink()
    try:
        result = equiv.compare(historical, root, ledger)
    except (OSError, ValueError):
        return
    assert result["complete"] is False


@pytest.mark.parametrize("field,value", [("VALUE", 1.26), ("VALUE", None), ("STATION_ID", "B"), ("ABBREVIATION", "PRSS")])
def test_changed_observation_never_equivalent(sources, field, value):
    change_fresh(sources, lambda data: data["result"]["records"][0].update({field: value}))
    historical, root, ledger, _ = sources
    result = equiv.compare(historical, root, ledger)
    assert not result["complete"]
    assert result["weeks"][0]["status"] == "different"


def test_duplicate_rows_are_rejected(sources):
    change_fresh(sources, lambda data: data["result"]["records"].append(data["result"]["records"][0]))
    historical, root, ledger, _ = sources
    with pytest.raises(ValueError):
        equiv.compare(historical, root, ledger)


def test_wrong_sql_is_rejected(sources):
    change_fresh(sources, lambda data: data["result"].update(sql="SELECT 1"))
    historical, root, ledger, _ = sources
    with pytest.raises(ValueError):
        equiv.compare(historical, root, ledger)


def test_changed_receipt_is_rejected(sources):
    historical, root, ledger, _ = sources
    receipt = root / "attempts" / ("0" * 32 + ".json")
    obj = json.loads(receipt.read_text())
    obj["provider_url"] = "https://bad.example/"
    receipt.write_bytes(encoded(obj))
    with pytest.raises(ValueError):
        equiv.compare(historical, root, ledger)


def test_changed_provider_row_id_preserves_observations(sources):
    change_fresh(sources, lambda data: data["result"]["records"][0].update(_id=123456))
    historical, root, ledger, _ = sources
    result = equiv.compare(historical, root, ledger)
    assert result["complete"] is True
    assert result["weeks"][0]["status"] == "equivalent"
    assert result["independent_review"] == "not_established"


def test_added_metadata_is_reported_as_difference(sources):
    change_fresh(sources, lambda data: data.update(provider_version="new"))
    historical, root, ledger, _ = sources
    assert not equiv.compare(historical, root, ledger)["complete"]


def test_missing_week_in_inventory_is_rejected(sources):
    historical, root, ledger, rows = sources
    rows.pop()
    with pytest.raises(ValueError):
        equiv.compare(historical, root, ledger)


def test_symlink_member_in_historical_zip_cannot_establish_equivalence(sources, tmp_path):
    historical, root, ledger, rows = sources
    change_fresh(sources, lambda data: data["result"]["records"][0].update(VALUE=2))
    archive_path = tmp_path / "history.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        info = zipfile.ZipInfo("evidence/" + rows[0]["file"])
        info.create_system = 3
        info.external_attr = 0o120777 << 16
        archive.writestr(info, (historical / rows[0]["file"]).read_bytes())
    result = equiv.compare(archive_path, root, ledger)
    assert not result["complete"]


@pytest.mark.parametrize("count,size", [(10001, 0), (1, 2 * 1024 * 1024 + 1), (65535, 0)])
def test_oversized_zip_directory_is_refused_before_zipfile_reads_it(sources, tmp_path, monkeypatch, count, size):
    historical, root, ledger, _ = sources
    change_fresh(sources, lambda data: data["result"]["records"][0].update(VALUE=2))
    archive_path = tmp_path / "oversized.zip"
    archive_path.write_bytes(struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, count, count, size, 0, 0))
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(True)
        raise AssertionError("unsafe ZIP reached parser")

    monkeypatch.setattr(equiv.zipfile, "ZipFile", forbidden)
    result = equiv.compare(archive_path, root, ledger)
    assert not result["complete"]
    assert calls == []


def test_deflated_station_package_with_unrelated_members(sources, tmp_path):
    historical, root, ledger, rows = sources
    change_fresh(sources, lambda data: data["result"]["records"][0].update(_id=123456))
    archive_path = tmp_path / "history.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("evidence/", b"")
        archive.writestr("other/notes.txt", b"unrelated")
        archive.writestr("evidence/" + rows[0]["file"], (historical / rows[0]["file"]).read_bytes())
    result = equiv.compare(archive_path, root, ledger)
    assert result["complete"] is True
    assert result["weeks"][0]["status"] == "equivalent"


def test_unsupported_target_compression_is_refused(sources, tmp_path):
    historical, root, ledger, rows = sources
    change_fresh(sources, lambda data: data["result"]["records"][0].update(_id=123456))
    archive_path = tmp_path / "history.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_BZIP2) as archive:
        archive.writestr("evidence/" + rows[0]["file"], (historical / rows[0]["file"]).read_bytes())
    result = equiv.compare(archive_path, root, ledger)
    assert result["complete"] is False
    assert result["weeks"][0]["status"] == "missing_historical"


def test_forged_low_zip_directory_count_rejected_before_zipfile(sources, tmp_path, monkeypatch):
    historical, root, ledger, rows = sources
    change_fresh(sources, lambda data: data["result"]["records"][0].update(_id=123456))
    archive_path = tmp_path / "history.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("other.txt", b"other")
        archive.writestr("evidence/" + rows[0]["file"], (historical / rows[0]["file"]).read_bytes())
    raw = bytearray(archive_path.read_bytes())
    offset = raw.rfind(b"PK\x05\x06")
    struct.pack_into("<HH", raw, offset + 8, 1, 1)
    archive_path.write_bytes(raw)
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(True)
        raise AssertionError("unsafe ZIP reached parser")

    monkeypatch.setattr(equiv.zipfile, "ZipFile", forbidden)
    result = equiv.compare(archive_path, root, ledger)
    assert result["complete"] is False
    assert calls == []
