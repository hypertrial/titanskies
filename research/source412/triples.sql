-- Replay the published triplet decisions from raw pressure buckets. Pressure
-- equality is necessary, so all exact matches must be present in this bucket.
set temp_directory='triple-spill';
set threads=2;
set memory_limit='3GB';
create temp table queries as
select file_no,row_no,stamp,sid,temp_c,speed,pressure,
 case count(donor) when 0 then -1 when 1 then min(donor::int) else -2 end verdict
from 'triplets.parquet' where offset_days=0 and clean and ten_minute group by all;
select if(count(*)=708786 and count(distinct (file_no,row_no))=708786,true,error('query drift')) from queries;
copy (
select q.file_no,q.row_no,q.stamp,concat_ws(' ',q.verdict,q.sid::int,q.temp_c,q.speed,q.pressure,
 string_agg(concat_ws(' ',b.sid::int,10*b.t-273150,100*b.w,100*b.p),' ' order by b.sid,b.t,b.w)
 filter(b.sid is not null)) certificate
from queries q left join 'weather.parquet' b on q.stamp=b.stamp and q.pressure=b.p*100
 and b.t>=0 and b.w>=0 and b.p>=0
group by q.file_no,q.row_no,q.stamp,q.verdict,q.sid,q.temp_c,q.speed,q.pressure
order by q.file_no,q.row_no) to 'triples-check.parquet' (format parquet);
copy (select certificate from 'triples-check.parquet' order by file_no,row_no)
 to 'triples-check.txt' (header false);
