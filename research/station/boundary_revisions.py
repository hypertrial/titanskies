"""Compare retained Source 412 projections, or capture bounded public station snapshots.

Run from the repository root. Prefix comparisons are observations of retained
archive prefixes, not evidence that missing rows were deleted from a release.
"""

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

import duckdb

DATA = Path("../titanskies-data")
OUT = DATA / "boundary412/revisions"
FIELDS = "'temperature','wind_speed','station_level_pressure'"
MAX_BYTES = 64 * 1024 * 1024


def sql_path(path):
    return "'" + str(path).replace("'", "''") + "'"


def compare(data=DATA, out=OUT, start_month=None):
    out.mkdir(parents=True, exist_ok=True)
    prefix = data / "world-order/prefixes.parquet"
    old, new = (data / f"source412-v2/{n}.parquet" for n in ("18", "21"))
    for path in (prefix, old, new):
        if not path.is_file():
            raise FileNotFoundError(path)
    with duckdb.connect(
        config={
            "threads": 2,
            "memory_limit": "4GB",
            "preserve_insertion_order": "false",
            "temp_directory": str(out / "spill"),
            "max_temp_directory_size": "8GB",
        }
    ) as db:
        db.execute(f"create temp view prefix as select * from read_parquet({sql_path(prefix)})")
        with (data / "rainfall-verification-v1/history/prefix/sample.csv").open(newline="") as stream:
            editions = ["prefix-" + row["release"] for row in csv.DictReader(stream)]
        editions.sort()
        present = {r[0] for r in db.execute("select distinct edition from prefix").fetchall()}
        if len(set(editions)) != len(editions) or not present.issubset(editions):
            raise ValueError("prefix inventory mismatch")
        if not editions or any(not re.fullmatch(r"prefix-\d{8}", e) for e in editions):
            raise ValueError("invalid prefix edition identifiers")
        pairs = list(zip(editions, editions[1:], strict=False)) + [("20261218", "20261221")]
        db.execute("create temp table pairs(a varchar,b varchar,scope varchar)")
        db.executemany(
            "insert into pairs values (?,?,?)", [(a, b, "partial") for a, b in pairs[:-1]] + [(pairs[-1][0], pairs[-1][1], "complete")]
        )
        # Preserve numeric values, including nulls, and flag multiplicities separately.
        db.execute(
            f"""create temp view inputs as
            select edition,station,utc,variable,reading,mc,qc,report,native_id from prefix
            union all select '20261218',station,utc,variable,reading,mc,qc,report,native_id from read_parquet({sql_path(old)})
            union all select '20261221',station,utc,variable,reading,mc,qc,report,native_id from read_parquet({sql_path(new)})"""
        )
        invalid = db.execute(
            f"""select count(*) from inputs where variable in ({FIELDS})
            and (station is null or utc is null or not regexp_full_match(utc, '[0-9]{{4}}-[0-9]{{2}}-.*'))"""
        ).fetchone()[0]
        if invalid:
            raise ValueError(f"{invalid} projections lack valid station or time")
        months = [
            r[0]
            for r in db.execute(
                f"select distinct substr(utc,1,7) from inputs where variable in ({FIELDS}) and utc is not null order by 1"
            ).fetchall()
        ]
        if start_month is not None and start_month not in months:
            raise ValueError("start month not present")
        for month in months:
            if start_month is not None and month < start_month:
                if not (out / f"{month}.csv").is_file():
                    raise ValueError(f"missing prior month: {month}")
                continue
            if not re.fullmatch(r"\d{4}-\d{2}", month):
                raise ValueError(f"invalid month: {month!r}")
            stage = out / "stage"
            if stage.exists():
                raise RuntimeError(f"remove incomplete staging directory after inspection: {stage}")
            db.execute(
                f"""copy (select *,hash(station)%32 bucket from inputs
                where substr(utc,1,7)=? and variable in ({FIELDS}))
                to {sql_path(stage)} (format parquet,partition_by(bucket),compression zstd)""",
                [month],
            )
            first = True
            for bucket in sorted(stage.glob("bucket=*")):
                db.execute(f"""create or replace temp table grouped as
                    select edition,station,utc,variable,count(*) n,list_sort(list(reading)) vals,
                      list_sort(list(struct_pack(mc := mc,qc := qc))) flags,
                      list_sort(list(struct_pack(value := reading,mc := mc,qc := qc,report := report,native_id := native_id))) records
                    from read_parquet({sql_path(bucket / "*.parquet")}) group by edition,station,utc,variable""")
                db.execute("""create or replace temp table compared as
                  with l as (select p.a,p.b,p.scope,g.* exclude(edition) from pairs p join grouped g on g.edition=p.a),
                  r as (select p.a,p.b,p.scope,g.* exclude(edition) from pairs p join grouped g on g.edition=p.b)
                  select coalesce(l.a,r.a) a,coalesce(l.b,r.b) b,coalesce(l.scope,r.scope) scope,
                    coalesce(l.variable,r.variable) variable,l.n ln,r.n rn,
                    l.vals is not distinct from r.vals values_equal,
                    l.flags is not distinct from r.flags flags_equal,
                    l.records is not distinct from r.records records_equal
                  from l full outer join r on l.a=r.a and l.b=r.b and l.station is not distinct from r.station
                    and l.utc is not distinct from r.utc and l.variable=r.variable""")
                sql = """select a,b,scope,variable,count(*) keys,
                  countif(ln is not null and rn is not null) overlapping_keys,
                  countif(ln is not null and rn is null) left_only_keys,
                  countif(ln is null and rn is not null) right_only_keys,
                  sum(coalesce(ln,0)) left_rows,sum(coalesce(rn,0)) right_rows,
                  countif(ln is not null and rn is not null and ln<>rn) multiplicity_changed,
                  countif(ln is not null and rn is not null and not values_equal) value_multiset_changed,
                  countif(ln is not null and rn is not null and not flags_equal) flag_multiset_changed,
                  countif(ln is not null and rn is not null and not records_equal) record_multiset_changed
                  from compared group by all"""
                if first:
                    db.execute("create or replace temp table summaries as " + sql)
                    first = False
                else:
                    db.execute("insert into summaries " + sql)
            if first:
                raise ValueError(f"no data for {month}")
            db.execute(
                """copy (select a,b,scope,variable,sum(keys) keys,sum(overlapping_keys) overlapping_keys,
              sum(left_only_keys) left_only_keys,sum(right_only_keys) right_only_keys,sum(left_rows) left_rows,
              sum(right_rows) right_rows,sum(multiplicity_changed) multiplicity_changed,
              sum(value_multiset_changed) value_multiset_changed,sum(flag_multiset_changed) flag_multiset_changed,
              sum(record_multiset_changed) record_multiset_changed from summaries group by all order by all)
              to ? (header,format csv)""",
                [str(out / f"{month}.csv.tmp")],
            )
            (out / f"{month}.csv.tmp").replace(out / f"{month}.csv")
            shutil.rmtree(stage)
            print(month, flush=True)
        (out / "method.json").write_text(
            json.dumps(
                {
                    "key": ["station", "utc", "variable"],
                    "pairing": "adjacent partial prefixes; both complete editions",
                    "partial_absence": "unobserved, not deletion",
                    "values": "decimal projection multiset",
                    "flags": "mc and qc multiset",
                    "records": "value, flags, report and native_id multiset",
                    "editions": editions,
                    "months": months,
                },
                indent=2,
            )
            + "\n"
        )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def snapshot(url, count, interval, out=OUT):
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"www.ncei.noaa.gov", "noaa-ghcnh-pds.s3.amazonaws.com"}
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.fragment
    ):
        raise ValueError("expected an HTTPS NOAA station URL")
    if not re.search(r"/GHCNh_[A-Z0-9-]+_\d{4}\.psv$", parsed.path) or parsed.query:
        raise ValueError("expected a GHCNh station PSV URL")
    if not 1 <= count <= 24 or not 1 <= interval <= 86400:
        raise ValueError("count or interval outside bounds")
    for i in range(count):
        if shutil.disk_usage(out.parent).free < MAX_BYTES * 2:
            raise RuntimeError("low disk space")
        dest = out / "snapshots" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
        dest.mkdir(parents=True, exist_ok=False)
        try:
            with build_opener(NoRedirect()).open(Request(url, headers={"User-Agent": "TitanSkies-research/1.0"}), timeout=30) as response:
                final = urlparse(response.url)
                if final.scheme != "https" or final.hostname != parsed.hostname:
                    raise ValueError("unexpected redirect")
                data = response.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES or not data:
                    raise ValueError("empty or oversized response")
                rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter="|", strict=True)
                header = next(rows, [])
                if len(header) != 329 or header[0] != "STATION":
                    raise ValueError("unexpected station PSV header")
                station = parsed.path.rsplit("/", 1)[-1].split("_")[1]
                row_count = 0
                for row in rows:
                    if len(row) != 329 or row[0] != station:
                        raise ValueError("unexpected station PSV row")
                    row_count += 1
                if not row_count:
                    raise ValueError("empty station PSV")
                (dest / "body").write_bytes(data)
                receipt = {
                    "url": url,
                    "final_url": response.url,
                    "retrieved": datetime.now(UTC).isoformat(),
                    "bytes": len(data),
                    "rows": row_count,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                }
                (dest / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        except Exception as exc:
            (dest / "error.txt").write_text(f"{type(exc).__name__}: {exc}\n")
            raise
        if i + 1 < count:
            time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    comparison = sub.add_parser("compare")
    comparison.add_argument("--start-month")
    snap = sub.add_parser("snapshot")
    snap.add_argument("url")
    snap.add_argument("--count", type=int, default=1)
    snap.add_argument("--interval", type=int, default=3600)
    args = parser.parse_args()
    if args.command == "compare":
        compare(start_month=args.start_month)
    else:
        snapshot(args.url, args.count, args.interval)


if __name__ == "__main__":
    main()
