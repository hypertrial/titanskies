"""Reconcile December 18 field eligibility and selected occurrences against frozen projections.

Run in a private directory. This independently classifies the retained census and
weather inputs. Source decoding and the production verifier are separate checks.
"""

import argparse
import collections
import gzip
import hashlib
import json
import os
import stat
import tempfile
import threading
import time
import zlib
from contextlib import ExitStack
from pathlib import Path

import duckdb

PINS = {
    "census": "0693656527e9eddad95ea8b6708680fe5dfd1d4b47f62ad86f2f210e00950587",
    "weather": "4176151c18b253bb0468b7377a37b83f9b0941e3fc20d80e26fcb3f0e7af51f9",
    "targets": "68ba638938a7d4e8421e3d4823a2e3d7cce840562f8b3b01b6eadc3d7fa2fac4",
}


def require(condition):
    if not condition:
        raise ValueError("target reconciliation failed")


def _distribution(months):
    counts = collections.Counter()
    for month in months:
        for i, name in enumerate(("zero", "one", "two", "selected")):
            actual = sum(n for k, _, n, _ in month["terminal"] if k == name)
            require(actual == sum(n for d, c, t, n in month["groups"] if c and t and d == i))
        for d, c, t, n in month["groups"]:
            counts[d, c, t] += n
    csv = "mismatches,clean,ten_minute,n\n"
    for (d, c, t), n in sorted(counts.items()):
        csv += f"{d},{str(c).lower()},{str(t).lower()},{n}\n"
    return hashlib.sha256(csv.encode("ascii")).hexdigest()


def _descriptor(file):
    # DuckDB reopens its paths for each scan. Keep the authenticated handle
    # alive throughout, even if a containing directory is renamed.
    file.seek(0)
    path = f"/dev/fd/{file.fileno()}"
    with open(path, "rb") as reopened:
        require(os.path.samestat(os.fstat(reopened.fileno()), os.fstat(file.fileno())))
    return path


def _materialize_raw(db, path, *, limit=1_800_000_000):
    """Cache all decoded fields; interrupt an oversized scratch write."""
    stop = threading.Event()
    exceeded = threading.Event()

    def monitor():
        while not stop.wait(0.05):
            if path.exists() and path.stat().st_size > limit:
                exceeded.set()
                db.interrupt()
                return

    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    escaped = str(path).replace("'", "''")
    try:
        db.execute(f"copy (select * from raw) to '{escaped}' (format parquet, compression zstd)")
    finally:
        stop.set()
        watcher.join()
    require(not exceeded.is_set() and path.stat().st_size <= limit)
    db.execute("drop view raw")
    db.execute(f"create temp view raw as select * from read_parquet('{escaped}')")


