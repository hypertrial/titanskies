"""Seal an input-only forecast and capture inventory; never read outcomes."""

import argparse
import csv
import hashlib
import json
import subprocess
from pathlib import Path

from .boundary_fetch import reference
from .boundary_order import audit
from .sigma_blind import canonical, make_forecasts
from .sigma_prospective import audit_payloads


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(source, output):
    """Keep the original multi-station cohort. Abstain on any overlapping singleton."""
    data = source.read_bytes()
    rows, counts = make_forecasts(data)
    singleton = set()
    for line in data.splitlines():
        for f in json.loads(line)["frames"]:
            if f.get("status") == "decoded" and f["n"] == 1:
                (record,) = f["rows"]
                singleton.add((record["stamp"], record["sid"]))
    overlap = set()
    for r in rows:
        key = r["stamp"], r["sid"]
        if key in singleton:
            r["singleton_overlap"] = True
            overlap.add(key)
    counts["overlapping_singleton_keys"] = len(overlap)
    with output.open("xb") as stream:
        stream.write(canonical(dict(format="source412-joint-pilot-v1", source_sha256=sha(source), counts=counts, rows=rows)))


def prepare(capture, output):
    source = capture / "ordered.jsonl"
    index = capture / "index.csv"
    lines = source.read_bytes().splitlines()
    payloads = audit_payloads(source, [capture])
    if payloads.get("verified", 0) != len(lines) or len(lines) == 0:
        raise ValueError("unverified or empty payload inventory")
    paths = []
    families = set()
    notices = []
    verified = []
    with index.open(newline="") as stream:
        for row in csv.DictReader(stream):
            path = Path(row["path"])
            if path.is_symlink() or path.suffix != ".json" or path in paths:
                raise ValueError("unsafe or duplicate notice")
            paths.append(path)
            if sha(path) != row["notice_sha256"]:
                raise ValueError("notice digest mismatch")
            notices.append({"sha256": row["notice_sha256"], "status": row["status"], "file": row["file"]})
            if row["status"] == "verified":
                name = row["file"]
                if Path(name).name != name or not name.endswith(".bin") or (capture / name).is_symlink():
                    raise ValueError("unsafe payload")
                notice = json.loads(path.read_bytes())
                _, digest, length = reference(notice)
                data = (capture / row["file"]).read_bytes()
                if len(data) != length or hashlib.sha512(data).digest() != digest:
                    raise ValueError("bulletin digest mismatch")
                gts = json.loads(notice["notice"])["properties"]["gts"]
                families.add((gts["ttaaii"], gts["cccc"]))
                verified.append((row["file"], digest.hex()))
    if not paths or paths != sorted(paths[0].parent.glob("*.json")):
        raise ValueError("incomplete notice inventory")
    if len(set(d for _, d in verified)) != len(verified) or sorted(capture.glob("*.bin")) != sorted(capture / n for n, _ in verified):
        raise ValueError("payload inventory")
    ordered = [(json.loads(line)["file"], json.loads(line)["sha512"]) for line in lines]
    if ordered != verified:
        raise ValueError("ordered inventory mismatch")
    output.mkdir(parents=True, exist_ok=False)
    replay = output / "decoded.jsonl"
    audit(capture, replay.resolve())
    if replay.read_bytes() != source.read_bytes():
        raise ValueError("decoded payload mismatch")
    forecast = output / "forecast.json"
    freeze(replay, forecast)
    root = Path(__file__).parent
    files = {
        name: sha(root / name)
        for name in (
            "falsify_prospective.py",
            "falsify_joint.py",
            "sigma_blind.py",
            "sigma_prospective.py",
            "boundary_order.py",
            "boundary_fetch.py",
            "trace_compare.py",
            "trace_wis.py",
        )
    }
    manifest = {
        "format": "source412-input-commitment-v1",
        "index_sha256": sha(index),
        "ordered_sha256": sha(source),
        "forecast_sha256": sha(forecast),
        "protocol_sha256": sha(Path("docs/research/source412/validation-gates.md")),
        "code_sha256": files,
        "notices": notices,
        "payloads": [{"file": name, "sha512": digest} for name, digest in verified],
        "verified_header_families": sorted(families),
        "confirmatory_credit": False,
        "limitations": "First-release cutoff, independent custody, blinded replication and power are unverified.",
    }
    path = output / "commitment.json"
    path.write_bytes(canonical(manifest))
    subprocess.run(["openssl", "ts", "-query", "-sha256", "-digest", sha(path), "-cert", "-out", str(output / "request.tsq")], check=True)
    print("commitment_sha256", sha(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.capture, args.output)


if __name__ == "__main__":
    main()
