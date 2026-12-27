"""Rebuild the two Table 2 comparisons from pinned, retained decoder extracts."""

import hashlib
import json
import sys
from fractions import Fraction
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as csv
from bettong.conversion import verify
from bettong.correspondence import compare

from . import witness_reader

INPUTS = {
    "18_GHCNh_LGM00026544_2026.psv": "72802d27363af3e22ea3b728689b289baa300ea590aa4b2a66973cb1128203ba",
    "packet.csv": "47ad52837d58508804c42278ca9874e46f5fd9fc33d3e4dfe1db0204dba44fe0",
    "packet.tsv": "6e27c0bd8b11cc73fd706b171ec787d7324a6bbf1010de425cb3070d0b52e245",
}
FIELDS = ("temperature", "wind_speed", "station_level_pressure", "sea_level_pressure")
FRAME = ("published", "57125", "57127")
# The station file uses C, m/s and hPa. The packet uses hundredths of
# kelvin, tenths of m/s and Pa. Compare all four fields in tenths.
PACKET_SCALE = ((1, -27315, 10), (1, 0, 1), (1, 0, 10), (1, 0, 10))
RULES = (("published", ((10, 0, 1),) * 4), ("57125", PACKET_SCALE), ("57127", PACKET_SCALE))


def snapshot(folder: Path) -> tuple[bytes, ...]:
    result = []
    for name, pin in INPUTS.items():
        with (folder / name).open("rb") as stream:
            data = stream.read(32 * 1024 * 1024 + 1)
        if hashlib.sha256(data).hexdigest() != pin:
            raise ValueError(f"Source differs from frozen witness: {name}")
        result.append(data)
    return tuple(result)


def exact(value: Fraction) -> int:
    if value.denominator != 1:
        raise ValueError("Inexact tenth")
    return value.numerator


def primary(station: bytes, packet: bytes, locations: bytes):
    columns = station.split(b"\n", 1)[0].decode().rstrip("\r").split("|")
    if len(columns) != len(set(columns)):
        raise ValueError("Duplicate column")
    table = csv.read_csv(
        pa.BufferReader(station),
        parse_options=csv.ParseOptions(delimiter="|", newlines_in_values=True),
        convert_options=csv.ConvertOptions(column_types=dict.fromkeys(columns, pa.string())),
    )
    (row,) = table.filter(
        pc.and_(
            pc.equal(table["STATION"], "LGM00026544"),
            pc.equal(table["DATE"], "2026-07-01T00:00:00"),
        )
    ).to_pylist()
    for field in FIELDS:
        if [
            row[f"{field}_{suffix}"] for suffix in ("Source_Station_ID", "Source_Code", "Report_Type", "Quality_Code", "Measurement_Code")
        ] != ["WMO-26544", "412", "FM94_1", "", ""]:
            raise ValueError("Unexpected publication metadata")
    raw = tuple(row[f] for f in FIELDS)
    yield "published", raw, tuple(exact(Fraction(v) * 10) for v in raw)
    values = packet.decode("ascii").splitlines()
    indexes = locations.decode("ascii").splitlines()
    if len(values) != len(indexes):
        raise ValueError("Unaligned reports")
    for pos, identifier in ((1, "422"), (3, "346"), (5, "544")):
        idx = 57121 + pos
        loc = indexes[idx].split("\t")
        record = values[idx].split(",")
        if loc[:3] != ["gdas.adpsfc.t00z.20260701.bufr", "14617704", str(908 + pos)]:
            raise ValueError("Wrong subset")
        if record[:7] != ["26", identifier, "2026", "7", "1", "0", "0"]:
            raise ValueError("Wrong station or time")
        if pos != 1:
            t, w, p, s = map(int, record[7:])
            yield str(idx + 1), tuple(record[7:]), (exact(Fraction(t - 27315, 10)), w, exact(Fraction(p, 10)), exact(Fraction(s, 10)))


def investigate(folder: Path) -> dict:
    left = tuple(primary(*snapshot(folder)))
    right = witness_reader.read(*snapshot(folder))
    verify(left, RULES)
    verify(right, RULES)
    result = compare(FRAME, left, right, fields=3)
    return {
        "scope": "Table 2 only, two retained reports, no population uniqueness claim",
        "inputs": INPUTS,
        "fields": FIELDS,
        "units": ["0.1 C", "0.1 m/s", "0.1 hPa", "0.1 hPa"],
        "rows": left,
        "station_by_row": {"published": "26544", "57125": "26346", "57127": "26544"},
        "triple_matches": result.matches,
        "published_minus_report": dict(zip(FRAME[1:], result.differences, strict=True)),
    }


if __name__ == "__main__":
    print(json.dumps(investigate(Path(sys.argv[1])), sort_keys=True, separators=(",", ":")))