def classify(db, rewind=None, materialize=None):
    categories = collections.Counter()
    dist = collections.Counter()
    months = []
    # Count by physical source row before any filtering or time partitioning.
    if rewind is not None:
        rewind()
    grain = db.execute("""with fields as (
 select file_no::int f,row_no::int r,station,utc,variable,
 file_no=f::varchar and row_no=r::varchar canonical,
 case variable when 'temperature' then 1
      when 'station_level_pressure' then 2 when 'wind_speed' then 4 else 0 end v
 from raw), grouped as (
 select f,r,count(*) n,bit_or(v) mask,min(v) low, bool_and(canonical) ok,
 count(station) stations,count(utc) times,count(distinct utc) stamps
 from fields group by f,r)
 select n,mask,count(*),countif(f is null or f<=0 or r is null or r<2 or low=0 or n<>bit_count(mask)
 or not ok or stations<>n or times<>n or stamps<>1) from grouped group by n,mask order by n,mask""").fetchall()
    require(grain and not any(errors for _, _, _, errors in grain))
    if materialize is not None:
        materialize()
    if rewind is not None:
        rewind()
    totals = db.execute("""select count(*),countif(utc[:7] not between '2026-03' and '2026-12'
 or native_id is null or (value_raw is not null and not regexp_full_match(value_raw,'-?[0-9]+([.][0-9]{1,3})?'))) from raw""").fetchone()
    require(totals == (sum(n * k for n, _, k, _ in grain), 0))
    weather = db.execute(
        """select count(*),countif(sid is null or stamp is null or d is null or w is null or p is null or t is null) from weather"""
    ).fetchone()
    require(weather[0] > 0 and weather[1] == 0)
    for m in range(3, 13):
        month = f"2026-{m:02}"
        db.execute(
            f"""create or replace temp table named as select sid,stamp,count(*) copies,min(t) t,min(w) w,min(p) p,min(d) d
      from weather where stamp[:6]='2026{m:02}' group by sid,stamp"""
        )
        if rewind is not None:
            rewind()
        db.execute(f"""create or replace temp table census as with f as (
    select file_no||':'||row_no identity_key,utc,station,variable,mc is null and qc is null clean,
    (cast(value_raw as decimal(14,3))*1000)::bigint n,
    native_id[5:] sid,translate(utc[:16],'-T:','') stamp,
    case when report is distinct from 'FM94_1' then 'report'
    when utc[12:13]='24' or utc[18:19]<>'00' then 'clock'
    when not coalesce(regexp_full_match(native_id,'WMO-[0-9]{{5}}'),false) or value_raw is null then 'identity_or_value' end reason
    from raw where utc[:7]='{month}')
    select identity_key,utc,station,f.sid,variable,n,clean,d,
      coalesce(reason,case when copies is null then 'absent' when copies<>1 then 'multiple'
      when case variable when 'temperature' then t when 'wind_speed' then w
      when 'station_level_pressure' then p end <0 then 'missing' else 'eligible' end) reason,
      case variable when 'temperature' then 10*t-273150 when 'wind_speed' then 100*w
      when 'station_level_pressure' then 100*p end named_value
      from f left join named using(sid,stamp)""")
        counts = db.execute("select reason,count(*) from census group by all order by 1").fetchall()
        db.execute("""create or replace temp table grouped as select identity_key,sid,utc,count(*) k,count(distinct variable) fields,
   countif(n<>named_value) mismatches,bool_and(clean) clean,bool_and(d=2038) ten,
   max(n) filter(variable='temperature') t,max(n) filter(variable='wind_speed') w,max(n) filter(variable='station_level_pressure') p
   from census where reason='eligible' group by identity_key,sid,utc""")
        require(db.execute("select count(*) from grouped where k<>fields").fetchone() == (0,))
        groups = db.execute("select mismatches,clean,ten,count(*) from grouped where fields=3 group by all order by all").fetchall()
        for a, b, c, n in groups:
            dist[a, b, c] += n
        db.execute(
            """create or replace temp view derived as select epoch_us(utc::timestamp)//60000000 minute_no,identity_key,sid,t,w,p
      from grouped where fields=3 and clean and ten and mismatches=3"""
        )
        db.execute(
            f"""create or replace temp view comparison as from expected
      where strftime(to_timestamp(minute_no*60) at time zone 'UTC','%Y-%m')='{month}'"""
        )
        db.execute("""create temp table physical as
   select identity_key, min(utc) utc0, count(distinct utc) times, count(distinct station) stations,
    count(*) fields_total, count(distinct variable) variables, count(distinct sid) identities,
    countif(reason='eligible') usable, bool_and(clean) clean_all, bool_and(d=2038) period_ok,
    countif(reason='eligible' and n<>named_value) differences,
    string_agg(distinct reason,',' order by reason) reasons
   from census group by identity_key""")
        # Each physical coordinate receives one terminal classification. The reason set
        # additionally records distinct field-level outcomes before grouping.
        db.execute("""create temp table classified as
   select *,case when fields_total<>3 then 'incomplete_fields'
   when usable<>3 then 'field_exclusion'
   when identities<>1 then 'different_native_ids'
   when not clean_all then 'flagged'
   when period_ok is distinct from true then 'period'
   when differences=0 then 'zero' when differences=1 then 'one'
   when differences=2 then 'two' when differences=3 then 'selected'
   else 'unexplained' end disposition from physical""")
        require(
            db.execute("""select count(*) from classified where times<>1 or stations<>1 or fields_total<>variables
   or fields_total not between 1 and 3 or disposition='unexplained'""").fetchone()
            == (0,)
        )
        reason_counts = db.execute("""select disposition,reasons,count(*),sum(fields_total)::bigint from classified
    group by all order by 1,2""").fetchall()
        require(sum(x[3] for x in reason_counts) == sum(x[1] for x in counts))
        predicted = db.execute("select count(*) from classified where disposition='selected'").fetchone()[0]
        for a, b in [("derived", "comparison"), ("comparison", "derived")]:
            require(db.execute(f"select count(*) from (from {a} except all from {b})").fetchone() == (0,))
        for a, b in [
            ("select identity_key from classified where disposition='selected'", "select identity_key from comparison"),
            ("select identity_key from comparison", "select identity_key from classified where disposition='selected'"),
        ]:
            require(db.execute(f"select count(*) from ({a} except all {b})").fetchone() == (0,))

        for label, _, n, _ in reason_counts:
            categories[label] += n
        require(sum(n for label, _, n, _ in reason_counts if label == "selected") == predicted)
        months.append(dict(month=month, terminal=reason_counts, fields=counts, groups=groups, selected=predicted))
        db.execute("drop table classified")
        db.execute("drop table physical")
        db.execute("drop view derived")
        db.execute("drop view comparison")
        db.execute("drop table grouped")
        db.execute("drop table census")
        db.execute("drop table named")

    retained = categories.pop("selected", 0)
    total = sum(n for _, _, n, _ in grain)
    require(total == sum(categories.values()) + retained)
    require(db.execute("select count(*) from expected").fetchone() == (retained,))
    for i, name in enumerate(("zero", "one", "two", "selected")):
        require(dist[i, True, True] == (retained if i == 3 else categories[name]))
    return dict(
        triples_sha256=_distribution(months),
        fields=totals[0],
        weather=weather[0],
        months=months,
        grain=grain,
        coverage=dict(
            raw_total=total,
            retained=retained,
            excluded=total - retained,
            projection_rows=retained,
            unexplained=0,
            exclusion_reasons=dict(categories),
        ),
    )


