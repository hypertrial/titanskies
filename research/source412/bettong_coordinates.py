"""Re-establish weather line identity directly from pinned uncompressed NC000101 packets."""

import argparse
import hashlib
import io
import json
import resource
import tarfile
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "titanskies-data"
INVENTORY = "006601c820f2e1fc9dab9d896e3f8fb8ba2da89119747d1c7de2e2e72cdc6ad1"
LOCATIONS = "c54097e4af1b7e9716b4a6dd963dd89d32ad32dd67ffb334cc9d2c9774adf5c0"


def require(condition):
    if not condition:
        raise ValueError("Invalid source position or coverage")


def identity(raw, pos):
    # Frozen DX prefix after the two-byte subset length. WMOB and WMOS
    # occupy 17 bits. The 160-bit name and two-bit type precede UTC.
    station = int.from_bytes(raw[pos + 2 : pos + 5], "big") >> 7
    block, number = divmod(station, 1024)
    packed = (int.from_bytes(raw[pos + 24 : pos + 29], "big") >> 4) & ((1 << 33) - 1)
    year, month, day, hour, minute = packed >> 21, (packed >> 17) & 15, (packed >> 11) & 63, (packed >> 6) & 31, packed & 63
    if block == 127 or number == 1023 or year == 4095 or month == 15 or day == 63 or hour == 31 or minute == 63:
        return None
    return f"{block * 1000 + number:05}", f"{year:04}{month:02}{day:02}{hour:02}{minute:02}"


def positions(buf):
    end = 0
    while (start := buf.find(b"BUFR", end)) != -1:
        require(start + 24 <= len(buf))
        end = start + int.from_bytes(buf[start + 4 : start + 7], "big")
        require(start + 24 <= end <= len(buf) and buf[end - 4 : end] == b"7777")
        if buf[start + 17] != 101:
            continue

        def after(at):
            size = int.from_bytes(buf[at : at + 3], "big")
            require(size >= 4 and at + size <= end - 4)
            return at + size

        section = after(start + 8)
        if buf[start + 15] & 128:
            section = after(section)
        data = after(section)
        require(data - section >= 7)
        if not any(buf[i : i + 2] == b"\xf3\x33" for i in range(section + 7, data - 1, 2)):
            continue
        require(buf[start + 7] == 3 and not buf[section + 6] & 64)
        limit = after(data)
        require(limit == end - 4)
        pos = data + 4
        for subset in range(1, 1 + int.from_bytes(buf[section + 4 : section + 6], "big")):
            size = int.from_bytes(buf[pos : pos + 2], "big")
            require(size >= 29 and pos + size <= limit)
            yield start, subset, identity(buf, pos)
            pos += size
        require(limit - pos in (0, 1))


def locations(stream):
    data = pq.ParquetFile(stream)
    require(data.schema_arrow.names == ["arch", "cycle", "byte_offset", "subset_no", "line_no", "sid", "stamp"])
    for batch in data.iter_batches(8192, use_threads=False):
        yield from zip(*(col.to_pylist() for col in batch.columns), strict=True)


def inspect(rec, expected):
    date = rec["file"][:8]
    path = DATA / "radius/raw" / rec["file"]
    require(path.stat().st_size == rec["bytes"] <= 100_000_000)
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == rec["sha256"])
    cycles = ["00", "06", "12"] + ([] if date == "20260901" else ["18"])
    count = excluded = 0
    receipt = {}
    digest = hashlib.sha256()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive, (DATA / "source412-v2/weather" / f"{date}.psv").open("rb") as text:
        require(sorted(archive.getnames()) == sorted(rec["members"]))
        for cycle in cycles:
            member = archive.getmember(f"gdas.adpsfc.t{cycle}z.{date}.bufr")
            require(member.isfile() and member.size <= 100_000_000)
            packet = archive.extractfile(member).read()
            require(len(packet) == member.size)
            before = count
            for offset, subset, key in positions(packet):
                if key is None:
                    excluded += 1
                    continue
                count += 1
                row = (date, cycle, offset, subset, count, *key)
                got = next(expected, None)
                if got != row:
                    raise ValueError(("location", row, got))
                line = text.readline(4097)
                require(len(line) <= 4096 and line.endswith(b"\n") and line.startswith((" ".join(key) + " ").encode()))
                digest.update(line)
            require(count > before)
            receipt[cycle] = count - before
        require(text.read(1) == b"")
    return dict(day=date, cycles=receipt, rows=count, excluded=excluded, archive=rec["sha256"], projection=digest.hexdigest())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--first", action="store_true")
    args = parser.parse_args()
    raw = args.inventory.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == INVENTORY)
    files = sorted((r for r in json.loads(raw)["records"] if r["source"] == "GDAS"), key=lambda r: r["file"])
    require(len(files) == 266)
    total = 0
    with (DATA / "rainfall-verification-v1/decode/locations.parquet").open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == LOCATIONS)
        stream.seek(0)
        expected = locations(stream)
        for rec in files:
            result = inspect(rec, expected)
            print(json.dumps(result), flush=True)
            total += result["rows"]
            if args.first:
                return
        require(total == 36727646 and next(expected, None) is None)
        stream.seek(0)
        require(hashlib.file_digest(stream, "sha256").hexdigest() == LOCATIONS)
    print(json.dumps(dict(total=total, inputs=INVENTORY, locations=LOCATIONS, peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))


if __name__ == "__main__":
    main()
