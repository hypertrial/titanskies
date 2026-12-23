set temp_directory='rain-spill';
-- Run from the evidence directory after all rain partitions are certified.
set threads=3;
set memory_limit='4GB';
create view rain as from 'rain-*.parquet';
select if(count(*)=9785686 and countif(archival='unresolved')=4536974
 and countif(archival='inconsistent' and not known)=380544
 and countif(archival='inconsistent' and verdict is distinct from 2)=0
 and countif(archival='consistent' and verdict is distinct from 1)=0,true,error('baseline drift')) from rain;
copy (select archival,reason,kind,verdict,known,mc is not null marked,qc is not null flagged,
 count(*) n,countif(published>0) positive,count(distinct station) stations
 from rain group by all order by all) to 'transitions.csv' (header);
copy (select file_no,row_no,kind,station,utc,published,vals,list_min(vals) lower_bound,list_max(vals) upper_bound,
 reason,verdict from rain where archival='unresolved' and verdict>0 order by all)
 to 'reconstructions.parquet' (format parquet);
-- Raw positive alternative periods. Never silently choose the largest value.
create temp table alternatives as
select *,list_filter(range(1,len(obs)+1,2),lambda i: obs[i]>0 and obs[i]<>tag and obs[i+1]>=0) indices
from rain where coverage='indexed';
copy (select kind,archival,known,published>0 positive,
 len(list_distinct(list_transform(indices,lambda i:obs[i+1]))) distinct_amounts,
 len(list_filter(indices,lambda i:obs[i+1]*100=published)) matching_slots,count(*) n
 from alternatives group by all order by all) to 'windows.csv' (header);
-- Fixed lag controls use an unambiguous reported reference at both timestamps.
create temp table timed as
select *,utc::timestamp moment,vals[1] local_amount from alternatives
where verdict in (1,2) and reason<>'ambiguous source';
create temp table lookup as select sid,moment,kind,min(local_amount) amt from timed
group by all having min(local_amount)=max(local_amount);
create temp table shifted as
select t.file_no,t.row_no,t.kind,count(l.amt) available,
 countif(l.amt=t.published) matches,
 list(hours order by hours) filter(l.amt=t.published) lags
from timed t cross join (values (-24),(-6),(-3),(-1),(1),(3),(6),(24)) s(hours)
left join lookup l on t.sid=l.sid and t.kind=l.kind and l.moment=t.moment+s.hours*interval '1 hour'
where t.archival in ('inconsistent','consistent') and not t.known and t.published>0
group by all;
copy (select t.file_no,t.row_no,t.kind,t.station,t.sid,t.utc,t.archival,t.published,t.local_amount,
 t.mc,t.qc,t.reports,s.available,s.matches,s.lags,
 list_transform(list_filter(t.indices,lambda i:t.obs[i+1]*100=t.published),lambda i:t.obs[i]) periods,
 t.local_amount>0 and (t.published=10*t.local_amount or 10*t.published=t.local_amount) scaled,
 abs(t.published-t.local_amount)<=100 close_value,
 f.pred*100=t.published and f.donor<>t.sid two_slot,
 f.five*100=t.published and f.site5<>t.sid five_slot,
 f.prev::int*100=t.published or f.next::int*100=t.published neighbor,
 f.three::int*100=t.published or f.four::int*100=t.published other_width
 from timed t left join shifted s using(file_no,row_no,kind)
 left join (select *,0 as kind from '../rainfall-verification-v1/fields/candidates.parquet') f
 on t.kind=f.kind and t.station=f.station and t.sid=f.sid and t.utc=f.utc
 where t.archival in ('inconsistent','consistent') and not t.known)
 to 'mechanisms.parquet' (format parquet);
select if(count(*)=4995943 and countif(archival='inconsistent')=380544,
 true,error('mechanism population drift')) from 'mechanisms.parquet';
copy (select kind,archival,published>0 positive,count(*) n,countif(len(periods)>0) other_period,
 countif(matches>0) shifted,countif(scaled) factor_ten,countif(close_value) within_tenth,
 countif(two_slot) two_slot,countif(five_slot) five_slot,countif(neighbor) neighbor,countif(other_width) other_width,
 countif(len(periods)>0 and matches>0) overlap_count
 from 'mechanisms.parquet' group by all order by all) to 'mechanisms.csv' (header);
copy (with strata as (
 select station,utc[:7] as ym,kind,archival,count(*) n,avg((len(periods)>0)::int) period_rate,
 avg((matches>0)::int) lag_rate,avg(two_slot::int) two_rate,avg(five_slot::int) five_rate
 from 'mechanisms.parquet' where published>0 and mc is null and qc is null group by all)
 select a.kind,count(*) strata,sum(a.n) cases,sum(b.n) controls,
 avg(a.period_rate-b.period_rate) period_difference,avg(a.lag_rate-b.lag_rate) lag_difference,
 avg(a.two_rate-b.two_rate) two_difference,avg(a.five_rate-b.five_rate) five_difference
 from strata a join strata b using(station,ym,kind)
 where a.archival='inconsistent' and b.archival='consistent' group by all order by all)
 to 'controls.csv' (header);
