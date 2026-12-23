create temp table site as
select station_id,name,wmo_id sid,elevation_pressure from
read_csv('../rainfall-verification-v1/pilot-c/meteo_stacijas.csv',all_varchar=true)
where begin_date<='2026.03.29' and end_date>='2026.12.22' and regexp_full_match(wmo_id,'[0-9]{5}')
qualify count(*) over(partition by wmo_id)=1 and count(*) over(partition by station_id)=1;
create temp table lv as
select station_id,sid,name,datetime::timestamp dt,
 max(v) filter(abbreviation='TDRY') nt,max(v) filter(abbreviation='WNS10') nw,
 max(v) filter(abbreviation='PRSS') np
from (select *,value::decimal(10,3)*1000 v from
 (select unnest(result.records,recursive:=true) from read_json_auto('lv-*.json',maximum_object_size=10000000,union_by_name=true))) join site using(station_id)
group by all having count(*)=3 and count(distinct abbreviation)=3 and count(v)=3;
select if(count(*)=count(distinct (sid,dt)),true,error('duplicate station')) from lv;
create temp table shifts as select a.*,delta,strptime(stamp,'%Y%m%d%H%M')+delta*interval '1 hour' dt
 from (select * from '18-*.parquet' semi join site using(sid)) a cross join range(-3,4) offsets(delta);
copy (select a.station,a.sid,a.stamp,a.exact_id,a.exact_n,a.separated,a.ids,
 a.pt,a.pw,a.pp,a.t,a.w,a.p,b.name,b.nt,b.nw,b.np,c.name other_name,c.nt ot,c.nw ow,c.np opress,
 delta,b.nt=a.t and b.nw=a.w and b.np=a.p local_agrees,
 b.nt=a.pt and b.nw=a.pw and b.np=a.pp published_agrees,
 c.nt=a.pt and c.nw=a.pw and c.np=a.pp other_agrees
 from shifts a
 join lv b on a.sid=b.sid and a.dt=b.dt
 left join lv c on c.sid=if(a.exact_n=1,a.exact_id,null) and c.dt=b.dt
 where a.stamp >= '202603290000' and a.stamp < '202612220000'
 order by a.stamp,a.sid,delta) to 'agency.parquet' (format parquet);
copy (select delta,count(*) n,count(distinct sid) stations,countif(local_agrees) local_matches,
 countif(published_agrees) published_matches,count(ot) paired,countif(other_agrees) alternative,
 countif(local_agrees and other_agrees) paired_matches,countif(local_agrees and other_agrees and separated and ids=1) stable_pairs,
 count(distinct sid) filter(local_agrees and other_agrees) supported_stations
 from 'agency.parquet' group by delta order by delta) to 'agency.csv' (header);
