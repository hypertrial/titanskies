set threads=2;
set memory_limit='3GB';
set temp_directory='tmp/locator';
copy (select * from read_csv('decode/2026*.psv',delim=' ',header=false,columns={'arch':'VARCHAR','cycle':'VARCHAR','byte_offset':'INTEGER','subset_no':'INTEGER','line_no':'INTEGER','sid':'VARCHAR','stamp':'VARCHAR'})) to 'decode/locations.parquet' (format parquet,compression zstd);
select if(count(*)=36727646 and countif(length(sid)<>5 or length(stamp)<>12 or subset_no<=0)=0,'PASS archive positions',error('archive positions')) from 'decode/locations.parquet';
