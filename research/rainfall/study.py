"""Frozen selection, NOAA source identities and resumable read-only acquisition."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from research.protocol import CUTS, HOSTS, digest, parse, sha

from . import store as st

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
STEP = timedelta(minutes=10)
SEED = "rain-20250521-v1"
L = "legacy"
E = "enterprise"
DOCS = {
    "pug25": "https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v2.5.pdf",
    "pug30": "https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf",
    "deployment": "https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1515.html",
    "retirement": "https://www.ospo.noaa.gov/data/messages/2026/10/MSG_20261030_1330.html",
    "enterprise": "https://www.star.nesdis.noaa.gov/smcd/emb/ff/SCaMPR.php",
    "algorithm": "https://www.nesdis.noaa.gov/s3/2025-12/ATBD_GOES-R_Rainrate_v2.6_Oct2013.pdf",
}


def discovery(root: Path) -> list[dict]:
    path = root.parent / "rollout-2/report/results.parquet"
    if not path.is_file():
        return []
    rows = duckdb.execute(
        "select satellite, url,sha,raw,calculated from read_parquet(?) where product='ABI-L2-RRQPEF' and stat='mean' order by url",
        parameters=[str(path)],
    ).fetchall()
    return [dict(sat=s, url=u, sha=h, mean=m, all_mean=a) for s, u, h, m, a in rows]


def freeze(root: Path) -> dict:
    if (root / "plan.json").exists():
        plan = st.load(root / "plan.json")
        if plan["discovery"] != digest(st.load(root / "discovery.json")):
            raise ValueError("Prior study changed")
        return plan
    prior = discovery(root)
    st.seal(root / "discovery.json", prior)
    plan = dict(
        seed=SEED,
        discovery=digest(prior),
        references=DOCS,
        end=datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).isoformat(),
        cuts={s: t.isoformat() for s, t in CUTS.items()},
        budgets=st.LIMITS,
        retained=20,
        temp=4,
        reserve=40,
        selection=(
            "Scan starts, 14 days either side, +/-7 day placebos, 24h controls centered +/-28d, newest creation. "
            "Exclude discovery and crossing scans from confirmation. One in five seeded census hours held out, "
            "two daily at opposite rotating hours. Earlier controls 4 per month, 2021 G17 and 2024 G16."
        ),
        enterprise="Matched +/-24h around deployment and transitions, two daily from public coverage through frozen end.",
        expansion=(
            "Screen-only valid/masked mean, volume fill, closer wet vs all mean and version changes. +/-24h, "
            "widen to 7d if persistent two days within budget. Seven consecutive paired days for recovery."
        ),
        hypotheses=[
            "dry pixels included",
            "threshold >1",
            "packing and clipping",
            "initial zero",
            "quality bit",
            "missing contamination",
            "partial blocks",
            "metadata only",
            "changed specification",
        ],
        controls=(
            "Temperature +/-24 h for >=50 percentage point invalid-minimum shift or same signature. Compare "
            "frozen fire proof. Ground radar selection frozen before satellite cases, two of six pairs reserved."
        ),
        standard=(
            "Guide 5.17 exclusive 0..100, rain >1 vs declaration vs all-good. Require two readers, reconciled "
            "complete inputs and impossibility with rounding and clipping. Operational impact needs linked use "
            "and controlled deterioration."
        ),
    )
    st.seal(root / "plan.json", plan)
    with st.db(root) as c:
        for item in prior:
            sat, _, a, b, z = parse(item["url"])
            p = original(root, item["sha"])
            c.execute(
                "insert or ignore into sources values(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    item["url"],
                    L,
                    sat,
                    a.isoformat(),
                    b.isoformat(),
                    z.isoformat(),
                    slot(a).isoformat(),
                    p.stat().st_size if p.exists() else 0,
                    "",
                    "discovery",
                    item["sha"],
                ),
            )
    return plan


def original(root: Path, h: str) -> Path:
    if not re.fullmatch("[a-f0-9]{64}", h):
        raise ValueError("Unsafe prior hash")
    return st.checked(root.parent, root.parent / "raw" / h[:2] / (h + ".nc"))


def slot(t: datetime) -> datetime:
    return t.replace(minute=t.minute // 10 * 10, second=0, microsecond=0)


def midnight(t: datetime) -> datetime:
    return t.replace(hour=0, minute=0, second=0, microsecond=0)


def days(start: datetime, end: datetime) -> Iterator[datetime]:
    day = midnight(start)
    while day < end:
        yield day
        day += DAY


def times(start: datetime, end: datetime) -> Iterator[datetime]:
    t = slot(start)
    if t < start:
        t += STEP
    while t < end:
        yield t
        t += STEP


def enterprise_time(s: str) -> datetime:
    return datetime.strptime(s[:-1], "%Y%m%d%H%M%S").replace(tzinfo=UTC, microsecond=int(s[-1]) * 100000)


def listing(root: Path, product: str, sat: str, d: datetime) -> list[tuple]:
    host = HOSTS[sat] if product == L else st.ENTERPRISE
    prefix = d.strftime("ABI-L2-RRQPEF/%Y/%j/" if product == L else sat + "/ABI-L2-FLDK-RRQPE-AWIPS/%Y/%m/%d/")
    url = f"https://{host}/?list-type=2&prefix={prefix}"
    raw = st.fetch(root, url, 512 * 1024, "metadata", protect=True)
    try:
        return parse_listing(raw, prefix, host, product, sat, d)
    except (ET.ParseError, ValueError):
        # Only the rejected listing is disposable. Preserve transfer charges.
        with st.LOCK, st.db(root) as c:
            c.execute("begin immediate")
            record = c.execute("select sha from assets where url=? and category='metadata'", (url,)).fetchone()
            if record and record[0] == sha(raw):
                raw.unlink()
                c.execute("delete from assets where url=?", (url,))
        raise


def parse_listing(raw: Path, prefix: str, host: str, product: str, sat: str, d: datetime) -> list[tuple]:
    tree = ET.fromstring(raw.read_bytes())
    if tree.findtext("{*}KeyCount") not in (None, str(len(tree.findall("{*}Contents")))):
        raise ValueError("Catalog entry count mismatch")
    if tree.findtext("{*}IsTruncated") != "false" or tree.findtext("{*}Prefix") != prefix:
        raise ValueError("Partial catalog")
    items = []
    for f in tree.findall("{*}Contents"):
        key = f.findtext("{*}Key") or ""
        if not key.startswith(prefix) or not key.endswith(".nc"):
            continue
        src = "https://" + host + "/" + key
        if product == L:
            s, _, a, b, z = parse(src)
            if s != sat:
                raise ValueError("Wrong satellite")
        else:
            m = re.fullmatch(re.escape(prefix) + r"\d{2}/RRQPEF_v\d+r\d+_" + sat.lower() + r"_s(\d{15})_e(\d{15})_c(\d{15})\.nc", key)
            if not m:
                raise ValueError("Unknown Enterprise key " + key)
            a, b, z = map(enterprise_time, m.groups())
        if midnight(a) != d or not a <= b <= z:
            raise ValueError("Bad source interval")
        items.append(
            (
                src,
                product,
                sat,
                a.isoformat(),
                b.isoformat(),
                z.isoformat(),
                slot(a).isoformat(),
                int(f.findtext("{*}Size") or "0"),
                (f.findtext("{*}ETag") or "").strip('"'),
            )
        )
    return items


def catalog(root: Path, task: tuple) -> None:
    product, sat, d = task
    k = (product, sat, d.date().isoformat())
    issue = "/".join(k)
    try:
        with st.db(root) as c:
            if c.execute("select 1 from catalogs where product=? and sat=? and day=?", k).fetchone():
                return
        items = listing(root, product, sat, d)
        with st.db(root) as c:
            c.executemany(
                "insert into sources values(?,?,?,?,?,?,?,?,?,'',null) on conflict(url) do update set etag=excluded.etag,size=excluded.size",  # noqa: E501
                items,
            )
            c.execute("insert or ignore into catalogs values(?,?,?)", k)
        st.issue(root, issue)
    except (OSError, ValueError, ET.ParseError) as exc:
        st.issue(root, issue, exc)


def inventory(root: Path, tasks: set[tuple], workers: int) -> None:
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(lambda x: catalog(root, x), sorted(tasks)))


def choose(root: Path, requests: list[tuple]) -> None:
    with st.db(root) as c:
        for prod, sat, t, phase in requests:
            k = (prod, sat, t.isoformat())
            rows = c.execute(
                "select url,phase,prior_sha from sources where product=? and sat=? and slot=? order by created desc,url", k
            ).fetchall()
            c.execute("insert or replace into slots values(?,?,?,?,?)", (*k, phase, rows[0][0] if rows else None))
            for row in rows:
                if not row["phase"]:
                    c.execute("update sources set phase=? where url=?", (phase, row["url"]))


def census(root: Path, workers: int = 6) -> None:
    req = []
    for s, cut in CUTS.items():
        for t in times(cut - 14 * DAY, cut + 14 * DAY):
            phase = "holdout" if int(digest([SEED, s, t.strftime("%Y%m%d%H")])[:8], 16) % 5 == 0 else "census"
            req.append((L, s, t, phase))
        for diff in (-28, 28):
            req.extend((L, s, t, "control") for t in times(cut + diff * DAY - 12 * HOUR, cut + diff * DAY + 12 * HOUR))
    inventory(root, {(p, s, midnight(t)) for p, s, t, _ in req}, workers)
    choose(root, req)


def acquire(root: Path, r: Any, protect: bool = False) -> Path:
    if r["prior_sha"]:
        p = original(root, r["prior_sha"])
        if p.is_file():
            if sha(p) != r["prior_sha"]:
                raise OSError("Prior input changed")
            return p
    phase = r["phase"]
    group = (
        "expansion"
        if phase == "expansion"
        else "ground"
        if phase == "storm"
        else "enterprise"
        if r["product"] == E
        else ("legacy" if phase in ("census", "holdout", "control", "discovery") else "expansion" if phase == "expansion" else "history")
    )
    p = st.fetch(
        root,
        r["url"],
        r["size"] or 5 * st.MIB,
        group,
        protect=protect or phase in ("census", "holdout", "control", "discovery", "historical", "storm"),
        expected=r["size"] or None,
        etag=r["etag"],
    )
    if r["prior_sha"] and sha(p) != r["prior_sha"]:
        raise OSError("Re-fetched prior input changed")
    return p


def prefetch(root: Path, workers: int = 6) -> None:
    with st.db(root) as c:
        rows = c.execute(
            "select * from sources where phase in ('census','control','holdout') order by case phase when 'holdout' then 1 else 0 end, abs(julianday(start)-julianday('2025-05-21 17:00'))"  # noqa: E501
        ).fetchall()

    def get(r: Any) -> None:
        try:
            acquire(root, r)
            st.issue(root, r["url"])
        except OSError as e:
            st.issue(root, r["url"], e)

    with ThreadPoolExecutor(workers) as pool:
        for i, _ in enumerate(pool.map(get, rows)):
            if i % 300 == 0:
                print(i, len(rows), flush=True)


def references(root: Path) -> dict:
    saved = {}
    for key, url in {**DOCS, "delivery": "https://www.ospo.noaa.gov/data/messages/2025/05/MSG_20250521_1818.html"}.items():
        try:
            p = st.fetch(root, url, 25 * st.MIB if url.endswith(".pdf") else st.MIB, "metadata", protect=True)
            if url.endswith(".pdf") and not p.read_bytes().startswith(b"%PDF"):
                raise OSError("Not a PDF")
            saved[key] = dict(url=url, sha=sha(p), path=str(p.relative_to(root)))
            st.issue(root, url)
        except OSError as e:
            st.issue(root, url, e)
    st.write(root / "references.json", saved)
    return saved


def history(root: Path, workers: int = 6) -> None:
    plan = freeze(root)
    end = datetime.fromisoformat(plan["end"])
    retirement = datetime(2026, 11, 2, tzinfo=UTC)
    tasks = set()
    for sat, cut in CUTS.items():
        for d in days(cut + 14 * DAY, end):
            tasks.add((L, sat, d))
        begin = datetime(2025, 2, 10, tzinfo=UTC) if sat == "G18" else datetime(2025, 5, 12, tzinfo=UTC)
        for d in days(begin, end):
            tasks.add((E, sat, d))
    older: list[tuple] = []
    for sat, year in [("G16", 2024), ("G17", 2021)]:
        for month in range(1, 13):
            d = datetime(year, month, 15, tzinfo=UTC)
            tasks.add((L, sat, d))
            older.extend((L, sat, d + hour * HOUR, "historical") for hour in (0, 6, 12, 18))
    inventory(root, tasks, workers)
    requests = list(older)
    with st.db(root) as c:
        for sat, cut in CUTS.items():
            requests.extend((E, sat, t, "matched") for t in times(cut - DAY, cut + DAY))
            available = c.execute("select max(slot) from sources where product=? and sat=?", (L, sat)).fetchone()[0]
            finish = min(end, max(retirement, datetime.fromisoformat(available) + STEP if available else retirement))
            start = datetime(2025, 2, 10, tzinfo=UTC) if sat == "G18" else datetime(2025, 5, 12, tzinfo=UTC)
            excluded = {x[0] for x in c.execute("select slot from sources where sat=? and prior_sha is not null", (sat,))}
            for d in days(start, end):
                for i, phase in enumerate(("screen", "confirmation")):
                    block = (d.toordinal() * 5 + i * 12) % 24
                    t = d + block * HOUR + int(digest([SEED, sat, d.isoformat(), phase])[:4], 16) % 6 * STEP
                    for _ in range(6):
                        if t.isoformat() not in excluded:
                            break
                        t = t.replace(minute=(t.minute + 10) % 60)
                    if t.isoformat() in excluded:
                        continue
                    if cut + 14 * DAY <= t < finish:
                        requests.append((L, sat, t, phase))
                    if not cut - DAY <= t < cut + DAY:
                        requests.append((E, sat, t, phase))
            # Track actual product succession rather than assuming the announced boundary.
            requests.extend((E, sat, t, "transition") for t in times(retirement - 12 * HOUR, min(end, retirement + 12 * HOUR)))
    choose(root, requests)


def scene(root: Path, product: str, sat: str, at: datetime) -> Path:
    if at.tzinfo is None or sat not in CUTS or product not in (L, E):
        raise ValueError("Invalid scene")
    t = slot(at.astimezone(UTC))
    catalog(root, (product, sat, midnight(t)))
    choose(root, [(product, sat, t, "storm")])
    with st.db(root) as c:
        row = c.execute(
            "select * from sources where product=? and sat=? and slot=? order by created desc limit 1", (product, sat, t.isoformat())
        ).fetchone()
    if not row:
        raise OSError(f"No scene for {sat} {product} {t}")
    p = acquire(root, row, protect=True)
    from .compute import validate

    validate(p, dict(row))
    return p


def offline(root: Path, path: Path, url: str, expected: str) -> None:
    """Import only an exact listed source with a separately supplied digest."""
    import hashlib
    import shutil

    from .compute import validate

    if path.is_symlink() or not path.is_file():
        raise ValueError("Unsafe import")
    with st.db(root) as c:
        row = c.execute("select * from sources where url=?", (url,)).fetchone()
        if not row or not 0 < row["size"] <= 8 * st.MIB or row["size"] != path.stat().st_size or sha(path) != expected:
            raise ValueError("Source size or hash mismatch")
        validate(path, dict(row))
        old = c.execute("select sha from assets where url=?", (url,)).fetchone()
        if (old and old[0] != expected) or (row["prior_sha"] and row["prior_sha"] != expected):
            raise ValueError("Conflicting hash")
        key = hashlib.sha256(url.encode()).hexdigest()
        p = st.checked(root, root / "inputs" / key[:2] / (key + ".nc"))
        st.guard(root, row["size"], refresh=True)
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            with path.open("rb") as src, p.open("xb") as dest:
                shutil.copyfileobj(src, dest)
        if sha(p) != expected:
            raise ValueError("Imported bytes changed")
        c.execute("insert or replace into assets values(?,?,?,?,1,1,'import')", (url, str(p.relative_to(root)), expected, row["size"]))
