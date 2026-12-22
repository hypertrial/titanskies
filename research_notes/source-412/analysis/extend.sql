set threads=3;
set memory_limit='4GB';
set temp_directory='tmp';
attach '../radius/radius.db' as p (read_only);
attach '../precip-trace/trace.db' as tr (read_only);
create or replace table rd as
select sid,strptime(left(stamp,8),'%Y%m%d')::date dy, count(*) as rn,count(h1) as nv,
sum(h1)::bigint ref_raw, max(h24) filter (right(stamp,4)='2300') at23,min(h1) filter(right(stamp,4)='0000') at00
from p.r where right(stamp,2)='00' and substr(stamp,9,2) between '00' and '23' group by all;
select if(max(rn)<=24 and min(ref_raw)>=0,'PASS reference range',error('invalid hours')) from rd;
create or replace table details as select station,dy,countif(mc='T') traces,count(qc) flagged,count(distinct org) origins,if(count(distinct org)=1,max(org),'mixed') origin, countif(tpl=1) template_count,countif(strict2) n2, countif(strong5) n5, countif(rain=0) zeros from p.flags group by all;
create or replace table ext as
with u as (select *,count(*) over(partition by sid,dy) as same_id from d)
select u.*,e.* exclude (station,dy),r.rn,r.nv,r.ref_raw,if(r.nv=24,r.ref_raw,null) ref_all,r.at23,r.at00,
if(n.nv>=1,n.at00,null) as next00, g.value_mm as annual2, g.q as annual_q
from u join details e using (station,dy)
left join rd r on if(u.nsid=1,u.sid,null)=r.sid and u.dy=r.dy
left join rd n on if(u.nsid=1,u.sid,null)=n.sid and u.dy+1=n.dy
left join (select station,dy,value_mm,q from tr.prcp where s='2') g on u.station=g.station and u.dy=g.dy;
select if(count(*)=(select count(*) from d) and countif(complete and ref_all is distinct from ref10)=0,'PASS overlap, daily join',error('lost card or unequal ref')) from ext;
select complete,from24,reproduced,nfm12>0 as fm12,same_id=1 single_id,count(*) n,countif(pub10>=500) phigh,countif(ref_all>=500) rhigh from ext where ref_all is not null group by all order by all;
copy (select * from ext where ref_all is not null and numeric_day order by station,dy) to 'analysis/extended.csv' (header);
copy (select *,pub10>=1000 as high_pub,ref_all>=1000 as high_ref,at23>=1000 as high_tail,hourly10>=1000 as high_parts,
case when nsid<>1 or same_id<>1 then 'ambiguous identity' when ref_all is null then 'no complete reference' when not complete then 'different input coverage' when nflags>0 then 'flag or trace' when at23 is null then 'no trailing 24h' when at23<>ref_all then 'reference conflict' else 'archive agreement' end as review,
'open' as physical_review from ext where greatest(pub10,ref_raw,hourly10,at23,ref10)>=1000 order by station,dy) to 'analysis/extremes.csv' (header);
copy (select station,dy,sid,cc,pub10,code,ref10,complete,ref_all,at23,review,high_pub,high_ref,high_tail,annual2,annual_q from read_csv_auto('analysis/extremes.csv',types={'sid':'VARCHAR','code':'VARCHAR'}) order by station,dy) to 'analysis/extreme-summary.csv' (header);
copy (select review,count(*) n, countif(high_pub) published,countif(high_ref) ref_high,countif(high_ref and high_pub) both_high, countif(high_tail) trailing_count,countif(hit) signature, countif(annual2=val and annual_q is null) daily_equal from read_csv_auto('analysis/extremes.csv') group by all order by all) to 'analysis/extreme-counts.csv' (header);
