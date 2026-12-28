"""Read-only retained compressed-prefix diagnostic; never a full archive census."""

import csv
import hashlib
import io
import re
import tarfile
import time
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from pathlib import Path

PINS = dict(
    zip(
        ("0502", "0507", "0514", "0529", "0602", "0607", "0611", "0615", "0629", "0702", "0704", "0705", "0706"),
        (
            "2a18f8635da229116d9f9de80d5edbe598e49d6b52dbbaf51ae78fc54dd1b921",
            "8eeeb083ca4c120fc0d166ffd0a835d9b09544fd9727c0f00f126c0d24020d40",
            "8668504725c2c0f036d3213967b44737262d57d313d9c8c1dcdd62af620e9962",
            "575740e00e5bcacb2217773a6ec8f120324e898575a6e7d6ea5ea3deb6e47de7",
            "03da9f1a1429003efb055a730ac9f345753d65d825e47921cbf56f0b20424ce8",
            "46a65677cced2abf6bf1b385e6c3b259779552578daf0cc6e586fadfce779453",
            "a56d405a0483650eace87d01ed31cc74fb435f73b4b88376745efa8f019f83b4",
            "66e5cd018629dff260c5fb64b9232bb46853f7552f93327bcaadc0eda667728a",
            "2b6be383a6556a4ab5bc6f7247e1d63eb346a956fbedb51aca57ef3ec38f8769",
            "fa592b84bd55889b8e95ae1de813e78da7f394a6ecc85becc239f271f1bd89b4",
            "972a774b641525781515890fe6768d2525a40390f995454bceda79defd74c659",
            "31c853298e988bbb6d5eb3c16f7661b652ed4432f075327b3ea1f98d81865a3f",
            "6be11f1c8abd52dfc69f87c8f62172b52c6137e068b9b147d6ca7a3ca696e218",
        ),
        strict=True,
    )
)


def run(data, edition, *, deadline):
    """Regenerate one retained prefix projection without writing or network access."""
    root = Path(__file__).resolve().parents[3]
    data = Path(data)
    if data != root / "titanskies-data" or not isinstance(edition, str) or not edition.startswith("2026") or edition[4:] not in PINS:
        raise ValueError("unexpected root or edition")
    day = edition[4:]
    folder = data / "onset412"

    def left():
        if time.monotonic() >= deadline:
            raise TimeoutError("prefix deadline")

    def digest(path):
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("noncanonical input")
        h = hashlib.sha256()
        with path.open("rb") as f:
            while block := f.read(1 << 20):
                left()
                h.update(block)
        return h.hexdigest()

    prefix, xml = folder / (day + ".sample"), folder / "current.xml"
    members, projection = folder / (day + ".members"), folder / (day + ".sample.csv")
    paths = [prefix, xml, members, projection]
    if day != "0502":
        paths.append(folder / (day + ".hdr"))
    before = {p: digest(p) for p in paths}
    if (
        before[prefix] != PINS[day]
        or prefix.stat().st_size != 32 * 1024 * 1024
        or before[xml] != "326943b20ec4e56a9f0db5bf84938aa57a91f94e0c5c0b0437e94d41f636436e"
    ):
        raise ValueError("prefix or listing pin mismatch")
    listing = [x for x in ET.parse(xml).findall("{*}Contents") if x.findtext("{*}Key", "").endswith("c" + edition + ".tar.gz")]
    if len(listing) != 1:
        raise ValueError("listing membership mismatch")
    if day != "0502":
        if paths[-1].stat().st_size > 65536:
            raise ValueError("oversized HTTP metadata")
        header = paths[-1].read_text().lower().splitlines()
        size = int(listing[0].findtext("{*}Size"))
        tag = listing[0].findtext("{*}ETag").lower()
        if (
            not header
            or not re.fullmatch(r"http/\S+ 206( .*)?", header[0])
            or [h for h in header if h.startswith("content-range:")] != [f"content-range: bytes 0-33554431/{size}"]
            or [h for h in header if h.startswith("etag:")] != ["etag: " + tag]
        ):
            raise ValueError("HTTP metadata mismatch")
    inflater = zlib.decompressobj(31)
    payload = io.BytesIO()
    with prefix.open("rb") as f:
        while block := f.read(1 << 20):
            left()
            while block:
                part = inflater.decompress(block, min(1 << 20, 1_000_000_001 - payload.tell()))
                payload.write(part)
                if payload.tell() > 1_000_000_000 or inflater.eof:
                    raise ValueError("inflated prefix exceeds bound")
                block = inflater.unconsumed_tail
    size = payload.tell()
    payload.seek(0)
    result = _scan(payload, size, edition, left)
    if result["members_sha256"] != before[members] or result["projection_sha256"] != before[projection]:
        raise ValueError("retained projection or member list differs")
    if {p: digest(p) for p in paths} != before:
        raise ValueError("prefix inputs changed")
    left()
    return dict(
        result,
        edition=edition,
        prefix_sha256=before[prefix],
        evidence={p.name: h for p, h in before.items()},
        diagnostic=True,
        qualified=False,
        scope="partial compressed prefix; no full archive absence or qualification claim",
    )


