set temp_directory='reference-spill'; set threads=3;
set memory_limit='4GB';
create temp table raw as select * from read_csv('*.ncep',header=false,auto_detect=false,delim=',',filename=true,
 columns={'block':'INTEGER','number':'INTEGER','yr':'INTEGER','mo':'INTEGER','dy':'INTEGER','hr':'INTEGER','mi':'INTEGER',
 'kelvin':'INTEGER','speed':'INTEGER','pressure':'INTEGER','ground':'INTEGER','sensor':'INTEGER','msl':'INTEGER','correction':'INTEGER','last_period':'INTEGER'});
select if(count(distinct filename)=266,true,error('incomplete days')),count(*),countif(least(block,number,yr,mo,dy,hr,mi)<0) from raw;
copy (select parse_filename(filename,true) arch,printf('%02d%03d',block,number) sid,
 printf('%04d%02d%02d%02d%02d',yr,mo,dy,hr,mi) stamp,greatest(-1,kelvin) t,greatest(-1,speed) w,
 greatest(-1,pressure//10) p,ground,sensor,msl,correction,last_period
 from raw where least(block,number,yr,mo,dy,hr,mi)>=0) to 'validated.parquet' (format parquet);
create view n as from 'validated.parquet';
select if(count(*)=36727646,true,error('unexpected projection')) from n;
create view old as select filename[9:16] arch,sid,stamp,t,w,p from '../source412-v2/weather.parquet';
copy (with delta as (select arch,sid,stamp,t,w,p,1 z from n union all select *,-1 from old)
 select arch,sid,stamp,t,w,p,sum(z) excess from delta group by all having sum(z)<>0) to 'validation.csv' (header);
create temp table wanted as select distinct sid,stamp from '18-*.parquet';
copy (select a.*,b.ground,b.sensor,b.msl,b.correction,b.last_period from '18-*.parquet' a
 join (select * from n semi join wanted using(sid,stamp) qualify count(*) over(partition by sid,stamp)=1) b
 using(sid,stamp) where (b.t-27315)*10=a.t and b.w*100=a.w and b.p*100=a.p)
 to 'bounds.parquet' (format parquet);
copy (select count(*) checked,countif(correction=0) uncorrected,
 countif(msl>0 and pp=msl*10) sea_matches,
 countif(sensor>=14000) high_sites,
 countif(sensor>=14000 and pp-50>1080000-6*sensor) published_above,
 countif(sensor>=14000 and p-50>1080000-6*sensor) local_above,
 countif(sensor>=14000 and pp-50>1080000-6*sensor and exact_n=1 and separated and ids=1) supported
 from 'bounds.parquet') to 'bounds.csv' (header);
