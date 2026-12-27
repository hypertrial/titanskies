"""Independent, record-aware reader for the retained Daugavpils witness."""

import csv
import io
import itertools
import re
from decimal import Decimal, InvalidOperation, localcontext

_FIELDS = ("temperature", "wind_speed", "station_level_pressure", "sea_level_pressure")
_ANCHORS = {
    57123: ("422", "909"),
    57125: ("346", "911"),
    57127: ("544", "913"),
}
_INTEGER = re.compile(r"-?(?:0|[1-9][0-9]*)\Z")
_DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?\Z")


def _text(data: bytes) -> io.StringIO:
    return io.StringIO(data.decode("utf-8", errors="strict"), newline="")


def _integer(value: str) -> int:
    if not _INTEGER.fullmatch(value):
        raise ValueError("invalid integer spelling")
    return int(value)


def _tenths(value: str) -> int:
    if not _DECIMAL.fullmatch(value):
        raise ValueError("invalid decimal spelling")
    try:
        with localcontext() as context:
            context.prec = len(value) + 10
            scaled = Decimal(value) * 10
            if not scaled.is_finite() or scaled != scaled.to_integral_value():
                raise ValueError("value is not an exact tenth")
            return int(scaled)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc


def read(station: bytes, packet: bytes, locations: bytes) -> tuple[tuple[str, tuple[str, ...], tuple[int, ...]], ...]:
    """Read original field spellings and exact tenths, refusing ambiguous inputs."""
    station_rows = csv.reader(_text(station), delimiter="|", strict=True)
    header = next(station_rows, None)
    if header is None or len(header) != len(set(header)):
        raise ValueError("missing or duplicate station header")
    required = ["STATION", "DATE"]
    for field in _FIELDS:
        required.extend(
            (
                field,
                *(
                    field + suffix
                    for suffix in ("_Measurement_Code", "_Quality_Code", "_Report_Type", "_Source_Code", "_Source_Station_ID")
                ),
            )
        )
    if any(name not in header for name in required):
        raise ValueError("missing station field")
    index = {name: header.index(name) for name in required}
    matches = []
    for row in station_rows:
        if len(row) != len(header):
            raise ValueError("invalid station row width")
        if row[index["STATION"]] == "LGM00026544" and row[index["DATE"]] == "2026-07-01T00:00:00":
            matches.append(row)
    if len(matches) != 1:
        raise ValueError("station observation must be unique")
    selected = matches[0]
    for field in _FIELDS:
        if tuple(
            selected[index[field + suffix]]
            for suffix in ("_Measurement_Code", "_Quality_Code", "_Report_Type", "_Source_Code", "_Source_Station_ID")
        ) != ("", "", "FM94_1", "412", "WMO-26544"):
            raise ValueError("invalid station field provenance")
    published = tuple(selected[index[field]] for field in _FIELDS)
    result = [("published", published, tuple(_tenths(value) for value in published))]

    rows = csv.reader(_text(packet), strict=True)
    coordinates = csv.reader(_text(locations), delimiter="\t", strict=True)
    end = 0
    seen = set()
    for number, (row, location) in enumerate(itertools.zip_longest(rows, coordinates), 1):
        if row is None or location is None or len(row) != 11 or len(location) != 5:
            raise ValueError("unaligned packet and location rows")
        values = tuple(_integer(value) for value in row)
        message_offset, subset, start, size = (_integer(value) for value in location[1:])
        if not location[0] or message_offset < 0 or subset < 1 or start != end or size <= 0:
            raise ValueError("invalid packet location")
        end = start + size
        if number not in _ANCHORS:
            continue
        station_number, subset_number = _ANCHORS[number]
        if row[:7] != ["26", station_number, "2026", "7", "1", "0", "0"] or location[:3] != [
            "gdas.adpsfc.t00z.20260701.bufr",
            "14617704",
            subset_number,
        ]:
            raise ValueError("packet anchor mismatch")
        seen.add(number)
        if number in (57125, 57127):
            if any(value % 10 for value in (values[7] - 27315, values[9], values[10])):
                raise ValueError("packet measurement is not an exact tenth")
            result.append((str(number), tuple(row[7:11]), ((values[7] - 27315) // 10, values[8], values[9] // 10, values[10] // 10)))
    if seen != set(_ANCHORS):
        raise ValueError("missing packet anchor")
    return tuple(result)
