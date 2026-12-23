-- Run from the retained rainfall-verification-v1 directory after the source comparison.
set threads=2;
set memory_limit='2GB';
set temp_directory='../verified/duck-tmp';
create temp view original as
select file_no::int as file_no,row_no::int as row_no,kind::int as kind,
       station,utc,amt,mc,qc,report,source,sid as native_id
from read_csv('fields/source.psv',delim='|',header=true,all_varchar=true);
create temp view retained as
select file_no,row_no,kind,station,utc,amt,mc,qc,report,source,native_id
from 'fields/ledger.parquet' where release='ghcnh-20261218';
select if((select count(*) from original)=9785686 and (select count(*) from retained)=9785686,
    'Matched input counts',error('population differs')) as counts;
-- Equal counts and empty multiset difference establish equality in both directions.
select if(count(*)=0,'Matched all fields',error('field drift')) as reconciliation
from (from original except all from retained);
