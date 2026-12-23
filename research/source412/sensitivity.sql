set temp_directory='sensitivity-spill';
set threads=3;
set memory_limit='3GB';
-- Restrict candidates to compatible ten-minute periods and dates with reports
-- for the receiver on both adjacent days. Exclude both edges if unavailable.
create temp table t as select distinct file_no,row_no,sid,stamp,temp_c,speed,pressure
 from 'triplets.parquet' where offset_days=0 and clean and ten_minute;
create temp table shifts as select *,strftime(strptime(stamp,'%Y%m%d%H%M')+
 delta*interval '1 day','%Y%m%d%H%M') target_stamp from t cross join (values (-1),(0),(1)) x(delta);
create temp table supported as
select * from shifts s semi join 'weather.parquet' w on w.sid=s.sid and w.stamp=s.target_stamp
qualify count(*) over (partition by file_no,row_no)=3;
copy (with results as (
select s.file_no,s.row_no,s.delta,count(b.sid) n from supported s
left join 'weather.parquet' b on b.stamp=s.target_stamp and b.sid<>s.sid and b.d=2038
 and b.t>=0 and b.w>=0 and b.p>=0 and b.t*10-273150=s.temp_c and b.w*100=s.speed and b.p*100=s.pressure
group by all)
select delta,count(*) tested,countif(n=1) singleton,countif(n>1) ambiguous from results
group by all order by all) to 'supported.csv' (header);
