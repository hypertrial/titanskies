#!/usr/bin/env python3
"""Verify the immutable TS-2026-001 edition 3 release and replay its evidence."""

import argparse
import hashlib
import json
import re
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

REPO = "hypertrial/titanskies"
TAG = "paper-ts-2026-001-v3"
ORIGINAL = "Source412-evidence-v1.zip"
COMPANION = "Source412-bettong-4.1.zip"
PAYLOAD = (ORIGINAL, COMPANION, "README.md")
ASSETS = set(PAYLOAD) | {"verification.json", "SHA256SUMS"}
ORIGINAL_SHA = "172d7b1b7018bb350467999f99ce5a41779499bf74fb8ce207d905a3ad672a94"
HEX = re.compile(r"[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
COMPANION_SHA = "0616a78312ac83ce6fb586ccba5fcaab7e11f6960c48dc16e88aba0d15493bd3"
MAX_ASSET = 8_000_000
MAX_EXPANDED = 128_000_000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def parse_json(data):
    return json.loads(
        data, object_pairs_hook=unique_object, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid JSON constant"))
    )


def check_manifest(sums, manifest, trusted, commit):
    require(bool(HEX.fullmatch(trusted)), "invalid independent SHA256SUMS digest")
    require(bool(COMMIT.fullmatch(commit)), "invalid approved commit")
    require(digest(sums) == trusted, "SHA256SUMS does not match independently approved digest")
    rows = sums.decode("ascii").splitlines()
    parsed = {}
    for row in rows:
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._-]+)", row)
        require(match is not None, "invalid SHA256SUMS entry")
        h, name = match.groups()
        require(name not in parsed, "duplicate SHA256SUMS entry")
        parsed[name] = h
    require(set(parsed) == ASSETS - {"SHA256SUMS"}, "incorrect SHA256SUMS inventory")
    require(digest(manifest) == parsed["verification.json"], "verification.json digest mismatch")
    record = parse_json(manifest)
    require(
        type(record) is dict and set(record) == {"schema", "tag", "commit", "assets", "key_checks", "tools", "limitations"},
        "invalid verification.json fields",
    )
    require(
        record["schema"] == "source412.release-verification/2" and record["tag"] == TAG and record["commit"] == commit,
        "release identity mismatch",
    )
    require(type(record["assets"]) is dict and set(record["assets"]) == set(PAYLOAD), "incorrect manifest inventory")
    require(all(type(v) is str and HEX.fullmatch(v) and parsed[k] == v for k, v in record["assets"].items()), "manifest digest mismatch")
    for key in ("key_checks", "tools", "limitations"):
        require(
            type(record[key]) is list and record[key] and all(type(x) is str and x for x in record[key]), "invalid descriptive metadata"
        )
    require(parsed[ORIGINAL] == ORIGINAL_SHA, "original evidence digest mismatch")
    require(parsed[COMPANION] == COMPANION_SHA, "wrong edition 3 companion")
    return parsed


def safe_extract(archive, destination):
    seen = set()
    total = 0
    with zipfile.ZipFile(archive) as source:
        for entry in source.infolist():
            name = entry.filename
            path = PurePosixPath(name)
            require(
                name
                and not name.startswith("/")
                and "\\" not in name
                and all(p not in ("", ".", "..") for p in name.rstrip("/").split("/")),
                "unsafe archive path",
            )
            require(str(path) not in seen, "duplicate archive path")
            seen.add(str(path))
            mode = entry.external_attr >> 16
            require(stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR), "archive contains special file")
            require(not (entry.flag_bits & 1), "encrypted archive member")
            total += entry.file_size
            require(total <= MAX_EXPANDED, "archive exceeds extraction limit")
            target = destination.joinpath(*path.parts)
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open(entry) as src, target.open("xb") as dst:
                    while chunk := src.read(1024 * 1024):
                        dst.write(chunk)


def fetch(url, limit):
    require(url.startswith("https://api.github.com/") or url.startswith("https://github.com/"), "unexpected download URL")
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "source412-verifier"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(limit + 1)
    require(len(data) <= limit, "download exceeds limit")
    return data


def api(path):
    return parse_json(fetch("https://api.github.com/repos/" + REPO + path, 4_000_000))