def _scan(payload, size, edition, left):
    class Sink:
        def __init__(self):
            self.hash = hashlib.sha256()

        def write(self, text):
            self.hash.update(text.encode("utf-8"))
            return len(text)

    sink = Sink()
    writer = csv.writer(sink)
    writer.writerow("edition station utc variable reading mc qc report native".split())
    names = []
    seen = set()
    field_count = row_count = records = 0
    stations = set()
    labels = Counter()
    with tarfile.open(fileobj=payload, mode="r:") as tar:
        for member in tar:
            left()
            if not member.isfile():
                continue
            if member.offset_data + member.size + 512 > size:
                break
            match = re.fullmatch(r"(?:\./)?GHCNh_([A-Z0-9-]{11})_2026\.psv", member.name)
            if not match or match[1] in seen or member.issparse():
                raise ValueError("invalid station member")
            station = match[1]
            seen.add(station)
            names.append(member.name)
            with tar.extractfile(member) as raw:
                with io.TextIOWrapper(raw, encoding="utf-8", newline="") as text:
                    reader = csv.reader(text, delimiter="|", strict=True)
                    header = next(reader)
                    cols = [i for i, name in enumerate(header) if name.endswith("_Source_Code")]
                    if (
                        len(header) != 329
                        or len(cols) != 53
                        or len(set(header)) != 329
                        or header[0] != "STATION"
                        or header[2] != "DATE"
                        or [header[i] for i in (15, 27, 45)]
                        != ["temperature_Source_Code", "station_level_pressure_Source_Code", "wind_speed_Source_Code"]
                    ):
                        raise ValueError("unexpected station schema")
                    for row in reader:
                        left()
                        if len(row) != len(header) or row[0] != station:
                            raise ValueError("invalid logical row width or station")
                        records += 1
                        matches = [i for i in cols if row[i] == "412"]
                        if matches:
                            row_count += 1
                            field_count += len(matches)
                            stations.add(row[0])
                        for i in matches:
                            labels[row[i - 1]] += 1
                            if row[2] < "2026-04-02" or i in (15, 27, 45):
                                writer.writerow([edition, row[0], row[2], header[i - 4], *row[i - 4 : i], row[i + 1]])
    name_bytes = "".join(name + "\n" for name in names).encode()
    return dict(
        members_sha256=hashlib.sha256(name_bytes).hexdigest(),
        projection_sha256=sink.hash.hexdigest(),
        members=len(names),
        records=records,
        source_412_field_occurrences=field_count,
        source_412_rows=row_count,
        source_412_stations=len(stations),
        report_labels=dict(labels),
    )
