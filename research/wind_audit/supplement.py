"""Keep external archive availability and late evidence separate from the sealed study."""

from __future__ import annotations

import json
import tempfile
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path
from urllib.parse import urlencode

from research.protocol import HOSTS, digest, sha

from . import engine, external, lineage, readers
from .acquire import location
from .store import GIB, connect, fetch, load, seal


def probe(root: Path) -> dict:
    """An inventory test cannot demonstrate that an archive does not exist elsewhere."""
    output = root / "supplement" / "availability.json"
    if output.exists():
        return load(output)
    prefixes = [("noaa-gfs-bdp-pds.s3.amazonaws.com", f"gdas.20241003/{cycle}/atmos/") for cycle in ("00", "06", "12", "18")]
    prefixes.extend((HOSTS[sat], "ABI-L2-DMW") for sat in ("G16", "G18", "G19"))
    sources = []
    for host, prefix in prefixes:
        url = "https://" + host + "/?" + urlencode({"list-type": "2", "prefix": prefix, "delimiter": "/"}, safe="/")
        try:
            xml = ET.fromstring(fetch(root, url, 2**20, 52 * GIB))
            if not xml.tag.endswith("ListBucketResult") or xml.findtext("{*}Prefix") != prefix:
                raise ValueError("Unrecognized listing")
            names = [el.findtext("{*}Key") or "" for el in xml.findall("{*}Contents")]
            names.extend(el.findtext("{*}Prefix") or "" for el in xml.findall("{*}CommonPrefixes"))
            sources.append(
                dict(
                    url=url,
                    listed=len(names),
                    truncated=xml.findtext("{*}IsTruncated"),
                    candidates=[x for x in names if any(k in x.lower() for k in ("satwnd", "diag", "pqi", "bufr"))],
                )
            )
        except (OSError, ValueError, ET.ParseError) as exc:
            sources.append(dict(url=url, error=str(exc)[:120]))
    result = dict(listings=sources, scope="Named prefixes only. No inference of lineage or global archive absence.")
    seal(output, result)
    return result


def import_checked(root: Path, path: Path, item: dict) -> dict:
    """Validate in isolation before publishing a new digest directory under the writer lock."""
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        receipt = external.import_evidence(Path(tmp), path)
        if any(receipt[key] != item.get(key) for key in ("type", "observation", "sha256", "source_url")):
            raise ValueError("Import manifest changed")
        key = receipt["sha256"]
        relative = Path("external/imports") / key
        staged = Path(tmp) / relative
        if sha(staged / "input") != key:
            raise ValueError("Imported bytes changed")
        target = root / relative
        comparison = root / "comparison.json"
        if comparison.exists() and load(comparison)["receipt"] != receipt:
            raise ValueError("Conflicting sealed import receipt")
        if target.exists():
            if json.loads((target / "receipt.json").read_bytes()) != receipt or sha(target / "input") != key:
                raise ValueError("Conflicting import receipt or input")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            staged.rename(target)
        return receipt


def late(root: Path, path: Path, item: dict) -> dict:
    """Compare late imports against existing results without changing their seals."""
    with closing(connect(root)) as db:
        row = db.execute("select * from samples where name=? and state='done'", (item["observation"],)).fetchone()
        if not row:
            raise ValueError("The matching observation must be analyzed first")
        obj = engine.unpack(row)
        if obj["policy"] != digest(load(root / "policy.json")):
            raise ValueError("Unexpected observation policy")
        raw = location(root, json.loads(row["meta"]))
        if sha(raw) != row["raw_sha"]:
            raise ValueError("Original wind file changed")
        folder = root / "supplement" / digest([item["observation"], item["sha256"]])
        receipt = import_checked(folder, path, item)
        _, arrays = readers.analyze(raw)
        comparison = lineage.compare(folder, item["observation"], arrays)
        result = dict(receipt=receipt, primary=row["seal"], comparison=comparison)
        seal(folder / "comparison.json", result)
        return result


def verified(root: Path) -> list[dict]:
    results = []
    with closing(connect(root)) as db:
        for file in sorted((root / "supplement").glob("*/comparison.json")):
            obj = load(file)
            record = obj["receipt"]
            folder = file.parent / "external/imports" / record["sha256"]
            row = db.execute("select seal from samples where name=?", (record["observation"],)).fetchone()
            if (
                not row
                or row[0] != obj["primary"]
                or json.loads((folder / "receipt.json").read_bytes()) != record
                or sha(folder / "input") != record["sha256"]
            ):
                raise ValueError("Supplemental evidence changed")
            results.append(obj)
    return results
