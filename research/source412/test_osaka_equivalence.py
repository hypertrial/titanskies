import hashlib
import importlib.util
import io
import sys
import tarfile
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("osaka_equivalence", Path(__file__).with_name("osaka_equivalence.py"))
module = importlib.util.module_from_spec(spec)

sys.modules[spec.name] = module
spec.loader.exec_module(module)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def sample(tmp_path):
    header = b"STATION,Station_name,DATE,total_precipitation_Measurement_Code,total_precipitation\n"
    lines = [f"JAM00047772,OSAKA,2026-09-{i:02},3,{i}.5\n".encode() for i in range(1, 31)]
    member = header + b"".join(lines)
    archive = tmp_path / "archive.tar.gz"
    with tarfile.open(archive, "w:gz") as out:
        item = tarfile.TarInfo(module.MEMBER)
        item.size = len(member)
        out.addfile(item, io.BytesIO(member))
    annual = tmp_path / "annual.csv"
    annual.write_bytes(member.replace(b"\n", b"\r\n") + b"JAM00047772,OSAKA,2026-10-01,3,1\r\n")
    reported = tmp_path / "reported.csv"
    reported_bytes = b"day,count,ssod\n" + b"".join(f"2026-09-{i:02},3,{i * 1000 + 500}\n".encode() for i in range(1, 31))
    reported.write_bytes(reported_bytes)
    archive_bytes = archive.read_bytes()
    pins = module.Pins(len(archive_bytes), digest(archive_bytes), digest(b"".join(lines)), digest(reported_bytes))
    return archive, annual, reported, pins, member


def test_scoped_equivalence_and_no_claim_of_full_identity(tmp_path):
    archive, annual, reported, pins, _ = sample(tmp_path)
    result = module.verify(archive, annual, reported, pins=pins)
    assert result["rows"] == 30
    assert result["scope"] == "osaka_september_2026_rows"
    assert result["whole_file_identity"] is False
    assert result["independent_review"] == "not_established"
    assert result["annual_sha256"] == digest(annual.read_bytes())


def test_changed_archive_is_rejected_before_parsing(tmp_path):
    archive, annual, reported, pins, _ = sample(tmp_path)
    archive.write_bytes(b"x" * pins.archive_size)
    with pytest.raises(ValueError, match="archive digest"):
        module.verify(archive, annual, reported, pins=pins)
    archive.write_bytes(b"x")
    with pytest.raises(ValueError, match="archive size"):
        module.verify(archive, annual, reported, pins=pins)


def test_changed_september_and_header_are_rejected(tmp_path):
    archive, annual, reported, pins, _ = sample(tmp_path)
    original = annual.read_bytes()
    annual.write_bytes(original.replace(b"2026-09-10,3,10.5", b"2026-09-10,3,10.6"))
    with pytest.raises(ValueError, match="rows differ"):
        module.verify(archive, annual, reported, pins=pins)
    annual.write_bytes(original.replace(b"total_precipitation,", b"wrong,", 1).replace(b"total_precipitation\r", b"wrong\r", 1))
    with pytest.raises(ValueError, match="header"):
        module.verify(archive, annual, reported, pins=pins)


@pytest.mark.parametrize("bad", ["missing", "duplicate", "reordered", "other_station"])
def test_date_and_station_controls(tmp_path, bad):
    archive, annual, reported, pins, _ = sample(tmp_path)
    lines = annual.read_bytes().splitlines(keepends=True)
    if bad == "missing":
        del lines[3]
    elif bad == "duplicate":
        lines[3] = lines[2]
    elif bad == "reordered":
        lines[2], lines[3] = lines[3], lines[2]
    else:
        lines[3] = lines[3].replace(b"OSAKA", b"OTHER")
    annual.write_bytes(b"".join(lines))
    with pytest.raises(ValueError):
        module.verify(archive, annual, reported, pins=pins)


def test_reported_pin_and_field_comparison(tmp_path):
    archive, annual, reported, pins, _ = sample(tmp_path)
    changed = reported.read_bytes().replace(b"2026-09-10,3,10500", b"2026-09-10,3,10501")
    reported.write_bytes(changed)
    with pytest.raises(ValueError, match="reported data digest"):
        module.verify(archive, annual, reported, pins=pins)
    pins = module.Pins(pins.archive_size, pins.archive_sha256, pins.september_sha256, digest(changed))
    with pytest.raises(ValueError, match="precipitation differs"):
        module.verify(archive, annual, reported, pins=pins)


def test_reject_duplicate_and_nonregular_target_members(tmp_path):
    archive, annual, reported, _, member = sample(tmp_path)
    for link in (False, True):
        with tarfile.open(archive, "w:gz") as out:
            item = tarfile.TarInfo(module.MEMBER)
            item.size = len(member)
            out.addfile(item, io.BytesIO(member))
            duplicate = tarfile.TarInfo(module.MEMBER)
            if link:
                duplicate.type = tarfile.SYMTYPE
                duplicate.linkname = "elsewhere"
            else:
                duplicate.size = len(member)
            out.addfile(duplicate, None if link else io.BytesIO(member))
        data = archive.read_bytes()
        pins = module.Pins(len(data), digest(data), "a" * 64, digest(reported.read_bytes()))
        with pytest.raises(ValueError, match="invalid or duplicate"):
            module.verify(archive, annual, reported, pins=pins)


def test_reject_oversized_member_and_symlink_input(tmp_path, monkeypatch):
    archive, annual, reported, pins, _ = sample(tmp_path)
    monkeypatch.setattr(module, "MAX_MEMBER", 10)
    with pytest.raises(ValueError, match="member"):
        module.verify(archive, annual, reported, pins=pins)
    link = tmp_path / "link"
    link.symlink_to(archive)
    with pytest.raises(OSError):
        module.verify(link, annual, reported, pins=pins)


def test_reported_short_row_is_rejected(tmp_path):
    archive, annual, reported, pins, _ = sample(tmp_path)
    changed = reported.read_bytes().replace(b"2026-09-10,3,10500", b"2026-09-10,3")
    reported.write_bytes(changed)
    pins = module.Pins(pins.archive_size, pins.archive_sha256, pins.september_sha256, digest(changed))
    with pytest.raises(ValueError, match="invalid reported quantity"):
        module.verify(archive, annual, reported, pins=pins)


def test_september_digest_checks_all_fields(tmp_path):
    archive, annual, reported, pins, member = sample(tmp_path)
    changed = member.replace(b"2026-09-10,3,10.5", b"2026-09-10,3,10.50")
    with tarfile.open(archive, "w:gz") as out:
        item = tarfile.TarInfo(module.MEMBER)
        item.size = len(changed)
        out.addfile(item, io.BytesIO(changed))
    archive_bytes = archive.read_bytes()
    forged = module.Pins(len(archive_bytes), digest(archive_bytes), pins.september_sha256, pins.reported_sha256)
    with pytest.raises(ValueError, match="historical September digest"):
        module.verify(archive, annual, reported, pins=forged)
