create view sat as from read_csv_auto('satellite/observations.csv');
create view d as select station,dy,pub10,ref10, 'paired' tag from 'analysis/paired.csv'
union all select station,dy,pub10,ref_all,'extreme' tag from 'analysis/extremes.csv';
select if(count(*)=count(distinct (station,dy)) and countif(contains(groups,'extremes'))=9071 and countif(contains(groups,'paired'))=21629 and countif(contains(groups,'sample'))=3343,'PASS satellite join',error('satellite coverage')) from sat;
copy (select tag,pub10>=500 phigh,ref10>=500 rhigh,count(*) n,countif(s.status='sampled') cells, countif(status='outside grid') outside_area, countif(status='nodata') missing, countif(cell_mm>=50) cell_high,countif(max_3x3_mm>=50) area_high,median(cell_mm) median_estimate from d left join sat s using(station,dy) group by all order by all) to 'satellite/results.csv' (header);
copy (select x.station,x.dy,x.pub10,x.ref_all,x.high_pub,x.high_ref,s.status,s.cell_mm,s.max_3x3_mm,x.review,x.physical_review from 'analysis/extremes.csv' x left join sat s using(station,dy) order by station,dy) to 'satellite/extremes.csv' (header);
