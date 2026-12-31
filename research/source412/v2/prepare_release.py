#!/usr/bin/env python3
"""Prepare unapproved candidate paper release attachments in a new directory."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from verify_release import COMMIT, COMPANION, COMPANION_SHA, ORIGINAL, ORIGINAL_SHA, PAYLOAD, TAG


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--companion", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", type=Path, required=True, help="new, nonexistent directory")
    args = parser.parse_args()
    if not COMMIT.fullmatch(args.commit) or sha(args.evidence) != ORIGINAL_SHA:
        parser.error("invalid commit or original evidence digest")
    if sha(args.companion) != COMPANION_SHA:
        parser.error("wrong edition 2 companion")
    args.output.mkdir(parents=False, exist_ok=False)
    for src, name in ((args.evidence, ORIGINAL), (args.companion, COMPANION)):
        shutil.copyfile(src, args.output / name)
    if sha(args.output / ORIGINAL) != ORIGINAL_SHA or sha(args.output / COMPANION) != COMPANION_SHA:
        parser.error("archive changed during staging")
    (args.output / "README.md").write_text(
        "# TS-2026-001, Edition 2 Evidence\n\n"
        "These assets accompany the paper release. Verify them using the methods guide "
        "at the release commit in research/source412/v2/README.md and an independently "
        "approved SHA256SUMS digest. A successful portable replay checks derived "
        "arithmetic, not the authenticity of raw observations.\n",
        encoding="utf-8",
    )
    record = {
        "schema": "source412.release-verification/2",
        "tag": TAG,
        "commit": args.commit,
        "assets": {name: sha(args.output / name) for name in PAYLOAD},
        "key_checks": [
            "Exact release inventory and immutable published state",
            "Approved release commit and independent SHA256SUMS digest",
            "Asset hashes and portable evidence arithmetic replay",
        ],
        "tools": ["Python 3.10+ standard library for portable checks", "Native replay uses Python 3.12, Bettong 4.1.0 and Lean 4.35.0"],
        "limitations": [
            "Portable replay checks derived evidence, not raw acquisition or observational truth",
            "Bettong companion replay requires its documented trusted macOS environment",
        ],
    }
    (args.output / "verification.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    names = (*PAYLOAD, "verification.json")
    sums = args.output / "SHA256SUMS"
    sums.write_text("".join(f"{sha(args.output / name)}  {name}\n" for name in names), encoding="ascii")
    print("Unapproved candidate SHA256SUMS SHA-256:", sha(sums))
    print("Review the assets and approve the commit and digest independently before release verification.")


if __name__ == "__main__":
    main()
