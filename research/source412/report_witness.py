"""Frozen three-row Table 2 inputs for the Bettong report comparison API."""

import hashlib
from pathlib import Path

from bettong.canonical import canonical_json_bytes

_INPUTS = (
    ("18_GHCNh_LGM00026544_2026.psv", "72802d27363af3e22ea3b728689b289baa300ea590aa4b2a66973cb1128203ba"),
    ("packet.csv", "47ad52837d58508804c42278ca9874e46f5fd9fc33d3e4dfe1db0204dba44fe0"),
    ("packet.tsv", "6e27c0bd8b11cc73fd706b171ec787d7324a6bbf1010de425cb3070d0b52e245"),
)
_TIME = "2026-07-01T00:00:00"
_LOCATORS = (
    f"18_GHCNh_LGM00026544_2026.psv|STATION=LGM00026544|DATE={_TIME}",
    "gdas.adpsfc.t00z.20260701.bufr|message=14617704|subset=911|start=13356820|size=234|row=57125",
    "gdas.adpsfc.t00z.20260701.bufr|message=14617704|subset=913|start=13357288|size=234|row=57127",
)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def readers() -> tuple[bytes, bytes]:
    """Supply separately reviewed scripts without opening an investigation store."""
    here = Path(__file__).parent
    return (
        (here / "report_primary.py").read_bytes(),
        (here / "witness_reader.py").read_bytes() + b"\n" + (here / "report_secondary.py").read_bytes() + b"\nemit(read)\n",
    )


def inputs(folder: Path) -> tuple[bytes, tuple[bytes, ...], tuple[bytes, bytes]]:
    """Return canonical contract, frozen source bytes, and two standalone readers."""
    sources = tuple((folder / name).read_bytes() for name, _ in _INPUTS)
    if any(_digest(data) != pin for data, (_, pin) in zip(sources, _INPUTS, strict=True)):
        raise ValueError("Source differs from frozen witness")
    programs = readers()
    station_scale = [[10, 0, 1]] * 4
    packet_scale = [[1, -27315, 10], [1, 0, 1], [1, 0, 10], [1, 0, 10]]
    frame = []
    for station, locator, rules in zip(("26544", "26346", "26544"), _LOCATORS, (station_scale, packet_scale, packet_scale), strict=True):
        subject = f"WMO-{station}@{_TIME}"
        frame.append([f"{subject}|{locator}", subject, locator, rules])
    contract = {
        "schema": "bettong.reports.lean/1",
        "investigation": "source412-table2",
        "edition": "GHCNh-2026-12-18",
        "sources": [[name, pin, len(data)] for (name, pin), data in zip(_INPUTS, sources, strict=True)],
        "readers": [_digest(reader) for reader in programs],
        "frame": frame,
        "names": ["temperature", "wind_speed", "station_level_pressure", "sea_level_pressure"],
        "units": ["0.1 C", "0.1 m/s", "0.1 hPa", "0.1 hPa"],
        "fields": 3,
    }
    return canonical_json_bytes(contract), sources, programs
