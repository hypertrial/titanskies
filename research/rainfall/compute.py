"""Independent decoding checkpoints. Only checksummed, identity-validated inputs are accepted."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import netCDF4
import psutil

from research.protocol import digest, sha

from . import primary, secondary, study
from . import store as st


def fingerprint(*names: str) -> str:
    # Trailing type comments do not change decoder execution.
    def source(name: str) -> str:
        data = Path(__file__).with_name(name + ".py").read_bytes()
        return hashlib.sha256(b"\n".join(line.split(b"  # type:", 1)[0] for line in data.split(b"\n"))).hexdigest()

    return digest({k: source(k) for k in names})


def validate(path: Path, row: dict) -> str:
    with netCDF4.Dataset(path) as f:
        if f.dataset_name != row["url"].split("/")[-1] or f["RRQPE"].shape != (5424, 5424):
            raise ValueError("Unexpected full-disk identity")
        for attr, key in (("time_coverage_start", "start"), ("time_coverage_end", "end")):
            if abs((datetime.fromisoformat(getattr(f, attr)) - datetime.fromisoformat(row[key])).total_seconds()) >= 1:
                raise ValueError("Scan interval mismatch")
        if row["product"] == "legacy":
            if f.platform_ID != row["sat"]:
                raise ValueError("Wrong satellite")
            v = f.variables.get("algorithm_product_version_container")
            return str(getattr(v, "algorithm_version", "unknown")) + "/" + str(getattr(v, "product_version", "unknown"))
        if f.platform.replace("GOES ", "G") != row["sat"]:
            raise ValueError("Wrong Enterprise platform")
        return str(f.dataset_name.split("_")[1])


def pack(p: Path, a: dict) -> None:
    data = zlib.compress(json.dumps(a, sort_keys=True, allow_nan=False, separators=(",", ":")).encode(), 2)
    p.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        f.write(hashlib.sha256(data).digest() + data)
    os.replace(f.name, p)


def unpack(p: Path) -> dict:
    buf = p.read_bytes()
    if buf[:32] != hashlib.sha256(buf[32:]).digest():
        raise ValueError("Damaged result " + p.name)
    return dict(json.loads(zlib.decompress(buf[32:])))


def checkpoint(root: Path, h: str, rev: str) -> Path:
    return st.checked(root, root / "decoded" / rev / h[:2] / (h + ".z"))


def decode(job: tuple) -> tuple[str, str]:
    root, row, path, h, rev = job
    try:
        if sha(path) != h:
            raise ValueError("Input digest mismatch")
        version = validate(path, row)
        first = primary.read(path, row["product"])
        second = secondary.read(path, row["product"])
        for k in ("hist", "hist_bit0"):
            if first[k] == second[k]:
                second[k] = "same"
        pack(checkpoint(root, h, rev), dict(first=first, second=second, version=version, sha=h, readers=rev, url=row["url"]))
        return row["url"], ""
    except Exception as exc:
        return row["url"], str(exc)[:400]


def readers() -> str:
    return fingerprint("primary", "secondary")


def policy() -> str:
    return fingerprint("primary", "secondary", "science", "proof")


def read_pair(root: Path, h: str, url: str) -> dict:
    rev = readers()
    d = unpack(checkpoint(root, h, rev))
    if (d["sha"], d["readers"], d["url"]) != (h, rev, url):
        raise ValueError("Stale reader checkpoint")
    for k in ("hist", "hist_bit0"):
        if d["second"][k] == "same":
            d["second"][k] = d["first"][k]
    return d


def capacity(root: Path, workers: int) -> int:
    import fcntl

    busy = False
    lock = root.parent / "wind-propagation-1/study.lock"
    if lock.exists():
        with lock.open("rb") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                busy = True
    available = psutil.virtual_memory().available
    return min(workers, 4 if busy else 6, max(1, int((available - 800 * st.MIB) // (460 * st.MIB))))


def jobs(root: Path, phases: list[str], only_local: bool = False) -> list:
    with st.db(root) as c:
        return [
            dict(x)
            for x in c.execute(
                """select s.*,coalesce(prior_sha,a.sha) as h,a.path,a.resident from sources s
        left join assets a on a.url=s.url where phase in ("""
                + ",".join("?" for _ in phases)
                + ") order by prior_sha is null,abs(julianday(start)-julianday('2025-05-21 17:00'))",
                phases,
            )
            if not only_local or x["prior_sha"] or x["resident"]
        ]


def local_decode(root: Path, phases: list[str], workers: int, *, follow: bool = False) -> dict:
    rev = readers()
    failures = set()
    done = 0
    last = 0
    with ProcessPoolExecutor(workers) as pool:
        while True:
            todo = []
            for row in jobs(root, phases, True):
                h = row["h"]
                if checkpoint(root, h, rev).exists() or h in failures:
                    continue
                path = study.original(root, h) if row["prior_sha"] else root / row["path"]
                todo.append((root, row, path, h, rev))
            for i in range(0, len(todo), 48):
                st.guard(root, 48 * st.MIB)
                group = todo[i : i + 48]
                while group:
                    n = capacity(root, workers)
                    for j, (url, error) in zip(group[:n], pool.map(decode, group[:n]), strict=True):
                        if error:
                            failures.add(j[3])
                            st.issue(root, "decode/" + url, error)
                        else:
                            done += 1
                            st.issue(root, "decode/" + url)
                    group = group[n:]
                if done - last >= 200 or failures and not last:
                    print("decoded", done, "errors", len(failures), flush=True)
                    last = done
            if not follow or (root / "stop-follow").exists():
                break
            if not todo:
                if not any(row["h"] is None for row in jobs(root, phases)):
                    break
                time.sleep(8)
    return dict(decoded=done, errors=len(failures))


if __name__ == "__main__":
    from research import storage

    root = storage.current() / "rainfall-1"
    with storage.writer_lock(root.parent):
        print(local_decode(root, ["discovery", "census", "control", "holdout"], 6, follow=True))
