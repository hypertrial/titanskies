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
    args = parser.parse_args()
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
