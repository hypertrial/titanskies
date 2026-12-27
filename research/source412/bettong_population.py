"""Produce diagnostic Source 412 population projections, never raw qualification."""

import argparse
import hashlib
import heapq
from contextlib import ExitStack
import json
import os
import resource
import re
import shutil
import sys
import time
from pathlib import Path

import duckdb

R = Path(__file__).resolve().parents[3]
D = R / "titanskies-data/source412-v2"
O = R / "output/bettong-412-02/projections"
M = D / "MANIFEST"
DM = R / "publications/papers/source412/evidence/Source412-v1/attribution/methods/daily-inputs.sha256"
MANIFEST = "38fe1621117503f84bfdb7ac212eaf492848ed66a9af33933f64857d6c432f12"
DAILY = "3bdba4e147ade416dd03758f014987a9d349b144e40cfa9280b35d68dddea4bb"


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def pins():
    if sha(M) != MANIFEST or sha(DM) != DAILY:
        raise ValueError("manifest changed")
    entries = dict((name.removeprefix("./"), h) for h, name in (line.split("  ", 1) for line in M.read_text().splitlines()))
    files = {D / "weather.parquet": entries["weather.parquet"]}
    for m in range(202603, 202613):
        p = D / f"other-{m}.parquet"
        files[p] = entries[p.name]
    receipts = sorted((D / "weather").glob("*.sha256"))
    if len(receipts) != 266:
        raise ValueError("expected 266 daily receipts")
    for p in receipts:
        files[p] = entries["weather/" + p.name]
        files[p.with_suffix(".psv")] = p.read_text().split()[1]
    for line in DM.read_text().splitlines():
        h, name = line.split("  ", 1)
        if "/targets-" in name:
            files[R / name] = h
    if len([p for p in files if p.name.startswith("targets-")]) != 11:
        raise ValueError("expected 11 target files")
    return files


def verify(files):
    for pattern in (D / "weather/*.psv", D / "other-*.parquet", R / "titanskies-data/world-order/targets-*.parquet"):
        actual = set(pattern.parent.glob(pattern.name))
        expected = {p for p in files if p.parent == pattern.parent and p.match(pattern.name)}
        if actual != expected:
            raise ValueError(f"unpinned or missing inputs: {pattern}")
    for p, expected in files.items():
        if sha(p) != expected:
            raise ValueError(f"changed input: {p}")
    if sha(M) != MANIFEST or sha(DM) != DAILY:
        raise ValueError("manifest changed")


def candidate_sql(path: Path, day: str, parquet: bool) -> str:
    """Project one physical source day, assigning ordinals before sorting."""
    if not re.fullmatch(r"[0-9]{8}", day):
        raise ValueError("invalid day")
    quoted = "'" + str(path).replace("'", "''") + "'"
    if parquet:
        source = f"""SELECT [sid,stamp] parts,t,w,p,
            row_number() OVER (PARTITION BY filename ORDER BY file_row_number) n
            FROM read_parquet({quoted},file_row_number=true)
            WHERE filename='weather/{day}.psv'"""
    else:
        if path.name != day + ".psv":
            raise ValueError("source day mismatch")
        source = f"""SELECT string_split(raw,' ') parts,t,w,p,ordinality n
            FROM read_csv({quoted},filename=true,delim='|',header=false,quote='',
            columns={{'raw':'VARCHAR','t':'INT','w':'INT','p':'INT','d':'INT'}}) WITH ORDINALITY"""
    return f"""SELECT (epoch(strptime(parts[2],'%Y%m%d%H%M'))/60)::BIGINT epoch_minute,
        '{day}:'||n::VARCHAR key,parts[1] sid,
        CASE WHEN t=-1 THEN NULL ELSE (t-27315)*10 END t,
        CASE WHEN w=-1 THEN NULL ELSE w*100 END w,
        CASE WHEN p=-1 THEN NULL ELSE p*100 END p
        FROM ({source}) ORDER BY epoch_minute,key"""


def bounded_write(stream, data, remaining):
    if len(data) > remaining or stream.write(data) != len(data):
        raise ValueError("projection exceeded its reserved bytes or short write")
    return remaining - len(data)


def check_memory():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "linux":
        peak *= 1024
    if peak >= 3_000_000_000:
        raise MemoryError("projection process exceeded memory limit")
    return peak


