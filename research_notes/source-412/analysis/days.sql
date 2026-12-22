set threads=3;
set memory_limit='4GB';
set temp_directory='tmp';
attach '../radius/radius.db' as prior_db (read_only);
attach '../japan-20261221/global/scan.db' as official (read_only);
create or replace table byday as
select station,cc,dy, min(sid) sid,count(distinct sid) nsid,count(*) nr,countif(status='linked') nlinked,
 count(distinct substr(utc,12,2)) filter(where substr(utc,12,2) between '00' and '23' and right(utc,5)='00:00') nh,
 count(own1) nvalid, sum(own1)::bigint ref10, sum(rain)::bigint hourly10,
 max(own24) filter (substr(utc,12,8)='23:00:00') tail10,
 max(own1) filter (substr(utc,12,8)='00:00:00') start10,
 countif(mc is not null or qc is not null) nflags,
 bool_or(screen) original,bool_or(hit) hit, bool_and(coalesce(fullmatch,false)) reproduced,
 countif(report='FM12') nfm12
 from prior_db.flags where @WHERE@ group by all;
create or replace table d as
select b.*,s.loc,s.val,s.code,(s.val*10)::bigint pub10,
 b.nr=24 and b.nsid=1 and b.nh=24 and b.nvalid=24 as complete,
 s.val is not null and s.val>=0 and s.val*10=trunc(s.val*10) as numeric_day,
 coalesce(try_cast(s.code as int)=24,false) as from24,
 n.own1 as next10
 from byday b left join official.daily s using(station,dy)
 left join (select sid,dy,own1 from prior_db.flags where substr(utc,12,8)='00:00:00' and own1 is not null qualify count(*) over(partition by sid,dy)=1) n on b.sid=n.sid and b.dy+1=n.dy;
select if((select count(*) from d)=(select count(*) from byday),'PASS daily cardinality',error('multiplication'));
select if(countif(reproduced and (hourly10<>pub10 or code::varchar is null))=0,'PASS reproduced sum',error('source sum differs')) from d;
