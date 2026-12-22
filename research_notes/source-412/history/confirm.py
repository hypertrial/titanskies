"""Re-read both July releases in Python, keeping nominal and 24h fields at candidate timestamps."""
import csv,tarfile,io,hashlib,collections
from pathlib import Path
if not __debug__:raise SystemExit('assertions required')
path=Path('history/july')
def rows(name):
 with (path/name).open() as f:return list(csv.DictReader(f))
targets={(r['station'],r['utc']):r for r in rows('markers.csv') if r['both_stations']=='true'}
assert len(targets)==sum(a['both_stations']=='true' for a in rows('markers.csv'))
print('common keys',len(targets),len(set(k[0] for k in targets)),collections.Counter(k[0][:2] for k in targets))
stations={k[0] for k in targets}
fields={}
for d in ['20260719','20260720']:
 toc={a['member']:a for a in rows(d+'.csv')}
 b=b''.join(f.read_bytes() for f in sorted(path.glob(d+'-*.slice')))
 assert len(b)==160*2**20
 member_count=0;found=set()
 with tarfile.open(fileobj=io.BytesIO(b),mode='r|gz') as t:
  for m in t:
   if not m.isfile():continue
   if m.name not in toc:break
   member_count+=1
   body=t.extractfile(m).read()
   assert hashlib.sha256(body).hexdigest()==toc[m.name]['sha256']
   if m.name[8:19] not in stations:continue
   found.add(m.name[8:19])
   reader=csv.reader(io.StringIO(body.decode()),delimiter='|')
   h=next(reader); k=h.index('precipitation');j=h.index('precipitation_24_hour')
   for number,a in enumerate(reader,2):
    key=(a[0],a[2])
    if key not in targets:continue
    assert (d,key) not in fields
    fields[d,key]=[number]+a[k:k+6]+a[j:j+6]
 assert found==stations and member_count==len(toc)
c=collections.Counter()
with (path/'witnesses.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['station','utc','status']+[s+'_'+k for s in ('old','new') for k in ('row','amt','mc','qc','report','source','id','daily','mc24','qc24','report24','source24','id24')])
 for key,r in sorted(targets.items()):
  a=fields.get(('20260719',key));b=fields['20260720',key]
  assert b[1]==r['latest'] and b[2:6]==['','','FM94_1','412'] and b[6]==r['native_id']
  assert b[8:13]==b[2:7] and b[7]
  state='absent timestamp' if a is None else 'empty' if not a[1] else 'replaced' if a[1]!=b[1] else 'same amount'
  c[state]+=1
  w.writerow([*key,state,*(a or ['']*13),*b])
print(c)
