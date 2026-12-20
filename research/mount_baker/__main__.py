"""Create a fresh external workspace. Never stage evidence alongside project sources."""

import argparse
import shutil
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parents[1]


def initialize(destination: Path) -> Path:
    target = destination.expanduser().resolve()
    if target.is_relative_to(REPO) or target.exists():
        raise ValueError("Choose a new directory outside the repository")
    sources = PACKAGE / "sources"
    scripts = sorted(p for p in sources.rglob("*") if "__pycache__" not in p.parts)
    for path in scripts:
        if path.is_symlink() or not path.resolve().is_relative_to(sources):
            raise ValueError(f"Unexpected link in replay sources: {path}")
        if path.is_file() and path.suffix.lower() not in {".py", ".sh", ".f90", ".md"}:
            raise ValueError(f"Unexpected replay source: {path}")
    target.mkdir(parents=True)
    for path in scripts:
        if path.is_file():
            dest = target / path.relative_to(sources)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if not __debug__ or sys.version_info < (3, 12):
        parser.error("Use Python 3.12 or newer without optimization, validation uses assertions")
    try:
        print(initialize(args.destination))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
