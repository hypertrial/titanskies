set temp_directory='transfer-spill';
set threads=2;
set memory_limit='3GB';
-- Select a station solely from the three non-rain values before checking its rain.
create temp table cases as
select p.file_no,p.row_no,p.sid,p.stamp,p.station,p.donor,p.same_message,p.distance,
 r.archival,r.kind,r.known,r.published,r.tag,r.mc,r.qc,r.verdict
 from 'positions.parquet' p join 'rain-*.parquet' r using(file_no,row_no,sid,stamp)
 where r.coverage='indexed';
copy (with joined as (
 select c.*,b.pairs from cases c left join 'weather.parquet' b
 on b.sid=c.donor and b.stamp=c.stamp
 ), scored as (
 select *,list_transform(list_filter(range(1,len(pairs)+1,2),lambda i:pairs[i]=tag and pairs[i+1]>=0),
 lambda i:pairs[i+1]*100) candidates from joined)
 select *,case when len(candidates)=0 then 0 when list_min(candidates)<>list_max(candidates) then 3
 when candidates[1]=published then 1 else 2 end candidate_result from scored)
 to 'transfer.parquet' (format parquet);
select if((select count(*) from cases)=count(*) and count(*)=count(distinct (file_no,row_no,kind))
 and countif(pairs is null)=0,true,error('candidate join drift')) from 'transfer.parquet';
copy (select kind,archival,known,published>0 positive,count(*) n,
 countif(candidate_result=1) agree,countif(candidate_result=2) differ,
 countif(candidate_result=1 and same_message and distance>0) earlier,
 countif(candidate_result=1 and mc is null and qc is null) unflagged
 from 'transfer.parquet' group by all order by all) to 'transfer.csv' (header);
