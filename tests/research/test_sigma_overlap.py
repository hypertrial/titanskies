"""Regression cases for raw and processed receiver evidence."""

import subprocess

import pytest
from research.station.sigma_bridge import classify, iem_vector
from research.station.sigma_overlap import frames, scaled, triple


def test_receiver():
    v = iem_vector({"tmpf": "32.036", "sknt": "1.1663067", "drct": "4.0"})
    assert v == (20, 600, 4000)
    assert iem_vector({"tmpf": "32.037", "sknt": "1.1663067", "drct": "4.0"}) is None
    assert classify({(v, None)}, v) == "unresolved"
    assert classify({(v, v)}, v) == "both"
    assert classify({(v, v), (v, None)}, v) == "unresolved"
    assert classify({(v, (0, 0, 0))}, v) == "primary"
    assert triple([0] * 11 + [27317, -1, 4], True) is None
    with pytest.raises(ValueError):
        scaled("0.0015", 1000)


def test_bad_envelope():
    with pytest.raises(ValueError):
        list(frames(b"ISND11 UMRR 191900\r\r\nBUFR\x00\x00\x0c\x047777"))


def test_kernel_rejects_changed_code_and_station(tmp_path):
    # Synthetic 82-bit slice. Change only the 0-08-023 bits, then only the target.
    def word(code):
        return ((2038 << 70) | (code << 64) | (4 << 41) | (6 << 29) | (27317 << 13) | 63) << 4

    src = tmp_path / "Check.lean"
    src.write_text(
        "import SigmaOverlap\nopen SigmaOverlap\n"
        + f"example : witness 2 26229 26422 {word(9)} 4 20 600 4000 = true := by decide +kernel\n"
        + f"example : witness 2 26229 26422 {word(10)} 4 20 600 4000 = false := by decide +kernel\n"
        + f"example : witness 2 26429 26422 {word(9)} 4 20 600 4000 = false := by decide +kernel\n"
    )
    subprocess.run(["lake", "env", "lean", str(src)], cwd="lean", check=True)
