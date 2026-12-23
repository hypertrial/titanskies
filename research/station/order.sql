set threads=3;
set memory_limit='3GB';
-- Exploratory. Keep blank reports in the ordering, even if they have no weather.
create temp table reports as
select sid,stamp,org,bu,seq,t,w,p,filename,file_row_number,
 row_number() over(partition by filename,stamp,org,bu,seq order by file_row_number) pos,
 count(*) over(partition by filename,stamp,org,bu,seq) size_n
from read_parquet('../source412-v2/weather.parquet',file_row_number=true) where org='UMRR';
create temp table comparison as
select a.*,b.sid alternative,b.t dt,b.w dw,b.p dp,
 q.pt,q.pw,q.pp,q.exact_id,q.exact_n
from reports a left join reports b on a.filename=b.filename and a.stamp=b.stamp and a.org=b.org and a.bu=b.bu
 and a.seq=b.seq and (a.pos+1)//2=b.pos
left join '18-*.parquet' q on q.sid=a.sid and q.stamp=a.stamp and q.org=a.org;
copy (select * from comparison where pt is not null) to 'order.parquet' (format parquet);
copy (select size_n,count(*) n,countif(pos%2=1) odd_rows,
 countif(exact_n=1) unique_report,countif(exact_n=1 and exact_id=alternative) predicted_id,
 countif((dt-27315)*10=pt and dw*100=pw and dp*100=pp) predicted_values
 from comparison where pt is not null group by size_n order by n desc) to 'order.csv' (header);
copy (with pub as (select sid,stamp,max(reading) filter(variable='temperature') temperature,
 max(reading) filter(variable='wind_speed') speed,max(reading) filter(variable='station_level_pressure') pressure
 from '../source412-v2/18.parquet' where station like 'LG%' and report='FM94_1' group by sid,stamp)
 select pos%2 parity,count(*) n,count(temperature) temperatures,countif(abs(temperature)<1) tiny,
 count(speed) winds,count(pressure) pressures,countif(temperature*100=(dt-27315) and speed*10=dw and pressure*10=dp) predicted
 from comparison left join pub using(sid,stamp) where size_n=26 group by all order by parity)
 to 'parity.csv' (header);
