set -eu
sed "s/@WHERE@/(station in ('LGM00026544','LGM00026436') and dy='2026-07-05') or (station='LGI0000EVVA' and dy='2026-06-06') or (station='JAM00047772' and dy='2026-09-27') or (cc='BR' and dy between '2026-04-01' and '2026-04-10') or (cc='MX' and dy in ('2026-07-08','2026-08-04','2026-10-01','2026-12-02'))/" analysis/days.sql > analysis/pilot.sql
cat >> analysis/pilot.sql <<'SQL'
select station,dy,ref10,hourly10,pub10,code,hit,complete,tail10 from d where cc in ('JA','LG') or (complete and ref10>=500 and pub10<500) order by station limit 12;
select if(count(*)=3,'PASS two directions and dry threshold',error('pilot failed')) from d where complete and ((station='LGM00026436' and pub10=42 and ref10=255) or (station='LGM00026544' and pub10=8472 and ref10=7) or (station='LGI0000EVVA' and pub10=10420 and ref10=115));
select if(countif(station='JAM00047772' and not complete and pub10=3290)=1,'PASS unresolved hour retained',error('Osaka gap lost')) from d;
select if(countif(complete and ref10=0)>0 and countif(nflags>0)>0 and countif(not complete)>0,'PASS includes dry, flags and missing',error('missing control')) from d;
SQL
duckdb -bail -list < analysis/pilot.sql
