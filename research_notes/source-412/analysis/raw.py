"""Re-read SSOD and annual PRCP without the existing DuckDB reference tables."""
import csv,tarfile,gzip,io,subprocess
from decimal import Decimal
if not __debug__:raise RuntimeError('Run without optimization')
q="select station,dy,pub10,code,hit,reproduced from ext order by station,dy"
p=subprocess.run(['duckdb','-readonly','-csv','analysis/data.db',q],capture_output=True,check=True)
def unique(source,key,value,expected):
 d={}
 for a in source:
  k=key(a)
  if k in d:raise ValueError(k)
  d[k]=value(a)
 if len(d)!=expected:raise ValueError((expected,len(d)))
 return d
pending=unique(csv.DictReader(io.StringIO(p.stdout.decode())),lambda a:(a['station'],a['dy']),lambda a:a,807679)
assert len(pending)==807679
pub=unique(csv.DictReader(open('analysis/all-published-extremes.csv')),lambda a:(a['STATION'],a['dy']),lambda a:int(a['pub10']),12634)
eligible={};n=0;seen=set()
with tarfile.open('../japan-20261221/global/d2026_c20261219.tar.gz','r|gz') as archive:
 for member in archive:
  if not member.isfile():continue
  rows=csv.reader(io.TextIOWrapper(io.BytesIO(archive.extractfile(member).read()),encoding='utf-8-sig',newline=''))
  header=next(rows)
  j=header.index('total_precipitation');k=header.index('total_precipitation_Measurement_Code')
  for row in rows:
   if not row:continue
   n+=1;key=row[0],row[2]
   amount=Decimal(row[j])*10
   if amount>=1000:assert pub.pop(key)==amount
   if key in seen:raise ValueError(('duplicate daily key',key))
   if key in pending:
    seen.add(key)
    a=pending.pop(key)
    assert amount==int(a['pub10']) and row[k]==a['code'],(key,row[j],a)
    if a['hit']==a['reproduced']=='true':eligible[(row[0],row[2].replace('-',''))]=amount
assert not pub and not pending and len(eligible)==39677
print('PASS independent daily release',n,'rows, all 807679 nominal-source joins, 12634 published extremes, 39677 matching signature days',flush=True)
annual=unique(csv.DictReader(open('analysis/annual-chain.csv')),lambda a:(a['station'],a['dy'].replace('-','')),lambda a:int(a['pub10']),229)
high=0
with gzip.open('../world-412/raw/daily2026.gz','rb') as f:
 for line in f:
  if b',PRCP,' not in line:continue
  a=line.decode('ascii').rstrip('\r\n').split(',')
  assert len(a)==8
  if a[2]=='PRCP' and a[6]=='2' and not a[5]:
   key=(a[0],a[1])
   if eligible.get(key)==int(a[3]):
    assert annual.pop(key)==int(a[3])
    high+=int(a[3])>=1000
assert not annual and high==2
print('PASS annual PRCP rows 229 including two at least 100 mm')
