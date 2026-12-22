set threads=2;
set memory_limit='3GB';
set temp_directory='tmp';
attach '../radius/radius.db' as p (read_only);
create temp table raw as select station,utc,kind::int as kind,amt,mc,qc,report,source,sid as native_id,substr(sid,5) as sid,file_no::int as file_no,row_no::int as row_no from read_csv('fields/source.psv',delim='|',header=true,all_varchar=true);
select if(count(*)=9785686 and count(distinct (file_no,row_no,kind))=count(*) and countif(source='412' and native_id like 'WMO-%')=count(*),'PASS input identifiers',error('invalid identifier')) from raw;
copy (
select 'ghcnh-20261218' as release,r.*,c.value10,c.stamp,c.copies,c.org,c.bu,c.seq,c.pos,c.local10, f.arch,f.paired,f.strict2,f.strong5,f.screen,
case when c.value10 is null or c.value10<>r.amt::decimal(10,3)*10 or c.report<>r.report or c.mc is distinct from r.mc or c.qc is distinct from r.qc then error('field drift')
when c.report<>'FM94_1' or substr(utc,12,2)='24' or c.kind=3 then 'excluded'
when c.local10 is null then 'unresolved'
when c.value10=c.local10 then 'consistent' else 'inconsistent' end as archival,
case when c.report<>'FM94_1' then 'unsupported report' when substr(utc,12,2)='24' then 'hour 24' when c.kind=3 then 'no 15-minute reader' when c.copies<>1 then 'ambiguous source'
when c.pos is null then 'no unique reference' when c.local10 is null then 'no unique period amount' else 'same-period numeric' end as reason,
'open' as physical_review, 'unverified' as operational_use
from raw r left join p.cmp c using(station,utc,kind,sid) left join (select station,utc,0 as kind,sid,arch,paired,strict2,strong5,screen from p.flags) f using(station,utc,kind,sid)
) to 'fields/ledger.parquet' (format parquet,compression zstd);
create view l as from 'fields/ledger.parquet';
select if(count(*)=9785686 and countif(kind=0 and screen is null)=0 and countif(strict2 or strong5)=165294 and countif(archival='inconsistent')=432797,'PASS field census',error('ledger count')) from l;
copy (select kind,archival,reason,count(*) n,countif(mc='T') traces,count(qc) flagged,countif(strict2 or strong5) signatures,countif(value10>local10) higher,countif(value10<local10) lower from l group by all order by all) to 'fields/outcomes.csv' (header);
copy (select station,utc,sid,arch,org,bu,seq,idx,size,donor,period,pred,prev,next,three,four,five,site5,period5,flat,own1,own24,rain,strict2,strong5 from p.flags where status='linked') to 'fields/candidates.parquet' (format parquet,compression zstd);
