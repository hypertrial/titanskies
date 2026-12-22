import csv,collections,hashlib
from pathlib import Path
if not __debug__:raise RuntimeError('Run without optimization')
out=Path('history')
with (out/'historical.csv').open('w') as f:
 w=csv.writer(f);w.writerow('station year kind rows observation_rows rows_412 first_412 last_412 sources sha256'.split())
 for p in sorted(out.glob('GHCNh*.psv')):
  _,sid,y=p.stem.split('_')
  sha=hashlib.sha256(p.read_bytes()).hexdigest()
  with p.open() as inp:
   r=csv.reader(inp,delimiter='|'); header=next(r)
   v={k:header.index(k) for k in ('precipitation','precipitation_3_hour','precipitation_24_hour','precipitation_15_minute')}
   for k,i in v.items():assert header[i+4]==k+'_Source_Code'
   count={k:collections.Counter() for k in v};dates={k:[] for k in v}
   n=0
   for a in r:
    assert a[0]==sid and len(a)==len(header) and a[2].startswith(y)
    n+=1
    for k,i in v.items():
     if a[i+4]=='412':dates[k].append(a[2])
     if a[i]:count[k][a[i+4]]+=1
   for k in v:
    w.writerow([sid,y,k,n,sum(count[k].values()),len(dates[k]),min(dates[k],default=''),max(dates[k],default=''),str(dict(count[k])),sha])