def verify_gzip(stream, *, size, sha256, logical_size, logical_sha256, deadline):
    """Authenticate one complete gzip member with bounded decompression."""
    require(type(size) is int and size > 0 and type(logical_size) is int and logical_size > 0)
    require(type(deadline) in (float, int) and time.monotonic() < deadline)
    info = os.fstat(stream.fileno())
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == size)
    stream.seek(0)
    physical, logical = hashlib.sha256(), hashlib.sha256()
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    consumed = output = 0
    try:
        while consumed < size:
            require(time.monotonic() < deadline and not decoder.eof)
            chunk = stream.read(min(1024 * 1024, size - consumed))
            require(bool(chunk))
            consumed += len(chunk)
            physical.update(chunk)
            while chunk:
                require(time.monotonic() < deadline)
                decoded = decoder.decompress(chunk, min(1024 * 1024, logical_size - output + 1))
                output += len(decoded)
                require(output <= logical_size and not decoder.unused_data)
                logical.update(decoded)
                chunk = decoder.unconsumed_tail
                require(not (decoder.eof and chunk))
        require(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail and not stream.read(1))
    except zlib.error as exc:
        raise ValueError("invalid gzip census") from exc
    require(output == logical_size and logical.hexdigest() == logical_sha256 and physical.hexdigest() == sha256)
    now = os.fstat(stream.fileno())
    require(
        os.path.samestat(info, now)
        and (info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)
        == (now.st_size, now.st_mtime_ns, now.st_ctime_ns, now.st_nlink)
    )
    require(time.monotonic() < deadline)
    stream.seek(0)


def audit(census: Path, weather: Path, targets: Path, scratch: Path, *, materialize=False):
    require(type(materialize) is bool)
    return _audit(census, weather, targets, scratch, materialize=True) if materialize else _audit(census, weather, targets, scratch)


def audit_gzip(census: Path, weather: Path, targets: Path, scratch: Path, *, size, sha256, deadline):
    result = _audit(census, weather, targets, scratch, gzip_binding=(size, sha256, deadline))
    require(time.monotonic() < deadline)
    return result


