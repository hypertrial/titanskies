"""Focused standalone reader regression checks."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
DATA = HERE.parents[2] / "titanskies-data" / "station-audit"
FILES = ("18_GHCNh_LGM00026544_2026.psv", "packet.csv", "packet.tsv")


@pytest.fixture
def staged(tmp_path):
    if not all((DATA / name).is_file() for name in FILES):
        pytest.skip("retained witness extracts unavailable")
    for i, name in enumerate(FILES):
        (tmp_path / f"{i}.raw").write_bytes((DATA / name).read_bytes())
    (tmp_path / "primary.py").write_bytes((HERE / "report_primary.py").read_bytes())
    (tmp_path / "secondary.py").write_bytes(
        (HERE / "witness_reader.py").read_bytes() + b"\n" + (HERE / "report_secondary.py").read_bytes() + b"\nemit(read)\n"
    )
    return tmp_path


def run(folder, program):
    return subprocess.run([sys.executable, "-I", "-B", "-S", program], cwd=folder, capture_output=True, check=False)


def test_real_pinned_pair(staged):
    primary = run(staged, "primary.py")
    secondary = run(staged, "secondary.py")
    assert primary.returncode == secondary.returncode == 0, (primary.stderr, secondary.stderr)
    assert len(json.loads(primary.stdout)) == 3
    assert json.loads(primary.stdout) == json.loads(secondary.stdout)


def test_wrong_anchor_refused(staged):
    path = staged / "2.raw"
    original = path.read_bytes()
    changed = original.replace(b"\t911\t13356820\t234\n", b"\t911\t13356821\t234\n")
    assert changed != original
    path.write_bytes(changed)
    assert run(staged, "primary.py").returncode != 0
    assert run(staged, "secondary.py").returncode != 0


def test_primary_rejects_unaligned_and_long_records(staged):
    path = staged / "1.raw"
    with path.open("ab") as stream:
        stream.write(b"x" * 65537 + b"\n")
    assert run(staged, "primary.py").returncode != 0


def test_primary_streams_many_compact_rows(staged):
    before = run(staged, "primary.py")
    assert before.returncode == 0
    with (staged / "1.raw").open("ab") as packet, (staged / "2.raw").open("ab") as location:
        packet.write(b"0,0,0,0,0,0,0,0,0,0,0\n" * 30000)
        location.write(b"a\t0\t0\t0\t0\n" * 30000)
    after = run(staged, "primary.py")
    assert after.returncode == 0, after.stderr
    assert json.loads(after.stdout) == json.loads(before.stdout)
