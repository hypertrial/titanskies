"""Cross-check one selected April report directly against both compressed inputs."""

import csv
import tarfile

from probe import data, parse


def example():
    stations = data / "observations-20261221/stations/ghcn-hourly_v1.1.0_d2026_c20261218.tar.gz"
    with tarfile.open(stations, "r|gz") as archive:
        for member in archive:
            if member.name.endswith("GHCNh_MXU076122-1_2026.psv"):
                rows = csv.DictReader((line.decode() for line in archive.extractfile(member)), delimiter="|")
                row = next(r for r in rows if r["DATE"] == "2026-04-01T16:00:00")
                for name, expected in (("temperature", "23.2"), ("wind_speed", "2.4"), ("station_level_pressure", "1006.9")):
                    if (row[name], row[name + "_Source_Station_ID"], row[name + "_Source_Code"]) != (expected, "WMO-76122", "412"):
                        raise ValueError(name)
                    print(name, row[name], row[name + "_Source_Station_ID"], row[name + "_Source_Code"])
                break
        else:
            raise ValueError("station absent")
    with tarfile.open(data / "radius/raw/20260401.tar.gz", "r|gz") as archive:
        for member in archive:
            if member.name == "gdas.adpsfc.t18z.20260401.bufr":
                buf = archive.extractfile(member).read()
                start = 12216976
                end = start + int.from_bytes(buf[start + 4 : start + 7], "big")
                selected = [
                    (r["WMOB"] * 1000 + r["WMOS"], r["TMDB"], r["WSPD"], r["PRES"], r["TPMI"])
                    for r in parse(buf[start:end], weather=True)
                    if r["subset"] in (110, 111)
                ]
                if selected != [(76061, 29635, 24, 10069, 2038), (76122, 29215, 0, 8521, 2038)]:
                    raise ValueError(selected)
                print(selected)
                return
    raise ValueError("cycle absent")


if __name__ == "__main__":
    example()
