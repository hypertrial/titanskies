"""Retrospective FM12 target selection and positional check for the May 2 archive."""

import json
import time
from collections import Counter, defaultdict

import duckdb
import pyarrow.parquet as pq
from research.source412 import bettong_order as order

CENSUS = "a7f6ba97160ae8f512949cbaa0831682969a8221c4b81d79c929d22597e11f42"
TARGETS = "4ed19ca28193feff104e938bf1eb5119ca9e3d0a8fccab28a86b1f90b810609a"
HITS = "08541bbc64c4bd51f43b6e4460b71053e33092aa653f869bbf1c13508882c4b3"
OUTCOMES = "0e965e838990938d8508c5e1623495a91ee5decc83a5313c115c5cdbf55947ef"
N_FIELDS = 4_923_907
N_TRIPLES = 1_344_642
N_TARGETS = 94_328


def _need(condition, reason):
    if not condition:
        raise ValueError(reason)


def _time(deadline):
    if time.monotonic() >= deadline:
        raise TimeoutError("May 2 study deadline")


def _select(raw, weather, output, deadline):
    _time(deadline)
    spill = output / "spill"
    spill.mkdir(mode=0o700)
    target = output / "targets.parquet"
    _need(not target.exists() and not target.is_symlink(), "expected a new May target file")
    with duckdb.connect(
        config={"threads": 1, "memory_limit": "1000MB", "temp_directory": str(spill), "max_temp_directory_size": "1700MB"}
    ) as db:
        # The authenticated PSV is the logical-record reader's output, not raw quoted station data.
        db.execute(
            """create temp table raw as select *,cast(value_raw as decimal(14,3))*1000 scaled
            from read_csv(?,delim='|',header=true,quote='',all_varchar=true,parallel=false,
                          buffer_size=262144,max_line_size=65536)""",
            [str(raw)],
        )
        stats = db.execute("""select count(*),countif(report is distinct from 'FM12'),
            countif(not coalesce(regexp_full_match(value_raw,'-?[0-9]+([.][0-9]{1,3})?'),false)),
            count(distinct(file_no,row_no,variable)) from raw""").fetchall()
        _need(stats == [(N_FIELDS, 0, 0, N_FIELDS)], "unexpected FM12 projection")
        db.execute("""create table selected as select station,utc,native_id[5:] sid,translate(utc[:16],'-T:','') stamp,
            min(file_no)::bigint file_no,min(row_no)::bigint row_no,
            min(scaled) filter(variable='temperature') pt,min(scaled) filter(variable='wind_speed') pw,
            min(scaled) filter(variable='station_level_pressure') pp
            from raw group by station,utc,native_id having count(*)=3 and count(distinct variable)=3
            and count(distinct(file_no,row_no))=1 and bool_and(mc is null and qc is null)""")
        coverage = db.execute("""select count(*),countif(regexp_full_match(sid,'[0-9]{5}')
            and utc[18:19]='00' and utc[12:13]<>'24' and pt is not null and pw is not null
            and pp is not null) from selected""").fetchall()
        _need(coverage == [(N_TRIPLES, N_TRIPLES)], "incomplete May triples")
        _time(deadline)
        db.read_parquet(str(weather)).create_view("weather")
        # Preserve the frozen lexical bounds on YYYYMMDDHHMM. The last included day is May 1.
        db.execute("""create table named as select sid,stamp,min(filename) filename,
            min(t) t,min(w) w,min(p) p,min(d) d from weather
            where stamp between '20260329' and '20260502' group by sid,stamp having count(*)=1""")
        db.execute("""create table cohort as select file_no,row_no,station,sid,stamp,filename,
            pt::bigint pt,pw::bigint pw,pp::bigint pp from selected join named using(sid,stamp)
            where t>=0 and w>=0 and p>=0 and d=2038 and pt<>(t-27315)*10 and pw<>w*100 and pp<>p*100""")
        counts = db.execute("select count(*),count(distinct(file_no,row_no)),count(distinct(station,stamp)) from cohort").fetchall()
        _need(counts == [(N_TARGETS, N_TARGETS, N_TARGETS)], "May target identity")
        db.execute("copy (from cohort order by file_no,row_no) to ? (format parquet)", [str(target)])
    _time(deadline)
    order.check(target, TARGETS)
    return target


