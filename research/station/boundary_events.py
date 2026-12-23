"""Compare input-selected consecutive roster changes with published release values.

Run from the repository root. Raw parquet and generated evidence remain outside Git.
Each roster must be unique within its bulletin family and contain unique station IDs.
"""

import argparse
from pathlib import Path

import duckdb


def run_month(db, raw_glob, targets_glob, output, month):
    start = f"strptime('{month}01','%Y%m%d')"
    db.execute(
        f"""create or replace temp table rosters as with ordered as (
      select org,bu,cycle[:8] arch,seq,stamp,list(sid order by cycle,num) ids,
        list(struct_pack(t:=t,w:=w,p:=p) order by cycle,num) vals
      from read_parquet(?) where sid>=0 and regexp_full_match(stamp,'[0-9]{{12}}')
        and stamp>=strftime({start}-interval '1 hour','%Y%m%d%H%M')
        and stamp<strftime({start}+interval '1 month','%Y%m%d%H%M')
      group by all), unique_groups as (
      select * from ordered qualify count(*) over(partition by org,bu,stamp)=1)
      select *,list_sort(ids) membership,try_strptime(stamp,'%Y%m%d%H%M') ts from unique_groups
      where len(ids)>=3 and len(ids)=len(list_distinct(ids))""",
        [raw_glob],
    )
    db.execute(f"""create or replace temp table candidates as with pairs as (
      select a.org,a.bu,a.stamp,b.stamp prior,a.ids,b.ids old_ids,a.vals,b.vals old_vals,
        case when a.membership=b.membership then 'reorder'
          when list_has_all(a.membership,b.membership) then 'insertion'
          when list_has_all(b.membership,a.membership) then 'withdrawal'
          else 'replacement' end event,
        unnest(range(3,len(a.ids)+1,2)) i
      from rosters a join rosters b on a.org=b.org and a.bu=b.bu
        and a.ts=b.ts+interval '1 hour' and a.ids<>b.ids
      where a.stamp[:6]='{month}'), positions as (
      select *,ids[i] sid,ids[(i+1)//2] donor,
        list_position(old_ids,ids[i]) old_i from pairs), chosen as (
      select *,old_ids[(old_i+1)//2] previous,vals[(i+1)//2] pred,
        old_vals[(old_i+1)//2] prior_pred,vals[i] own
      from positions where old_i>=3 and old_i%2=1
        and old_ids[(old_i+1)//2]<>ids[(i+1)//2])
      select *,vals[list_position(ids,previous)] stale from chosen""")
    # A moved prior donor is a candidate split only; bulletin equivalence is unproven.
    db.execute(
        """create or replace temp table moved as
      select c.org,c.bu,c.stamp,c.sid,count(*) n,first(r.bu) moved_bu,
        first(struct_pack(t:=r.t,w:=r.w,p:=r.p)) moved_value
      from candidates c join read_parquet(?) r on c.org=r.org and c.stamp=r.stamp
        and c.bu<>r.bu and r.sid=c.previous
      where c.stale is null group by all""",
        [raw_glob],
    )
    db.execute(
        """create or replace temp table pub as with keys as
      (select sid,stamp from candidates union select sid,prior from candidates)
      select edition,sid::int sid,stamp,count(*) n,first(station) station,
        first(struct_pack(t:=pt//10+27315,w:=pw//100,p:=pp//100)) reading,
        bool_and(pt%10=0 and pw%100=0 and pp%100=0) grid
      from read_parquet(?) a semi join keys k on a.sid::int=k.sid and a.stamp=k.stamp
      where edition in ('18','21') group by all""",
        [targets_glob],
    )
    db.execute(
        """copy (with q as (select c.*,d.edition,p.station,p.reading,p.n,p.grid,
      b.n prior_n,b.station prior_station,b.reading prior_reading,b.grid prior_grid,
      m.n moved_count,m.moved_bu,m.moved_value,
      case when least(coalesce(pred.t,-1),coalesce(pred.w,-1),coalesce(pred.p,-1),
          coalesce(own.t,-1),coalesce(own.w,-1),coalesce(own.p,-1),
          coalesce(prior_pred.t,-1),coalesce(prior_pred.w,-1),coalesce(prior_pred.p,-1))<0 then 'missing_input'
        when pred=own or (stale is not null and (pred=stale or own=stale)) then 'tie'
        when stale is not null and least(coalesce(stale.t,-1),coalesce(stale.w,-1),coalesce(stale.p,-1))<0 then 'missing_input'
        when p.n is null or b.n is null then 'no_eligible_pair'
        when p.n<>1 or b.n<>1 or p.station<>b.station then 'ambiguous'
        when not coalesce(p.grid,false) or not coalesce(b.grid,false) or b.reading<>prior_pred then 'prior_miss'
        when m.n>1 and stale is null then 'ambiguous_split'
        when m.n=1 and stale is null and least(coalesce(m.moved_value.t,-1),
           coalesce(m.moved_value.w,-1),coalesce(m.moved_value.p,-1))<0 then 'missing_split_input'
        when m.n=1 and stale is null and (m.moved_value=pred or m.moved_value=own) then 'split_tie'
        when p.reading=pred then 'changed_donor' when p.reading=stale then 'same_donor'
        when m.n=1 and stale is null and p.reading=m.moved_value then 'split_candidate_donor'
        when p.reading=own then 'named_station' else 'other' end outcome
      from candidates c cross join (values ('18'),('21')) d(edition)
      left join pub p on c.sid=p.sid and c.stamp=p.stamp and d.edition=p.edition
      left join pub b on c.sid=b.sid and c.prior=b.stamp and d.edition=b.edition
      left join moved m on c.org=m.org and c.bu=m.bu and c.stamp=m.stamp and c.sid=m.sid)
      select * exclude(vals,old_vals) from q order by edition,org,bu,stamp,sid)
      to ? (format parquet)""",
        [str(output / f"events-{month}.parquet")],
    )
    print(month, db.execute("select count(*) from candidates").fetchone()[0], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, help="monthly raw parquet glob")
    parser.add_argument("--targets", required=True, help="world-order target parquet glob")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    import glob

    months = sorted(Path(p).stem[4:] for p in glob.glob(args.raw))
    if not months or any(len(m) != 6 or not m.isdigit() for m in months):
        raise ValueError("raw files must be named raw-YYYYMM.parquet")
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.glob("events-*.parquet")):
        raise FileExistsError("use a fresh event directory")
    with duckdb.connect(config={"threads": 2, "memory_limit": "3GB"}) as db:
        for month in months:
            run_month(db, args.raw, args.targets, args.output, month)
        db.execute(
            """copy (select edition,event,outcome,count(*) n,
          countif(moved_count=1) unique_split_candidates,
          countif(moved_count>1) ambiguous_split_candidates
          from read_parquet(?) group by all order by all) to ? (header)""",
            [str(args.output / "events-*.parquet"), str(args.output / "summary.csv")],
        )


if __name__ == "__main__":
    main()
