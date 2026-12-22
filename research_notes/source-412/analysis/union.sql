set threads=2;
set memory_limit='3GB';
set temp_directory='tmp/union';
attach '../japan-20261221/global/scan.db' as official (read_only);
attach '../precip-trace/trace.db' as tr (read_only);
create temp table exposure as
select station,left(utc,10)::date dy, count(*) nfields,countif(kind=0) nominal,countif(kind=2) daily412,
max(value10) filter(kind=2) as max24 from 'fields/ledger.parquet' group by all;
create temp table links as
select sid, count(distinct station) nstation,if(nstation=1,min(station),null) st from 'fields/ledger.parquet' group by sid;
create temp table dmax as select s.station,s.loc,s.cc,s.dy,(s.val*10)::int pub10,s.code,
e.nfields,e.nominal,e.daily412,e.max24,x.ref_all,x.at23,x.hourly10,x.complete,x.hit,x.reproduced,x.n2,x.n5,
case when e.nfields is null then 'no 412 rain field' when e.nominal=0 then 'other 412 rain fields only' when x.complete then 'complete' else 'partial comparison' end coverage,
g.s as annual_source,g.q as annual_quality,g.value_mm as annual_mm
from official.daily s left join exposure e using(station,dy) left join ext x using(station,dy) left join tr.prcp g using(station,dy)
where s.dy>='2026-01-01' and s.dy<'2027-01-01' and s.val>=100;
select if(count(*)=count(distinct (station,dy)) and count(*)=(select count(*) from official.daily where year(dy)=2026 and val>=100) and countif(nominal is null and pub10>=1000)>0 and countif(nominal>0)=8483,'PASS complete 2026 published extreme frame including daily-only rows',error('daily extreme loss')) from dmax;
copy (select * from dmax order by station,dy) to 'analysis/all-published-extremes.csv' (header);
copy (select coverage,count(*) n,countif(dy<'2026-03-30') before_period,countif(dy>'2026-12-16') after_period,countif(hit) with_signature from dmax group by all order by all) to 'analysis/all-published-counts.csv' (header);
create temp table rr as select r.sid,r.dy,r.nv,r.ref_raw,r.at23,l.nstation,l.st as station,x.station as linked,x.pub10,x.hit,x.complete,s.val as possible_ssod_mm,
case when l.st is null then 'absent or ambiguous crosswalk' when x.station is null then 'no same 412 nominal key' when x.same_id>1 then 'ambiguous day' when x.complete then 'complete' else 'partial comparison' end coverage from rd r left join links l using(sid) left join ext x on x.station=l.st and x.dy=r.dy and x.sid=r.sid left join official.daily s on s.station=l.st and s.dy=r.dy
where greatest(r.ref_raw,r.at23)>=1000;
select if(count(*)=count(distinct (sid,dy)) and count(*)=(select count(*) from rd where greatest(ref_raw,at23)>=1000) and countif(nv=24 and ref_raw>=1000)=217 and countif(linked is null)>0,'PASS reference extreme frame including absent links',error('lost reference extreme')) from rr;
copy (select * from rr order by sid,dy) to 'analysis/all-reference-extremes.csv' (header);
copy (select coverage, count(*) n, countif(nv=24 and ref_raw>=1000) full_high,countif(nv<24 and ref_raw>=1000) partial_high,countif(at23>=1000) trailing_high from rr group by all order by all) to 'analysis/all-reference-counts.csv' (header);
copy (select e.*,s.val as published_mm from exposure e left join official.daily s using(station,dy) where e.max24>=1000 order by station,dy) to 'analysis/all-24h-maxima.csv' (header);
