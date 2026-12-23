set temp_directory='revision-spill';
set threads=2;
set preserve_insertion_order=false;
set memory_limit='4GB';
-- Compare multisets per station/time/variable. The same file number can change
-- meaning across editions. Include report, flags and native identity in the value.
create temp macro compare_month(m,v) as table
select variable,utc[:7] as ym,status,count(*) n from (
 select station,utc,variable,case when a=0 then 'added' when b=0 then 'removed'
 when va=vb then 'identical' else 'changed' end status from (
 select station,utc,variable,countif(day_id=18) a,countif(day_id=21) b,
 list_sort(list(payload) filter(day_id=18)) va,list_sort(list(payload) filter(day_id=21)) vb
 from (
 select station,utc,variable,day_id,row(native_id,report,mc,qc,reading) payload from
 (select *,18 day_id from '18.parquet' where utc[:7]=m and variable=v union all select *,21 day_id from '21.parquet' where utc[:7]=m and variable=v))
 group by all))
group by all;
create temp table changes(variable varchar,ym varchar,status varchar,n bigint);
insert into changes from compare_month('2026-03','wind_speed');
insert into changes from compare_month('2026-03','temperature');
insert into changes from compare_month('2026-03','station_level_pressure');
insert into changes from compare_month('2026-04','wind_speed');
insert into changes from compare_month('2026-04','temperature');
insert into changes from compare_month('2026-04','station_level_pressure');
insert into changes from compare_month('2026-05','wind_speed');
insert into changes from compare_month('2026-05','temperature');
insert into changes from compare_month('2026-05','station_level_pressure');
insert into changes from compare_month('2026-06','wind_speed');
insert into changes from compare_month('2026-06','temperature');
insert into changes from compare_month('2026-06','station_level_pressure');
insert into changes from compare_month('2026-07','wind_speed');
insert into changes from compare_month('2026-07','temperature');
insert into changes from compare_month('2026-07','station_level_pressure');
insert into changes from compare_month('2026-08','wind_speed');
insert into changes from compare_month('2026-08','temperature');
insert into changes from compare_month('2026-08','station_level_pressure');
insert into changes from compare_month('2026-09','wind_speed');
insert into changes from compare_month('2026-09','temperature');
insert into changes from compare_month('2026-09','station_level_pressure');
insert into changes from compare_month('2026-10','wind_speed');
insert into changes from compare_month('2026-10','temperature');
insert into changes from compare_month('2026-10','station_level_pressure');
insert into changes from compare_month('2026-11','wind_speed');
insert into changes from compare_month('2026-11','temperature');
insert into changes from compare_month('2026-11','station_level_pressure');
insert into changes from compare_month('2026-12','wind_speed');
insert into changes from compare_month('2026-12','temperature');
insert into changes from compare_month('2026-12','station_level_pressure');
copy (select * from changes order by all) to 'revisions.csv' (header);
