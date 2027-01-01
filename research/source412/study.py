"""Private native diagnostic only; not a production or scientific acceptance gate."""

import argparse
import contextlib
import hashlib
import json
import os
import stat
import sys
import sysconfig
import time
from pathlib import Path

REFERENCE = "8d5a3a9c4aa84eaacc5f5f1632ad66534b01c5f39377dbcaebb1601d6b387de4"


@contextlib.contextmanager
def _regular(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("expected a regular file")
        yield stream
        for current in (os.fstat(fd), path.lstat()):
            if not os.path.samestat(info, current) or (info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
                current.st_size,
                current.st_mtime_ns,
                current.st_ctime_ns,
            ):
                raise ValueError("input changed during read")


def _unique_pairs(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate key in study plan")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "mode", choices=("witness", "order", "december18", "paper", "census21", "december21", "history", "prefix", "investigation")
    )
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cohort", type=Path)
    parser.add_argument("--order", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--edition")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--deadline-monotonic", type=float, help="shared absolute monotonic deadline for the integrated study")
    args = parser.parse_args()
    if args.deadline_monotonic is not None:
        if args.mode != "investigation" or not 0 < args.deadline_monotonic - time.monotonic() <= 3600:
            parser.error("expected a future investigation deadline within one hour")
    full = (args.evidence, args.plan, args.plan_sha256)
    population = args.mode in ("december18", "december21", "investigation")
    if population and not all(full):
        parser.error(f"{args.mode} requires --evidence, --plan and --plan-sha256")
    if not population and (args.plan is not None or args.plan_sha256 is not None):
        parser.error("only december18, december21 and investigation accept plan options")
    if args.mode == "paper" and (args.order is None or args.evidence is None):
        parser.error("paper requires --order and --evidence")
    if args.mode != "paper" and args.order is not None:
        parser.error("only paper accepts --order")
    if args.mode in ("census21", "history") and args.evidence is None:
        parser.error(f"{args.mode} requires --evidence")
    if args.mode in ("history", "prefix") and not args.edition:
        parser.error(f"{args.mode} requires --edition YYYYMMDD")
    if args.mode not in ("history", "prefix") and args.edition is not None:
        parser.error("only history and prefix accept --edition")
    if args.mode in ("witness", "order", "prefix") and args.evidence is not None:
        parser.error(f"{args.mode} does not accept --evidence")
    if args.mode == "order" and (args.cohort is None or args.reference is None):
        parser.error("order requires --cohort and --reference")
    if args.mode != "order" and (args.cohort is not None or args.reference is not None):
        parser.error("only order accepts --cohort or --reference")
    if sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.dont_write_bytecode:
        raise ValueError("requires isolated Python 3.12 with bytecode disabled")
    import bettong

    installed = Path(sysconfig.get_path("purelib")).resolve()
    if Path(bettong.__file__).resolve().parent != installed / "bettong" or bettong.__version__ != "4.2.1":
        raise ValueError("Bettong v4.2.1 must be imported from installed site-packages")
    sys.path.append(str(Path(__file__).resolve().parents[2]))
    if args.mode == "prefix":
        from research.source412 import study_paper, study_prefix

        if study_paper.PRIVATE not in args.output.parents:
            raise ValueError("unexpected prefix destination")
        study_paper._private_dir(args.output.parent)
        with args.output.open("x", encoding="utf-8") as out:
            result = study_prefix.run(args.data, args.edition, deadline=time.monotonic() + 3600)
            json.dump(result, out, sort_keys=True)
            out.write("\n")
        print(json.dumps({"diagnostic": "prefix", "result": result}, sort_keys=True))
        return
    if args.mode == "history":
        from research.source412 import study_history

        deadline = time.monotonic() + 3600
        result = study_history.census(args.data, args.evidence, args.output, args.edition, deadline=deadline)
        if args.edition == "20260502":
            from research.source412 import study_may02

            result["fm12"] = study_may02.run(args.data, args.output, deadline=deadline)
        print(json.dumps({"diagnostic": "Historical station archive", "result": result}, sort_keys=True))
        return
    if args.mode == "census21":
        from research.source412 import study_census21

        result = study_census21.run(args.data, args.evidence, args.output, deadline=time.monotonic() + 3600)
        print(json.dumps({"diagnostic": "December 21 station census", "result": result}, sort_keys=True))
        return
    if args.mode == "paper":
        from research.source412 import study_paper

        result = study_paper.run(args.data, args.evidence, args.output, args.order, deadline=time.monotonic() + 3600)
        print(json.dumps({"diagnostic": "December 18 paper controls", "result": result}, sort_keys=True))
        return
    if population:
        with _regular(args.plan) as stream:
            raw = stream.read(16385)
        if len(raw) > 16384 or hashlib.sha256(raw).hexdigest() != args.plan_sha256:
            raise ValueError("unexpected study plan")
        start = time.monotonic()
        if args.mode in ("december18", "investigation"):
            from research.source412 import study_december18 as edition

            title = "December 18 integrated diagnostic" if args.mode == "investigation" else "December 18 Table 1"
        else:
            from research.source412 import study_december21 as edition

            title = "December 21 projected Table 1"
        # Keep the station pipes draining while Python checks ordered rows.
        interval = sys.getswitchinterval()
        try:
            if args.mode == "investigation":
                sys.setswitchinterval(min(interval, 0.001))
            result = edition.run(
                args.data,
                args.evidence,
                args.output,
                json.loads(raw, object_pairs_hook=_unique_pairs),
                deadline=args.deadline_monotonic if args.deadline_monotonic is not None else start + 3600,
                **({"include_paper": True} if args.mode == "investigation" else {}),
            )
        finally:
            sys.setswitchinterval(interval)
        print(json.dumps({"diagnostic": title, "result": result}, sort_keys=True))
        return
    _case(args.mode, args.data, args.output, cohort=args.cohort, reference_path=args.reference)
    print(json.dumps({"diagnostic": args.mode, "success": True}, separators=(",", ":")))


def _case(mode, data, path, *, cohort=None, reference_path=None):
    from research.source412 import bettong_order, bettong_witness

    if mode == "order":
        with _regular(reference_path) as reference:
            if os.fstat(reference.fileno()).st_size > 32_000_000 or hashlib.file_digest(reference, "sha256").hexdigest() != REFERENCE:
                raise ValueError("order output differs from pinned reference or line count")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as output:
        if mode == "witness":
            result = bettong_witness.investigate(data)
            if tuple(result["triple_matches"]) != ("57125",) or result["published_minus_report"] != {
                "57125": (0, 0, 0, 3),
                "57127": (26, 15, -121, 0),
            }:
                raise ValueError("unexpected witness comparison")
            json.dump(result, output, sort_keys=True, separators=(",", ":"))
            output.write("\n")
        else:
            with contextlib.redirect_stdout(output):
                bettong_order.run(data, cohort)
    if mode == "order":
        digest = hashlib.sha256()
        lines = 0
        equal = True
        with _regular(reference_path) as reference, _regular(path) as output:
            while True:
                expected = reference.read(1024 * 1024)
                actual = output.read(1024 * 1024)
                digest.update(expected)
                lines += actual.count(b"\n")
                equal = equal and actual == expected
                if not expected and not actual:
                    break
        if digest.hexdigest() != REFERENCE or not equal or lines != 708786:
            raise ValueError("order output differs from pinned reference or line count")


if __name__ == "__main__":
    main()
