import pytest
from research.station.sigma_independent import IDS, bits, decode


def put(frame, offset, width, value):
    for i in range(width):
        mask = 1 << (7 - (offset + i) % 8)
        byte = (offset + i) // 8
        frame[byte] = (frame[byte] & ~mask) | (mask if value & (1 << (width - i - 1)) else 0)


def fixture():
    frame = bytearray(8490)
    frame[:16] = bytes.fromhex("4255465200212a040000160000ec0000")
    frame[17:26] = bytes.fromhex("00000000100007ea0c")
    frame[26:28] = bytes((16, 0))
    frame[28:44] = bytes.fromhex("000000000a00001a80c760000020fe00")
    for i, sid in enumerate(IDS):
        a = 352 + i * 2597
        for offset, width, val in (
            (0, 7, sid // 1000),
            (7, 10, sid % 1000),
            (179, 12, 2026),
            (191, 4, 12),
            (195, 6, 16),
            (201, 5, 0),
            (206, 6, 0),
            (2482, 12, 2038),
            (2494, 6, 9),
            (2514, 9, 127),
            (2523, 12, 301),
            (2558, 6, 63),
        ):
            put(frame, a + offset, width, val)
    put(frame, 352 + 26 * 2597, 46, 0x37373737)
    return frame


def test_unaligned_bits_and_bounds():
    assert bits(bytes([0b10110100, 0b11000000]), 3, 7) == 0b1010011
    with pytest.raises(ValueError):
        bits(b"\x00", 7, 2)


def test_valid_frame_and_wind_mutation():
    frame = fixture()
    assert decode(frame)[2] == (IDS[2], 301, 127)
    put(frame, 352 + 2 * 2597 + 2523, 12, 302)
    assert decode(frame)[2] == (IDS[2], 302, 127)


@pytest.mark.parametrize(
    "offset,width,value", [(0, 8, 0), (352, 7, 25), (352 + 2494, 6, 8), (352 + 2558, 6, 0), (352 + 195, 6, 17), (352 + 26 * 2597, 46, 0)]
)
def test_guard_mutations_rejected(offset, width, value):
    frame = fixture()
    put(frame, offset, width, value)
    assert decode(frame) is None


def test_replay_rejects_wind_and_hash_mutations(tmp_path):
    import csv
    import hashlib

    from research.station.sigma_independent import run

    inputs, results = tmp_path / "inputs", tmp_path / "results"
    inputs.mkdir()
    results.mkdir()
    frame = fixture()
    frame_sha = hashlib.sha256(frame).hexdigest()
    container_sha = frame_sha
    (inputs / "2026121600.bufr").write_bytes(frame)
    with (results / "inventory.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=["status", "sha", "container", "offset"])
        writer.writeheader()
        writer.writerow(dict(status="decoded", sha=frame_sha, container="2026121600-" + container_sha, offset=0))
    with (results / "cases.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=["sha", "wind", "origin_pos", "donor", "code", "occurrence", "obs"])
        writer.writeheader()
        writer.writerow(
            dict(sha=frame_sha, wind="match", origin_pos=1, donor=IDS[0], code=9, occurrence=2, obs="(None, 30100, 127000, None)")
        )
    assert run(tmp_path, results)["matched_rows"] == 1
    frame[0] ^= 1
    (inputs / "2026121600.bufr").write_bytes(frame)
    with pytest.raises(ValueError, match="container hash"):
        run(tmp_path, results)
    (inputs / "2026121600.bufr").write_bytes(fixture())
    path = results / "cases.csv"
    path.write_text(path.read_text().replace("30100", "30200"))
    with pytest.raises(ValueError, match="wind disagreement"):
        run(tmp_path, results)
