import argparse
import json
import shutil

from .protocol import CACHE, FIRE, STUDIES, digest, freeze, windows


def main() -> None:
    parser = argparse.ArgumentParser(description="Local NOAA research. No publication endpoints.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser("freeze")
    sub.add_parser("plan").add_argument("study", choices=STUDIES)
    sub.add_parser("import-survey")
    for command in ("inventory", "fetch", "status"):
        sub.add_parser(command).add_argument("study", choices=STUDIES)
    for command in ("process", "snapshot"):
        sub.add_parser(command).add_argument("study", choices=STUDIES)
    for command in ("report", "verify", "replay", "export", "finalize"):
        op = sub.add_parser(command)
        op.add_argument("study", choices=STUDIES)
        if command == "report":
            op.add_argument("--paired", action="store_true")
        if command == "replay":
            op.add_argument("identifier")
            op.add_argument("--source", action="store_true")
        if command == "export":
            op.add_argument("--include-raw", action="store_true")
    args = parser.parse_args()
    if args.cmd in ("report", "verify", "replay", "export", "finalize"):
        from .reproduction import export, integrity, replay
        from .results import finalize, generate

        if args.cmd == "report":
            result = generate(CACHE, args.study, paired=args.paired)
        elif args.cmd == "verify":
            result = integrity(CACHE, args.study)
        elif args.cmd == "replay":
            result = replay(CACHE, args.study, args.identifier, args.source)
        elif args.cmd == "export":
            result = export(CACHE, args.study, include_raw=args.include_raw)
        else:
            result = finalize(CACHE, args.study)
        print(json.dumps(result))
        if result.get("passed") is False:
            raise SystemExit(2)
        return
    if args.cmd in ("process", "snapshot"):
        from .warehouse import process, snapshot

        if args.cmd == "process":
            process(CACHE, args.study)
        else:
            print(json.dumps(snapshot(CACHE, args.study)))
        return
    if args.cmd in ("inventory", "fetch", "status", "import-survey"):
        from . import archive

        if args.cmd == "import-survey":
            archive.import_survey(CACHE)
            args.study = "survey"
        if args.cmd == "inventory":
            archive.inventory(CACHE, args.study)
        if args.cmd == "fetch":
            archive.acquire(CACHE, args.study)
        print(json.dumps(archive.status(archive.connect(CACHE), args.study)))
        return
    if args.cmd == "doctor":
        print(
            json.dumps(
                dict(root=str(CACHE), free_bytes=shutil.disk_usage(CACHE.parent if CACHE.parent.exists() else CACHE.parents[1]).free)
            )
        )
    elif args.cmd == "freeze":
        print(digest(freeze(CACHE)))
    else:
        print(
            json.dumps(
                {
                    "study": args.study,
                    "nominal": sum(w.limit or int((w.end - w.start).total_seconds() / 60 / FIRE[w.product]) for w in windows(args.study))
                    if args.study in STUDIES[:2]
                    else None,
                }
            )
        )