def release_commit():
    obj = api("/git/ref/tags/" + TAG)["object"]
    for _ in range(5):
        if obj["type"] == "commit":
            return obj["sha"]
        require(obj["type"] == "tag" and COMMIT.fullmatch(obj["sha"]), "invalid tag target")
        obj = api("/git/tags/" + obj["sha"])["object"]
    raise ValueError("tag chain too deep")


def verify(trusted, commit):
    release = api("/releases/tags/" + TAG)
    require(
        release.get("tag_name") == TAG
        and release.get("draft") is False
        and release.get("prerelease") is False
        and release.get("immutable") is True,
        "release is not published and immutable",
    )
    require(release_commit() == commit, "tag does not resolve to approved commit")
    assets = release["assets"]
    require(type(assets) is list and len(assets) == len(ASSETS), "incorrect release inventory")
    by_name = {asset["name"]: asset for asset in assets}
    require(set(by_name) == ASSETS and len(by_name) == len(assets), "incorrect or duplicate release assets")

    def get(name, limit=MAX_ASSET):
        asset = by_name[name]
        require(
            asset.get("state") == "uploaded" and type(asset.get("size")) is int and 0 < asset["size"] <= limit,
            "invalid asset state or size",
        )
        data = fetch(asset["browser_download_url"], limit)
        require(len(data) == asset["size"], "asset size mismatch")
        return data

    sums, manifest = get("SHA256SUMS", 10000), get("verification.json", 10000)
    hashes = check_manifest(sums, manifest, trusted, commit)
    with tempfile.TemporaryDirectory(prefix="source412-v3-download-") as temp:
        root = Path(temp)
        (root / "SHA256SUMS").write_bytes(sums)
        (root / "verification.json").write_bytes(manifest)
        for name in PAYLOAD:
            (root / name).write_bytes(get(name))
        offline(root, trusted, commit)
    require(release_commit() == commit, "tag changed during verification")
    again = api("/releases/tags/" + TAG)

    def identity(items):
        return sorted((a["id"], a["name"], a["size"], a["state"], a.get("digest")) for a in items)

    require(
        again.get("immutable") is True and again.get("id") == release.get("id") and identity(again["assets"]) == identity(assets),
        "release changed during verification",
    )
    print("Verified immutable release inventory, approved digests, commit, safe extraction, and portable evidence replay.")
    print("Scope: derived arithmetic evidence; this does not authenticate source observations or reproduce raw-data acquisition.")


def offline(directory, trusted, commit):
    require(directory.is_dir() and not directory.is_symlink(), "candidate directory missing")
    entries = list(directory.iterdir())
    require({p.name for p in entries} == ASSETS and all(p.is_file() and not p.is_symlink() for p in entries), "incorrect candidate inventory")
    require(all(0 < p.stat().st_size <= (10000 if p.name in {"SHA256SUMS", "verification.json"} else MAX_ASSET) for p in entries), "invalid asset size")
    hashes = check_manifest((directory / "SHA256SUMS").read_bytes(), (directory / "verification.json").read_bytes(), trusted, commit)
    with tempfile.TemporaryDirectory(prefix="source412-v3-replay-") as temp:
        root = Path(temp)
        for name in PAYLOAD:
            require(digest((directory / name).read_bytes()) == hashes[name], name + " digest mismatch")
        for name in (ORIGINAL, COMPANION):
            dest = root / (name + ".contents")
            dest.mkdir()
            safe_extract(directory / name, dest)
        evidence = root / (ORIGINAL + ".contents") / "Source412-v1"
        require((evidence / "verify.py").is_file(), "portable evidence verifier missing")
        subprocess.run([sys.executable, "-I", "-B", "verify.py"], cwd=evidence, check=True, timeout=1800)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256sums-sha256", required=True, help="independently approved SHA256SUMS SHA-256")
    parser.add_argument("--commit", required=True, help="independently reviewed methods commit")
    parser.add_argument("--directory", type=Path, help="verify local candidate offline")
    args = parser.parse_args()
    if args.directory:
        offline(args.directory, args.sha256sums_sha256, args.commit)
        print("Candidate inventory, supplied pins and portable replay verified.")
    else:
        verify(args.sha256sums_sha256, args.commit)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        sys.exit(1)
