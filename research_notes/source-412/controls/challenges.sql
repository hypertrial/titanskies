set threads=2;
set memory_limit='3GB';
set temp_directory='tmp/challenges';
attach '../radius/radius.db' as p (read_only);
create temp table pool as
select *,case when org in ('UMRR','MXBA') then 'five' else 'two' end as family
from p.flags where status='linked' and rain>0;
copy (select family,count(*) n,countif(own1=rain) own_ok,countif(first=rain) first_ok,countif(prev=rain) prev_ok,countif(next=rain) next_ok,countif(pred=rain) two_ok,countif(three=rain) three_ok,countif(four=rain) four_ok,countif(five=rain) five_ok,countif(flat=rain) flat_ok,countif(pred is null) two_none,countif(five is null) five_none,countif(10*own1=rain) ten_x,countif(own1=10*rain) tenth from pool group by all order by family) to 'controls/alternates.csv' (header);
copy (select family,count(*) n,countif(own1=rain) local_ok,countif(prev=rain) prev_ok,countif(next=rain) next_ok,countif(pred=rain) two_ok,countif(three=rain) three_ok,countif(four=rain) four_ok,countif(five=rain) five_ok,countif(flat=rain) flat_ok from pool where own1 is not null and pred is not null and three is not null and four is not null and five is not null and prev is not null and next is not null and flat is not null group by family order by family) to 'controls/common.csv' (header);
copy (select org, tpl, count(*) n,countif(rain=five) five_ok,countif(five is null) missing,countif(rain<>five) mismatch,countif(five=rain and rain=own1) also_local,countif(own1 is null) no_hour from pool where family='five' group by all order by all) to 'controls/origins.csv' (header);
-- Freeze all preconditions except the prediction, then use an alternative receiver pairing.
create temp table pairs as
select 'w2' as rule,arch,org,bu,seq,utc,station,sid,idx,rain,donor as site,period as width_hr,pred as candidate from pool where paired and own24=p24 and ownmax<rain
union all
select 'w5',arch,org,bu,seq,utc,station,sid,idx,rain,site5,period5,five from pool where family='five' and own1<>rain;
copy (select * from pairs order by rule,arch,org,bu,seq,utc,idx) to 'controls/rotations.csv.gz' (header,compression gzip);
copy (select cc,month(dy) as mon,org,case when rain=0 then 'zero' when rain<=10 then 'small' else 'larger' end as magnitude, count(*) n,countif(pred=rain) pred_ok,countif(five=rain) five_ok,countif(strict2) n2,countif(strong5) n5,countif(hit) hits,countif(hit and own1 is not null) local_available,countif(own1<>rain and not hit) other_disagreements from p.flags where status='linked' group by all order by all) to 'controls/strata.csv' (header);
