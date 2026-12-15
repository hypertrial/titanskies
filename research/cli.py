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
    args = parser.parse_args()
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
