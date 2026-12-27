"""Private Table 1 diagnostic with installed Bettong and a durable agreement barrier."""

import argparse
import hashlib
import os
import resource
import stat
import time
from pathlib import Path

from bettong.canonical import loads_strict
from bettong.ledger import Actor
from bettong.population import Projection, Search
from bettong.population_run import run_search

MODES = ("subset", "subset2", "subset3", "subset4", "full3", "full4", "edition21")


def run(directory: Path, output: Path, mode: str, pin: str, session: str, weather: Path | None = None) -> None:
    if mode not in MODES or (weather is not None) != (mode == "edition21"):
        raise ValueError("supply the separate weather projection directory only for edition21")
    start = time.monotonic()
    actor = Actor("operator", "source412-search", session)

    def read_receipt():
        path = directory / f"{mode}-receipt.json"
        limit = 1048576
        with open(path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)) as src:
            info = os.fstat(src.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
                raise ValueError("invalid projection receipt")
            data = src.read(limit + 1)
            if len(data) != info.st_size or not os.path.samestat(info, path.lstat()):
                raise ValueError("projection receipt changed")
            return data

    source = read_receipt()
    if hashlib.sha256(source).hexdigest() != pin:
        raise ValueError("changed projection receipt")
    receipt = loads_strict(source)
    if receipt["mode"] != mode:
        raise ValueError("different projection mode")

    def projection(name):
        a, b = (receipt["outputs"][name + "-" + suffix] for suffix in "ab")
        if any(a[k] != b[k] for k in ("sha256", "size", "rows")):
            raise ValueError("reader receipts disagree")
        return Projection(a["sha256"], a["size"], a["rows"])

    plan = Search(pin, projection("target"), projection("candidate"), 3, (-1440, 0, 1440), 512_000_000)
    target_count = 716724 if mode == "edition21" else 708786
    if mode in ("full3", "full4", "edition21") and (plan.targets.rows, plan.candidates.rows) != (target_count, 36727646):
        raise ValueError("wrong historical coverage")

    def path(name, side):
        kind = f"{name}-{side}"
        prefix = mode
        if mode == "full3":
            prefix = {"target-a": "full2", "candidate-a": "full3-audit"}.get(kind, mode)
        if weather is not None and name == "candidate":
            return weather / ("full3-audit-candidate-a.tsv" if side == "a" else "full3-candidate-b.tsv")
        return directory / f"{prefix}-{kind}.tsv"

    candidate_head = run_search(
        plan,
        "source412-table1-dec21" if mode == "edition21" else "source412-table1",
        actor,
        output,
        (path("target", "a"), path("target", "b")),
        (path("candidate", "a"), path("candidate", "b")),
        provenance_path=directory / f"{mode}-receipt.json",
    )
    print(
        {"seq": 3, "hash": candidate_head},
        time.monotonic() - start,
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--weather", type=Path, help="frozen full3 weather directory for edition21")
    parser.add_argument("pin")
    parser.add_argument("session")
    run(**vars(parser.parse_args()))