def _rows(path):
    with pq.ParquetFile(path) as table:
        for batch in table.iter_batches(8192, use_threads=False):
            yield from batch.to_pylist()


def _wanted(target):
    wanted = defaultdict(lambda: defaultdict(dict))
    for row in _rows(target):
        group = wanted[row["filename"]][row["stamp"]]
        _need(row["sid"] not in group, "duplicate May target")
        group[row["sid"]] = row
    return wanted


def _compare(folder, target, hits, output, deadline):
    pins = {s: h for h, s in (line.split("  ", 1) for line in (folder / "MANIFEST").read_text().splitlines()) if s.startswith("weather/")}
    _need(len(pins) == 266, "daily inventory")
    expected = Counter((x["station"], x["stamp"], x["sid"], int(x["donor"]), int(x["pt"]), int(x["pw"]), int(x["pp"])) for x in _rows(hits))
    wanted = _wanted(target)
    last = max(wanted)
    found = Counter()
    count = 0
    outcomes = output / "outcomes.jsonl"
    reports = order.columns(folder / "weather.parquet")
    try:
        with outcomes.open("xb") as stream:
            for name, pin in sorted(pins.items()):
                _time(deadline)
                path = (folder / name).with_suffix(".psv")
                relative = "weather/" + path.name
                if relative > last:
                    break
                order.check(folder / name, pin)
                digest = (folder / name).read_text().split()[1]
                order.check(path, digest)
                day = wanted.pop(relative, {})
                groups, targets = order.group_day(path, reports, day)
                order.check(path, digest)
                order.check(folder / name, pin)
                _need(len(targets) == sum(map(len, day.values())), "missing named May report")
                prepared = {}
                for (sid, stamp), (group, slot) in targets.items():
                    x = day[stamp][sid]
                    vals = x["pt"], x["pw"], x["pp"]
                    if group not in prepared:
                        prepared[group] = order.prepare_positions((a for a, _ in groups[group]), (b for _, b in groups[group]))
                    result = order.evaluate(prepared[group], slot, sid, vals)
                    if result[2]:
                        donor = int(groups[group][(slot - 1) // 2][0][1])
                        found[x["station"], stamp, sid, donor, *vals] += 1
                    stream.write(json.dumps([x["file_no"], x["row_no"], result]).encode("ascii") + b"\n")
                    count += 1
    finally:
        reports.close()
    _need(not wanted and count == 94_328 and found == expected and sum(found.values()) == 45_110, "May hit multiset")
    order.check(outcomes, OUTCOMES)
    stations = len({key[0] for key in found})
    months = Counter()
    for key, n in found.items():
        months[key[1][:6]] += n
    _need(stations == 392 and months == {"202604": 43_998, "202605": 1_112}, "May station or month totals")
    return dict(targets=count, hits=sum(found.values()), stations=stations, by_month=months, outcomes_sha256=OUTCOMES)


def run(data, output, *, deadline):
    """Call only after a successful 20260502 census in the same private attempt."""
    folder = data / "source412-v2"
    source = data / "onset412"
    raw, hits = source / "0502.psv", source / "may_hits.parquet"
    weather = folder / "weather.parquet"

    def check():
        for path, digest in ((raw, CENSUS), (hits, HITS), (weather, order.WEATHER), (folder / "MANIFEST", order.MANIFEST)):
            _time(deadline)
            order.check(path, digest)

    check()
    target = _select(raw, weather, output, deadline)
    result = _compare(folder, target, hits, output, deadline)
    order.check(target, TARGETS)
    check()
    _time(deadline)
    return dict(
        result,
        report_type="FM12",
        fields=4_923_907,
        complete_triples=1_344_642,
        targets_sha256=TARGETS,
        qualified=False,
        scope="retained May 2 edition and shared historical weather projections",
    )
