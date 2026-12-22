import csv, collections, datetime, glob, os, subprocess, hashlib
from decimal import Decimal
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
os.environ['TMPDIR']=str(Path('tmp').resolve())
groups=collections.defaultdict(list)
source_counts=collections.Counter()
with open('../../radius/periods/all.psv',newline='') as f:
 for r in csv.DictReader(f,delimiter='|'):
  if r['kind']=='0':
   groups[(r['station'],r['utc'][:10])].append((r['utc'],r['report'],r['sid']))
   source_counts[(r['sid'],r['utc'])]+=1
print('nominal station-days',len(groups),flush=True)
candidates={}
for key,rows in groups.items():
 if len(rows)!=24: continue
 if any(len(t)!=19 or t[11:13] not in [f'{h:02}' for h in range(24)] or t[13:]!=':00:00' or rep!='FM94_1' or not sid.startswith('WMO-') or not sid[4:].isdigit() for t,rep,sid in rows): continue
 if len({t for t,_,_ in rows})!=24 or len({sid for _,_,sid in rows})!=1 or any(source_counts[(sid,t)]!=1 for t,_,sid in rows): continue
 candidates[key]=rows
print('complete nominal station-days',len(candidates),flush=True)
del groups,source_counts
needed=collections.defaultdict(set)
for (station,day),rows in candidates.items():
 for t,_,sid in rows:
  d=datetime.date.fromisoformat(day); needed[d.strftime('%Y%m%d')].add((sid[4:],t[:10].replace('-','')+t[11:13]+'00')); needed[(d+datetime.timedelta(days=1)).strftime('%Y%m%d')].add((sid[4:],t[:10].replace('-','')+t[11:13]+'00'))
found=collections.defaultdict(list)
missing=[]
for day,keys in sorted(needed.items()):
 p=Path('../../radius/raw')/(day+'.txt')
 if not p.exists(): missing.append(day); continue
 with p.open() as f:
  for line in f:
   a=line.split()
   if len(a)<5 or (a[0],a[1]) not in keys: continue
   vals=[]
   for i in range(5,len(a)-1,2):
    if a[i]=='1':
     try: vals.append(int(a[i+1]))
     except ValueError: vals.append(-1)
   found[(a[0],a[1])].append(vals)
print('raw matched keys',len(found),'missing files',len(missing),flush=True)
with open('reference_candidates.csv','w',newline='') as f:
 w=csv.writer(f); w.writerow(['station','dy','ref10'])
 for (station,day),rows in sorted(candidates.items()):
  vals=[]
  d=datetime.date.fromisoformat(day)
  if d.strftime('%Y%m%d') in missing or (d+datetime.timedelta(days=1)).strftime('%Y%m%d') in missing: continue
  for t,_,sid in rows:
   k=(sid[4:],t[:10].replace('-','')+t[11:13]+'00'); matches=found.get(k,[])
   if len(matches)!=1 or len(matches[0])!=1 or matches[0][0]<0: break
   vals.append(matches[0][0])
  if len(vals)==24: w.writerow([station,day,sum(vals)])
sql="""SET temp_directory='tmp'; SET memory_limit='4GB'; COPY (SELECT c.station,c.dy,CAST(d.val*10 AS BIGINT) AS pub10,c.ref10,d.code FROM read_csv('reference_candidates.csv',header=true,types={'station':'VARCHAR','dy':'DATE','ref10':'BIGINT'}) c JOIN daily d ON c.station=d.STATION AND c.dy=d.dy WHERE d.val>=0 AND d.val*10=trunc(d.val*10)) TO 'joined.csv' (HEADER, DELIMITER ',');"""
subprocess.run(['duckdb','-readonly','../../japan-20261221/global/scan.db','-c',sql],check=True)
counts=collections.Counter(); rows=[]; seen=collections.Counter()
with open('joined.csv',newline='') as f:
 for r in csv.DictReader(f): seen[(r['station'],r['dy'])]+=1; rows.append(r)
with open('daily.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow(['station','dy','pub10','ref10'])
 for r in sorted(rows,key=lambda x:(x['station'],x['dy'])):
  if seen[(r['station'],r['dy'])]!=1: continue
  p=int(r['pub10']); ref=int(r['ref10']); direction='pub_yes_ref_no' if p>=500 and ref<500 else 'pub_no_ref_yes' if p<500 and ref>=500 else 'both_yes' if p>=500 else 'both_no'
  counts[(r['code'],direction)]+=1;w.writerow([r['station'],r['dy'],p,ref])
print('joined rows',len(rows),'duplicate station-days excluded',sum(v for v in seen.values() if v!=1),'missing raw files',','.join(missing))
print('counts code,direction,n')
for (code,direction),n in sorted(counts.items()): print(code,direction,n,sep=',')
print('totals',dict(collections.Counter({d:sum(n for (c,x),n in counts.items() if x==d) for d in ['both_yes','both_no','pub_yes_ref_no','pub_no_ref_yes']})))
print('daily.csv sha256',hashlib.sha256(Path('daily.csv').read_bytes()).hexdigest())
