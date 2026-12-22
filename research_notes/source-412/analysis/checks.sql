with cases as (
select i, j%24 h, if(i=2 and j=5,null,0) v from range(4) a(i) cross join range(25) b(j) where (i=0 and j<24) or (i=1 and j>0 and j!=12) or (i=2 and j<24) or (i=3 and j<24) union all select 3,1,1
), tests as (select i,count(*)=24 and count(distinct h)=24 and count(v)=24 ok from cases group by i)
select if(count(*)=4 and countif(ok)=1 and bool_and(ok=(i=0)),'PASS dry, missing, duplicate controls',error('controls')) from tests;
select if(countif(v>=500)=2 and count(v)=3,'PASS threshold incl equality',error('threshold')) from (values (499),(500),(501),(null)) t(v);
