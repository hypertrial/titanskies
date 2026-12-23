"""Boundary checks for the independent frozen-message scan."""

import eccodes as ec
import pytest
from research.station.falsify_bufr import empty_envelopes, frames, number


def frame(payload=b""):
    size = 12 + len(payload)
    return b"BUFR" + size.to_bytes(3, "big") + b"\x04" + payload + b"7777"


def test_scanner_skips_magic_inside_valid_payload_and_keeps_correction():
    a = frame(b"BUFR\x00\x00\x00garbage\x01\r\r\n")
    b = frame()
    data = b"\x01\r\r\nISXX01 EGRR 010000 CCA\r\r\n" + a + b"\x01\r\r\nISXX01 EGRR 010100\r\r\n" + b
    found = list(frames(data))
    assert [(h, f) for _, h, f in found] == [("ISXX01 EGRR 010000 CCA", a), ("ISXX01 EGRR 010100", b)]


def test_scanner_reports_invalid_candidate():
    assert list(frames(b"BUFR\x00\x00\x05bad")) == [(0, "", None)]


def test_scaled_missing_and_exactness():
    assert number(ec.CODES_MISSING_DOUBLE, 100) is None
    assert number(273.15, 100) == 27315
    with pytest.raises(ValueError):
        number(1.234, 100)


def test_scanner_accepts_extra_crlf_after_header():
    payload = frame()
    data = b"\x01\r\r\nISND11 UMRR 190800\r\r\n\r\n" + payload
    assert list(frames(data)) == [(len(data) - len(payload), "ISND11 UMRR 190800", payload)]


def test_empty_envelopes_skip_delimiters_inside_payload():
    start = b"\x01\r\r\n"
    data = start + b"empty" + start + frame(start + b"embedded") + start + b"empty"
    assert empty_envelopes(data) == 2


def test_contiguous_messages_share_only_their_own_envelope_header():
    a, b = frame(), frame(b"data")
    envelope = b"\x01\r\r\nISXX01 EGRR 010000 CCA\r\r\n"
    msgs = list(frames(envelope + a + b + b"\x01\r\r\nbroken\r\r\n" + a))
    assert [h for _, h, _ in msgs] == ["ISXX01 EGRR 010000 CCA", "ISXX01 EGRR 010000 CCA", ""]
