set temp_directory='position-spill';
set threads=2;
set memory_limit='3GB';
-- Keep only unique alternative matches and require unique raw coordinates for both sides.
create temp table targets as
select * from 'triplets.parquet' where offset_days=0 and clean and ten_minute and donor is not null
qualify count(*) over (partition by file_no,row_no)=1;
select if(count(*)=684069,true,error('triplet drift')) from targets;
create temp table wanted as select sid,stamp from targets union select donor,stamp from targets;
create temp table loc as
select l.* from '../rainfall-verification-v1/decode/locations.parquet' l semi join wanted using(sid,stamp)
qualify count(*) over(partition by sid,stamp)=1;
copy (select t.*,a.arch,a.cycle,a.byte_offset,a.subset_no,b.arch donor_arch,b.cycle donor_cycle,
 b.byte_offset donor_offset,b.subset_no donor_subset,
 (a.arch=b.arch and a.cycle=b.cycle and a.byte_offset=b.byte_offset) same_message,
 a.subset_no-b.subset_no distance
 from targets t left join loc a using(sid,stamp)
 left join loc b on t.donor=b.sid and t.stamp=b.stamp)
 to 'positions.parquet' (format parquet);
copy (select same_message,if(same_message,distance,null) gap,count(*) n,
 count(distinct station) stations from 'positions.parquet' group by all order by n desc)
 to 'positions.csv' (header);