def _audit(census: Path, weather: Path, targets: Path, scratch: Path, *, gzip_binding=None, materialize=False):
    with ExitStack() as stack:
        inputs = dict(census=census, weather=weather, targets=targets)
        handles = {}
        for name, path in inputs.items():
            require(path.absolute() == path.resolve(strict=True) and not any(c in str(path) for c in "*?[]"))
            f = stack.enter_context(open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)))
            info = os.fstat(f.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 5_000_000_000)
            handles[name] = (f, info)

        def verify():
            for name, (f, info) in handles.items():
                if name == "census" and gzip_binding is not None:
                    size, sha256, deadline = gzip_binding
                    verify_gzip(f, size=size, sha256=sha256, logical_size=4013602323, logical_sha256=PINS[name], deadline=deadline)
                else:
                    f.seek(0)
                    require(hashlib.file_digest(f, "sha256").hexdigest() == PINS[name])
                now = inputs[name].lstat()
                require(os.path.samestat(info, now) and info.st_ctime_ns == now.st_ctime_ns and info.st_mtime_ns == now.st_mtime_ns)

        verify()
        tmp = stack.enter_context(tempfile.TemporaryDirectory(dir=scratch))
        db = stack.enter_context(
            duckdb.connect(
                config={
                    "threads": 1,
                    "memory_limit": "6000MB" if gzip_binding is not None else "2100MB",
                    "temp_directory": tmp,
                    "max_temp_directory_size": "1700MB",
                    "autoinstall_known_extensions": False,
                    "autoload_known_extensions": False,
                }
            )
        )
        timer = None
        if gzip_binding is not None:
            remaining = gzip_binding[2] - time.monotonic()
            require(remaining > 0)
            timer = threading.Timer(remaining, db.interrupt)
            timer.daemon = True
            timer.start()
            stack.callback(timer.cancel)
        if gzip_binding is not None:
            census_file = handles["census"][0]
            with gzip.GzipFile(fileobj=census_file, mode="rb") as decoded:
                require(decoded.readline(256) == b"file_no|row_no|station|utc|variable|value_raw|mc|qc|report|native_id\n")
            census_file.seek(0)
            descriptor = _descriptor(census_file)
            columns = (
                "{"
                + ",".join(
                    f"'{name}':'VARCHAR'"
                    for name in ("file_no", "row_no", "station", "utc", "variable", "value_raw", "mc", "qc", "report", "native_id")
                )
                + "}"
            )
            db.execute(f"""create temp view raw as select * from read_csv('{descriptor}',
                delim='|', quote='', header=true, columns={columns}, auto_detect=false, parallel=false, compression='gzip')""")
        else:
            db.read_csv(
                _descriptor(handles["census"][0]), delimiter="|", quotechar="", header=True, all_varchar=True, parallel=False
            ).create_view("raw")
        db.read_csv(
            _descriptor(handles["targets"][0]),
            delimiter="\t",
            quotechar="",
            header=False,
            columns={"minute_no": "BIGINT", "identity_key": "VARCHAR", "sid": "VARCHAR", "t": "INTEGER", "w": "INTEGER", "p": "INTEGER"},
        ).create_view("expected")
        db.read_parquet(_descriptor(handles["weather"][0])).create_view("weather")
        rewind = (lambda: handles["census"][0].seek(0)) if gzip_binding is not None else None
        report = (
            classify(db, rewind=rewind, materialize=lambda: _materialize_raw(db, Path(tmp) / "raw.parquet"))
            if materialize
            else classify(db, rewind=rewind)
        )
        if gzip_binding is not None:
            require(time.monotonic() < gzip_binding[2])
        require(report["triples_sha256"] == "0dac9ea265e3ef9d77d041a6b461a462caafe5450b9436ebf579f0710fc2faa1")
        require(
            (report["fields"], report["weather"], report["coverage"]["raw_total"], report["coverage"]["retained"])
            == (49247689, 36727646, 20017089, 708786)
        )
        verify()
        return dict(schema="source412.target-audit/1", edition="2026-12-18", raw_recomputed=False, pins=dict(PINS), **report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (*PINS, "scratch"):
        parser.add_argument(name, type=Path)
    print(json.dumps(audit(**vars(parser.parse_args())), sort_keys=True, allow_nan=False))
