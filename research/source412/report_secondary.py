# This wrapper is appended to the pinned standalone witness_reader.py source.
import json
from pathlib import Path


def _identity(station, locator):
    subject = f"WMO-{station}@2026-07-01T00:00:00"
    return f"{subject}|{locator}", subject, locator


def emit(read):
    paths = [Path(f"{i}.raw") for i in range(3)]
    if any(path.stat().st_size > 32 * 1024 * 1024 for path in paths):
        raise ValueError("source too large")
    rows = read(*(path.read_bytes() for path in paths))
    locators = (
        "18_GHCNh_LGM00026544_2026.psv|STATION=LGM00026544|DATE=2026-07-01T00:00:00",
        "gdas.adpsfc.t00z.20260701.bufr|message=14617704|subset=911|start=13356820|size=234|row=57125",
        "gdas.adpsfc.t00z.20260701.bufr|message=14617704|subset=913|start=13357288|size=234|row=57127",
    )
    # Verify the complete locators as well as the independent reader's anchors.
    expected_locations = {57125: "911\t13356820\t234", 57127: "913\t13357288\t234"}
    seen = set()
    with Path("2.raw").open(encoding="ascii") as locations:
        for number, line in enumerate(iter(lambda: locations.readline(65_537), ""), 1):
            if number > 200_000 or len(line) > 65_536:
                raise ValueError("location input exceeds limit")
            if number in expected_locations:
                if "\t".join(line.rstrip("\r\n").split("\t")[2:]) != expected_locations[number]:
                    raise ValueError("wrong packet location")
                seen.add(number)
    if seen != set(expected_locations):
        raise ValueError("missing packet location")
    output = []
    for (key, raw, values), expected, station, locator in zip(
        rows, ("published", "57125", "57127"), ("26544", "26346", "26544"), locators, strict=True
    ):
        if key != expected:
            raise ValueError("report order changed")
        output.append([*_identity(station, locator), raw, values])
    print(json.dumps(output, separators=(",", ":")))
