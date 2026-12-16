"""Install a pinned NOAA BUFR decoder in a user-selected local study directory.

Run with Python: decoder_bootstrap.py STUDY_ROOT MICROMAMBA_TAR_BZ2
The tarball is the pinned osx-arm64 bootstrap identified by MICROMAMBA_SHA256.
Package transfers are subject to the study's global network budget and must be
reserved by the caller before invoking this command.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
import tarfile
from pathlib import Path

MICROMAMBA_SHA256 = "acef4eaab19ec2174ad5a449e5aad981ca326270db819502ff096a92fc31caa6"


def install(root: Path, archive: Path) -> None:
    if hashlib.sha256(archive.read_bytes()).hexdigest() != MICROMAMBA_SHA256:
        raise ValueError("Unexpected micromamba archive hash")
    tools = root / "tools"
    binary = tools / "bin/micromamba"
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:bz2") as tar:
        member = tar.getmember("bin/micromamba")
        if not member.isfile() or member.size > 100 * 1024 * 1024:
            raise ValueError("Unexpected micromamba binary")
        source = tar.extractfile(member)
        if source is None:
            raise ValueError("Missing micromamba binary")
        binary.write_bytes(source.read())
    binary.chmod(0o755)
    subprocess.run(
        [str(binary), "create", "-y", "-p", str(tools / "ncep"), "--file", str(Path(__file__).with_name("decoder_lock_osx_arm64.txt"))],
        check=True,
        env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "MAMBA_ROOT_PREFIX": str(tools / "mamba")},
    )


if __name__ == "__main__":
    install(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