def copy_rows(connection, sql, dest, remaining):
    # The spill manager has a separate bound. Count all output before it
    # reaches the filesystem so temporary growth cannot evade a polling loop.
    result = connection.execute(sql)
    with dest.open("xb") as stream:
        while rows := result.fetchmany(8192):
            check_memory()
            batch = bytearray()
            for row in rows:
                fields = ["" if v is None else str(v) for v in row]
                if any("\t" in v or "\n" in v or "\r" in v for v in fields):
                    raise ValueError("invalid projected field")
                batch.extend(("\t".join(fields) + "\n").encode("ascii"))
            remaining = bounded_write(stream, batch, remaining)
    return remaining


def admit_reservations(existing_bytes: int, output_bounds: tuple[int, ...], spill_bound: int, limit: int) -> int:
    """Check joint conservative reservations, including retained allocation."""
    values = (existing_bytes, spill_bound, limit, *output_bounds)
    if any(type(n) is not int or n < 0 for n in values) or not output_bounds:
        raise ValueError("invalid reservation")
    total = existing_bytes + spill_bound + sum(output_bounds)
    if total >= limit:
        raise ValueError("joint storage reservation exceeds limit")
    return total


def reserve(destination, retained, subset):
    # One active sorted set, two result tables per side and a separate
    # allowance for DuckDB spill, file rounding, metadata and receipt.
    candidate, target = (10_000_000, 1_000_000) if subset else (1_800_000_000, 40_000_000)
    bound = admit_reservations(0, (candidate, candidate, target, target, candidate, 100_000_000), 3_000_000_000, 9_000_000_000)
    admit_reservations(retained, (bound,), 0, 200_000_000_000)
    if shutil.disk_usage(destination.parent).free <= bound:
        raise ValueError("insufficient free space")
    return candidate, target, bound


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--subset", action="store_true")
    parser.add_argument("--candidate-a-only", action="store_true")
    parser.add_argument("--target-b-only", action="store_true")
    parser.add_argument("--destination", type=Path, required=True, help="fresh independent destination")
    parser.add_argument(
        "--retained-upper-bytes",
        required=True,
        type=int,
        help="verified upper bound for all retained and concurrent allocation outside this job",
    )
    args = parser.parse_args()
    destination = args.destination.resolve(strict=False)
    retained = O.resolve(strict=True)
    if destination == retained or destination in retained.parents or retained in destination.parents:
        raise ValueError("destination must be independent of retained evidence")
    if destination.exists():
        raise ValueError("destination must be fresh")
    if args.retained_upper_bytes <= 0 or (args.candidate_a_only and args.target_b_only):
        raise ValueError("invalid admission or selections")
    candidate_bound, target_bound, reservation = reserve(destination, args.retained_upper_bytes, args.subset)
    destination.mkdir(mode=0o700)
    prefix = (
        "subset4"
        if args.subset
        else ("full3-target-audit" if args.target_b_only else ("full3-audit" if args.candidate_a_only else "full4"))
    )
    if any(destination.glob(prefix + "-*")):
        raise ValueError("output already exists")
    start = time.monotonic()
    sources = pins()
    verify(sources)

    tmp = destination / (prefix + "-scratch")
    tmp.mkdir()
    con = duckdb.connect(
        config={
            "threads": 1,
            "memory_limit": "1200MB",
            "temp_directory": str(tmp),
            "max_temp_directory_size": "3GB",
            "preserve_insertion_order": True,
        }
    )

    def q(s):
        return "'" + str(s).replace("'", "''") + "'"

    # For the subset, target records are limited to one UTC day.
    filter_a = " AND stamp LIKE '20260923%'" if args.subset else ""
    filter_b = " AND stamp LIKE '20260923%'" if args.subset else ""
    ta = f"SELECT file_no,row_no,sid,stamp,pt t,pw w,pp p FROM read_parquet({q(R / 'titanskies-data/world-order/targets-*.parquet')}) WHERE edition='18' AND outcome='triple'{filter_a}"
    tb = f"""SELECT file_no,row_no,sid,stamp,max(published) FILTER (WHERE tag=-1) t,max(published) FILTER (WHERE tag=-2) w,max(published) FILTER (WHERE tag=-3) p
      FROM read_parquet({q(D / "other-*.parquet")}) WHERE reports=1 AND verdict IN (1,2){filter_b}
      GROUP BY file_no,row_no,sid,stamp HAVING count(DISTINCT variable)=3 AND countif(verdict=2)=3 AND bool_and(mc IS NULL AND qc IS NULL) AND min(wind_min)=2038 AND max(wind_max)=2038"""
    target = """SELECT (epoch(strptime(stamp,'%Y%m%d%H%M'))/60)::BIGINT epoch_minute,file_no::VARCHAR||':'||row_no::VARCHAR key,sid,t,w,p FROM ({source}) ORDER BY epoch_minute,key"""
    outputs = {}
    jobs = [("candidate-a", None), ("candidate-b", None), ("target-a", target.format(source=ta)), ("target-b", target.format(source=tb))]
    if args.candidate_a_only and args.target_b_only:
        raise ValueError("conflicting selections")
    if args.candidate_a_only:
        jobs = jobs[:1]
    if args.target_b_only:
        jobs = jobs[-1:]
    for name, query in jobs:
        path = destination / (prefix + "-" + name + ".tsv")
        phase = time.monotonic()
        cap = candidate_bound if name.startswith("candidate") else target_bound
        scratch_left = cap

        def copy(sql, dest):
            nonlocal scratch_left
            scratch_left = copy_rows(con, sql, dest, scratch_left)

        if name.startswith("candidate"):
            runs = []
            source_paths = [D / "weather/20260923.psv"] if args.subset else sorted((D / "weather").glob("*.psv"))
            for source_path in source_paths:
                sql = candidate_sql(D / "weather.parquet" if name.endswith("b") else source_path, source_path.stem, name.endswith("b"))
                run = tmp / (source_path.stem + ".tsv")
                copy(sql, run)
                runs.append(run)

            def key(line):
                stamp, occurrence, _ = line.split(b"\t", 2)
                return int(stamp), occurrence

            with ExitStack() as stack, path.open("xb") as dest:
                streams = [stack.enter_context(run.open("rb")) for run in runs]
                for line in heapq.merge(*streams, key=key):
                    cap = bounded_write(dest, line, cap)
            for run in runs:
                run.unlink()
        elif name == "target-b" and not args.subset:
            runs = []
            for month in range(202603, 202613):
                monthly = tb.replace(str(D / "other-*.parquet"), str(D / f"other-{month}.parquet"))
                run = tmp / (str(month) + ".tsv")
                copy(target.format(source=monthly), run)
                runs.append(run)

            def key(line):
                stamp, occurrence, _ = line.split(b"\t", 2)
                return int(stamp), occurrence

            with ExitStack() as stack, path.open("xb") as dest:
                streams = [stack.enter_context(run.open("rb")) for run in runs]
                for line in heapq.merge(*streams, key=key):
                    cap = bounded_write(dest, line, cap)
            for run in runs:
                run.unlink()
        else:
            copy(query, path)
        with path.open("rb") as f:
            h = hashlib.sha256()
            rows = 0
            prior = None
            for line in f:
                h.update(line)
                parts = line.rstrip(b"\n").split(b"\t")
                if (
                    len(parts) != 6
                    or not line.endswith(b"\n")
                    or not parts[0].lstrip(b"-").isdigit()
                    or len(parts[2]) != 5
                    or not parts[2].isdigit()
                ):
                    raise ValueError((name, "invalid row", line[:200]))
                key = (int(parts[0]), parts[1])
                if prior is not None and key <= prior:
                    raise ValueError((name, "unordered or duplicate", key))
                prior = key
                rows += 1
        outputs[name] = {"rows": rows, "size": path.stat().st_size, "sha256": h.hexdigest(), "seconds": time.monotonic() - phase}
        print(name, outputs[name], flush=True)
    con.close()
    tmp.rmdir()
    verify(sources)
    for name in outputs:
        path = destination / (prefix + "-" + name + ".tsv")
        if sha(path) != outputs[name]["sha256"] or path.stat().st_size != outputs[name]["size"]:
            raise ValueError("projection changed before receipt")
    for kind in ("candidate", "target"):
        if kind + "-a" in outputs and kind + "-b" in outputs:
            if any(outputs[kind + "-a"][k] != outputs[kind + "-b"][k] for k in ("rows", "size", "sha256")):
                raise ValueError("projections disagree")
    receipt = {
        "mode": prefix,
        "inputs": {str(k.relative_to(R)): v for k, v in sources.items()},
        "manifest": MANIFEST,
        "daily_manifest": DAILY,
        "outputs": outputs,
        "elapsed": time.monotonic() - start,
        "reservation": reservation,
        "retained_upper": args.retained_upper_bytes,
        "peak_rss_bytes": check_memory(),
        "limitations": "Diagnostic indexed projections only; not independent raw qualification. The caller must validate original order and enforce the aggregate resource envelope separately.",
    }
    payload = (json.dumps(receipt, indent=2) + "\n").encode()
    with (destination / (prefix + "-receipt.json")).open("xb") as stream:
        bounded_write(stream, payload, 1_000_000)
    print("DONE", receipt["elapsed"], flush=True)


if __name__ == "__main__":
    main()
