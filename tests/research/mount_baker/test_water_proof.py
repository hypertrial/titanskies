import struct

import pytest
from research.mount_baker import water_fortran, water_proof


def bits(value):
    return struct.unpack(">I", struct.pack(">f", value))[0]


def trace(label, values):
    return f"{label} -1 " + " ".join(f"{bits(value):08X}" for value in values)


@pytest.mark.parametrize("pre, cap, post, depth, rate", [(10, 10, 10, 1, 0), (10, 8, 8, 0.8, 2 / 3600)])
def test_trace_and_lean(pre, cap, post, depth, rate):
    before = trace("IN", [pre, cap, 3600, 1, 0, 0, 0, 10, 0, 0, 0])
    after = trace("OUT", [post, cap, 3600, depth, rate, 0, 0, post, 0, 0, 0])
    overflow = struct.unpack(">f", struct.pack(">f", struct.unpack(">f", struct.pack(">f", rate))[0] * 3600))[0]
    line = water_proof.check_trace(before, after, cap, overflow, post)
    water_proof.check_lean([line])
    tokens = after.split()
    tokens[5] = f"{int(tokens[5], 16) + 1:08X}"
    with pytest.raises(ValueError, match="Fortran differs"):
        water_proof.check_trace(before, " ".join(tokens), cap, overflow, post)


def test_prove():
    water_proof.prove()


def test_lean_rejects_bad_inputs_and_unphysical_traces():
    water_proof.check_lean(["10 8 10 10 8 8 8 2 0", "10 10 10 10 10 10 10 0 0"])
    for line in ("10 8 10 11 8 8 8 2 0", "10 8 1 10 0 8 8 2 0", "bad input", ""):
        with pytest.raises((ValueError, EOFError)):
            water_proof.check_lean([line])
    with pytest.raises(ValueError, match="Empty trace"):
        water_proof.check_lean([])


def test_source_guard_and_instrumentation():
    source = "! header\n" + "\n".join(water_proof.CAP) + "\n! footer\n"
    assert water_proof.cap_lines(source) == (1, 13)
    instrumented = water_fortran.instrument(source)
    assert instrumented.index("'IN'") < instrumented.index(water_proof.CAP[0])
    assert instrumented.index("'OUT'") > instrumented.index(water_proof.CAP[-1])
    for modified in (source.replace("snice(0)=snice(0)-snoflow", "snice(0)=snice(0)+snoflow"), source + source):
        with pytest.raises(ValueError):
            water_fortran.instrument(modified)


def test_malformed_trace_rejected():
    with pytest.raises(ValueError, match="Malformed"):
        water_proof.check_trace("IN -1", "OUT -1", 10, 0, 10)


def test_volume_and_water_budget():
    from research.mount_baker.verify_water import volume_line

    water_proof.check_lean([volume_line([(1.25, 1000), (0.75, 1000)], 2), "B 5000 2 5000 2 0"])
    for line in (volume_line([(1, 1000)], 2), "V 1 1 1 500", "V 1 1 1", "V 1 0", "B 5000 3 5000 2 0"):
        with pytest.raises(ValueError):
            water_proof.check_lean([line])


def test_reject_unknown_fortran_source(tmp_path):
    path = tmp_path / "physics.F"
    path.write_text("! different source")
    with pytest.raises(ValueError, match="unmodified"):
        water_fortran.build(path, tmp_path)
