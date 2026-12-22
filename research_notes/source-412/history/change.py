"""Station-level partial-release test, with both station files complete before comparison."""
import csv,tarfile,io,zlib,hashlib
from pathlib import Path
if not __debug__:raise SystemExit('assertions required')
path=Path('history/prefix')
records={}
for d in ['20260719','20260720']:
 buf=zlib.decompressobj(31).decompress((path/(d+'.slice')).read_bytes())
 with tarfile.open(fileobj=io.BytesIO(buf),mode='r:') as t:
  for m in t:
   if not m.isfile():continue
   if m.offset_data+m.size+512>len(buf):break
   raw=t.extractfile(m).read()
   if not ('AEI0000OMAA' in m.name or 'AEI0000OMAD' in m.name):continue
   rows=csv.reader(io.StringIO(raw.decode()),delimiter='|');h=next(rows);j=h.index('precipitation')
   print(d,m.name,hashlib.sha256(raw).hexdigest())
   for r in rows:
    key=r[0],r[2]
    assert d not in records.get(key,{})
    records.setdefault(key,{})[d]=r[j:j+6]
with (path/'change.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['station','utc']+[date+'_'+k for date in ('old','new') for k in ('amt','mc','qc','report','source','sid')])
 for k,v in sorted(records.items()):
  if v.get('20260720',[None]*6)[4]=='412':
   w.writerow([*k,*v.get('20260719',['row absent']*6),*v['20260720']])
