"""Plan a Fire quarter, measure a disposable synthetic week or reconcile verified exports."""

import argparse
import os
import tempfile
from pathlib import Path

from . import frame, pilot, quarter, synthetic


def write_once(path, value):
    """Publish a complete file exclusively, even if another run finishes first."""
    with tempfile.NamedTemporaryFile(dir=path.parent) as tmp:
        tmp.write(frame.canonical(value))
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, path)
    print(frame.digest(value), path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("root", type=Path)
    plan.add_argument("manifest", type=Path)
    for pin in ("manifest", "weeks", "policy", "software"):
        plan.add_argument(f"--{pin}-sha256", required=True)
    run = commands.add_parser("pilot")
    run.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    index = commands.add_parser("reconcile")
    index.add_argument("plan", type=Path)
    index.add_argument("--plan-sha256", required=True)
    index.add_argument("receipts", type=Path, nargs=13)
    for command in (plan, run, index):
        command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("output already exists")
    if args.command == "plan":
        result = frame.build_plan(
            args.root, args.manifest, args.manifest_sha256, args.policy_sha256, args.software_sha256, weeks_sha256=args.weeks_sha256
        )
    elif args.command == "pilot":
        pilot.reserve(args.out.parent, 2 * pilot.GIB)
        with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
            folder = Path(tmp) / "inputs"
            synthetic.week(folder)
            result = pilot.measure(folder, args.workers)
    else:
        result = quarter.reconcile(
            frame.parse(args.plan.read_bytes()), [frame.parse(f.read_bytes()) for f in args.receipts], expected_plan_sha256=args.plan_sha256
        )
    write_once(args.out, result)


if __name__ == "__main__":
    main()
