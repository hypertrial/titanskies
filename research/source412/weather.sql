set temp_directory='weather-spill';
-- Descriptive, retrospective screens. Values use thousandths of published units.
set threads=3;
set memory_limit='4GB';
create view obs as from 'other-*.parquet';
select if(count(*)=49247689,true,error('incomplete weather')) from obs;
copy (select variable,verdict,mc is not null marked,qc is not null flagged,
 count(*) n,countif(abs(published-vals[1])<=50) within_half_tenth,
 countif(abs(published-vals[1])<=100) within_tenth,
 countif(variable='wind_speed' and wind_min=2038 and wind_max=2038) ten_minute
 from obs group by all order by all) to 'weather-sensitivity.csv' (header);
-- Only compare triplets sharing the native station, timestamp and published row.
-- Retain each matching alternative report, even when several share a value.
create temp table triples as
select file_no,row_no,sid,stamp,max(station) station,
 max(published) filter(tag=-1) temp_c,max(published) filter(tag=-2) speed,
 max(published) filter(tag=-3) pressure,countif(verdict=2) mismatches,
 bool_and(mc is null and qc is null) clean, min(wind_min)=2038 and max(wind_max)=2038 ten_minute
from obs where reports=1 and verdict in (1,2)
group by file_no,row_no,sid,stamp having count(distinct variable)=3;
create temp table refs as
select sid,stamp,org,bu,seq,(t-27315)*10 temp_c,w*100 speed,p*100 pressure,d
from 'weather.parquet' where t>=0 and w>=0 and p>=0;
-- Controls shift the comparison by one day in either direction.
copy (with targets as (
 select a.*,offset_days,strftime(try_strptime(a.stamp,'%Y%m%d%H%M')+
 offset_days*interval '1 day','%Y%m%d%H%M') as target_stamp
 from triples a cross join (values (-1),(0),(1)) x(offset_days)
 where mismatches=3)
 select a.file_no,a.row_no,a.station,a.sid,a.stamp,a.temp_c,a.speed,a.pressure,a.clean,a.ten_minute,
 a.offset_days,b.sid donor,b.org,b.bu,b.seq,b.d
 from targets a left join refs b on b.stamp=a.target_stamp and b.sid<>a.sid
 and b.temp_c=a.temp_c and b.speed=a.speed and b.pressure=a.pressure)
 to 'triplets.parquet' (format parquet);
copy (select mismatches,clean,ten_minute,count(*) n from triples group by all order by all)
 to 'triples.csv' (header);
copy (with matches as (select file_no,row_no,station,offset_days,clean,ten_minute,
 count(donor) candidates,countif(d=2038) ten_candidates from 'triplets.parquet' group by all)
 select offset_days,clean,ten_minute,count(*) n,countif(candidates=1) singleton,
 countif(candidates>1) tied_reports,countif(candidates=1 and ten_candidates=1) same_window,
 count(distinct station) filter(candidates=1) stations from matches group by all order by all)
 to 'matches.csv' (header);
copy (select r.archival,r.known,t.mismatches,count(*) n from triples t
 join 'rain-*.parquet' r using(file_no,row_no,sid,stamp)
 where r.kind=0 and t.clean and t.ten_minute group by all order by all)
 to 'joint.csv' (header);
