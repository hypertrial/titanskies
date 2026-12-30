"""Opt-in synthetic exchange against an installed Bettong 4.1.0 distribution."""

import argparse
import shutil
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from ingest.bettong_runtime import require_bettong

from . import adapter, second, synthetic
from .frame import START, canonical, digest, file_digest, iso, parse
from .pilot import reserve


def check_words(lines, expected):
    # The engine tolerates one-sided decisions. Structural coverage must match exactly.
    if [tuple(parse(line)) for line in lines] != expected:
        raise ValueError("unexpected structural verdict or gap")


def exercise(folder, count):
    from bettong import Store, pipeline, rules
    from bettong import second as exchange

    reserve(folder, 8 * 2**30)
    tables, claims = adapter.declarations()
    compiled = rules.compile_rules(tables, claims)
    synthetic.week(folder / "fixtures", count)
    slots = []
    sources = []
    with Store(folder / "store") as store:
        for i in range(2016):
            when = START + timedelta(minutes=5 * i)
            slot = dict(utc=iso(when), mode=None, sha256=None, key=None)
            if i < count:
                name = synthetic.name(when, i % 7 == 0)
                sha = store.ingest_file(folder / "fixtures" / name)
                slot.update(mode="M4" if i % 7 == 0 else "M6", sha256=sha, key=when.strftime("ABI-L2-FDCC/%Y/%j/%H/") + name)
                sources.append(dict(id=when.strftime("%Y%m%dT%H%M%SZ"), sha256=sha))
            slots.append(slot)
        week = dict(week=1, slots=slots)
        reader = adapter.Reader(week, digest(week))
        (folder / "week.json").write_bytes(canonical(week))
        shutil.copyfile(second.__file__, folder / "second.py")
        files = [dict(path=file, sha256=file_digest(folder / file)) for file in ("second.py", "week.json")]

        def primary():
            for source in sources:
                sha = source["sha256"]
                by_table = {t["id"]: [] for t in tables}
                held = {t["id"]: [0, 0] for t in tables}
                for row in reader.decode(store.raw_path(sha), {}):
                    unit, table, ref, values = (row[k] for k in ("unit_ref", "table", "ref", "values"))
                    by_table[table].append(dict(ref=ref, values=values))
                    names = adapter.FIELDS[table]
                    held[table][0] += 1
                    held[table][1] += (
                        48 + sum(len(canonical(k)) + 1 for k in names) + len(canonical([unit, table, sha, ref, [values[k] for k in names]]))
                    )
                    yield unit, table, sha, values
                pipeline._require_fits(compiled, held, 0, 1)
                result = rules.read_unit(compiled, "coverage", by_table)
                if result.unavailable or result.reason:
                    raise ValueError("coverage input rejected")

        pairs = list(reader.expected_units({}))
        for audit in (False, True) if count == 3 else (True,):
            other = exchange.run_second(
                folder, files, [sys.executable, "second.py", "week.json"], 1800, sources, tables, claims, store, verdicts=audit
            )
            if exchange.compare_rows(other, primary()) or exchange.compare_pairs(other, pairs):
                raise ValueError("reader exchange mismatch")
            if audit:
                words = [(claim, unit, "SAT" if i < count else "UNAVAILABLE") for i, (claim, unit) in enumerate(pairs)]
                check_words(exchange.pack_lines(other, other.verdict_packs), words)
                diff = exchange.compare_verdicts(other, words)
                if diff or diff.agreed["coverage"] != count:
                    raise ValueError("structural verdict mismatch")
            if not exchange.compare_pairs(other, pairs[:-1]):
                raise ValueError("missing frame position went undetected")
            if audit and count == 3:
                rows = list(primary())
                index = next(i for i, row in enumerate(rows) if row[1] == "block")
                row = rows[index]
                for name, changed in (
                    ("missing", rows[:index] + rows[index + 1 :]),
                    ("duplicate", rows[:index] + [row] + rows[index:]),
                    ("coordinate", rows[:index] + [(*row[:3], dict(row[3], x="999999"))] + rows[index + 1 :]),
                    ("payload", rows[:index] + [(*row[:3], dict(row[3], payload="altered"))] + rows[index + 1 :]),
                ):
                    if not exchange.compare_rows(other, changed):
                        raise ValueError(f"{name} row change went undetected")
                wrong = [(claim, unit, "UNSAT" if i == 0 else word) for i, (claim, unit, word) in enumerate(words)]
                if not exchange.compare_verdicts(other, wrong):
                    raise ValueError("wrong verdict went undetected")
                try:
                    pipeline._require_fits(compiled, {"published": [1, 300], "block": [300, 2**23]}, 0, 1)
                except Exception as exc:
                    if getattr(exc, "code", None) != "unit_too_large":
                        raise
                else:
                    raise ValueError("oversized claim went undetected")
                print("PASS synthetic controls: missing, duplicate, coordinate, payload, pair, verdict, size", flush=True)
            print("PASS synthetic coverage", dict(audit=audit, sources=count, rows=other.rows, pairs=other.pairs), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scans", type=int, choices=(3, 2016), default=3)
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    require_bettong()
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve(strict=True)) as tmp:
        exercise(Path(tmp), args.scans)


if __name__ == "__main__":
    main()
