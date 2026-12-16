"""Discover exact historical GDAS cycles, plus an archived NCAR reference day."""

from __future__ import annotations

import hashlib
import re
import tarfile
import xml.etree.ElementTree as ET
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

from research.pilot.sampling import parse
from research.protocol import timestamp

from . import scans, store

ARCHIVE = "https://www.ncei.noaa.gov/oa/prod-model/"
CONTROL = "https://mghpcc-cache.nationalresearchplatform.org:8443/ncar/gdex/d735000/satwnd/2021/satwnd.20200615.tar.gz"


def targets(root: Path) -> dict:
    result: dict = {}
    for x in scans.prior(root):
        if x["role"] not in ("gap", "speed", "count"):
            continue
        t = timestamp(parse(x["name"])["start"])
        cycle = t.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=6 * ((t.hour + 3) // 6))
        for shift in [0, -6] if (t.hour % 6 == 3 and t.minute < 15) else [0]:
            result.setdefault(cycle + timedelta(hours=shift), []).append(x["name"])
    return result


def listing(root: Path, day: str) -> dict:
    prefix = "ncep-global-data-assimilation/access/" + day[:6] + "/" + day + "/"
    url = ARCHIVE + "?" + urlencode({"delimiter": "/", "prefix": prefix})
    p = store.fetch(root, url, root / "indices" / f"ncei-{day}.xml", 2 * store.MIB, group="metadata")
    tree = ET.fromstring(p.read_bytes())
    if tree.findtext("{*}Prefix") != prefix or tree.findtext("{*}IsTruncated") != "false":
        raise ValueError("Incomplete historical inventory")
    items = {}
    for x in tree.findall("{*}Contents"):
        key = x.findtext("{*}Key")
        size, etag = x.findtext("{*}Size"), x.findtext("{*}ETag")
        if not size or not etag:
            raise ValueError("Incomplete object metadata")
        if not key or not key.startswith(prefix) or "/" in key[len(prefix) :]:
            raise ValueError("Unexpected GDAS key")
        name = key[len(prefix) :]
        if re.fullmatch(r"gdas\.t\d\dz\.(satwnd|satwhr)\.tm00\.bufr_d", name):
            items[name] = (ARCHIVE + key, int(size), etag.strip('"'))
    return items


def control(root: Path) -> list[dict]:
    if (root / "controls.json").exists():
        return store.load(root / "controls.json")
    tar = store.fetch(root, CONTROL, root / "historical" / "satwnd.20200615.tar.gz", 492456641, group="historical")
    saved = []
    with tarfile.open(tar, "r|gz") as f:
        for i, m in enumerate(f):
            if i >= 16 or not m.isfile() or m.size > 350 * store.MIB:
                raise ValueError("Unexpected NCAR archive member")
            name = Path(m.name).name
            match = re.fullmatch(r"gdas\.satwnd\.t(00|06|12|18)z\.20200615\.bufr", name)
            if not match:
                raise ValueError(f"Unrecognized control name {name}")
            stream = f.extractfile(m)
            if stream is None:
                raise ValueError("Missing NCAR member data")
            data = stream.read(m.size)
            if len(data) != m.size or not data.startswith(b"BUFR"):
                raise ValueError("Invalid NCAR member")
            p = root / "historical" / "2020-06-15" / name
            store.inside(root, p)
            p.parent.mkdir(exist_ok=True)
            s = hashlib.sha256(data).hexdigest()
            if not p.exists():
                if not store.storage.safe(root.parent, len(data) + store.GIB):
                    raise OSError("Disk reserve")
                tmp = p.with_suffix(".stage")
                store.inside(root, tmp)
                tmp.write_bytes(data)
                tmp.replace(p)
            if store.sha(p) != s:
                raise ValueError("Archived source changed")
            saved.append(dict(path=str(p), sha=s, day="2020-06-15", system="gdas", hour=int(match[1]), stream="satwnd", url=CONTROL))
    if len({x["hour"] for x in saved}) != len(saved):
        raise ValueError("Duplicate control members")
    store.seal(root / "controls.json", saved)
    return saved


def collect(root: Path) -> list[dict]:
    result = []
    for t, files in sorted(targets(root).items(), reverse=True):
        key = t.strftime("%Y%m%d")
        try:
            objects = listing(root, key)
        except (ValueError, OSError, ET.ParseError) as exc:
            result.append(dict(cycle=t.isoformat(), files=files, status="unavailable", reason=str(exc)))
            continue
        for stream in ("satwnd", "satwhr"):
            name = f"gdas.t{t.hour:02d}z.{stream}.tm00.bufr_d"
            rec = dict(cycle=t.isoformat(), files=files, stream=stream, status="not_listed")
            if name in objects:
                url, n, tag = objects[name]
                try:
                    p = store.fetch(root, url, root / "historical" / str(t.date()) / name, n, group="historical")
                    with p.open("rb") as f:
                        if f.read(4) != b"BUFR" or p.stat().st_size != n:
                            raise ValueError("Invalid GDAS archive file")
                        f.seek(0)
                        if re.fullmatch("[0-9a-f]{32}", tag) and hashlib.file_digest(f, "md5").hexdigest() != tag:
                            raise ValueError("Historical ETag mismatch")
                    rec.update(status="available", sha=store.sha(p))
                except (ValueError, OSError) as exc:
                    rec.update(status="unavailable", reason=str(exc))
            result.append(rec)
            store.save(root / "history.json", result)
    try:
        control(root)
        store.issue(root, "ncar-control")
    except (ValueError, OSError, tarfile.TarError) as exc:
        store.issue(root, "ncar-control", exc)
    return result
