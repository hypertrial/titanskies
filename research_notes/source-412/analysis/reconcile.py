import csv,hashlib
from pathlib import Path
if not __debug__:raise RuntimeError('Run without optimization')
def rows(file):
 d={}
 with open(file) as h:
  for a in csv.DictReader(h):
   k=(a['station'],a['dy'])
   assert k not in d
   d[k]=(int(a['pub10']),int(a['ref10']))
 return d
l=rows('analysis/paired.csv')
r=rows('replication/daily.csv')
bad=[(k,l.get(k),r.get(k)) for k in sorted(set(l)|set(r)) if l.get(k)!=r.get(k)]
Path('analysis/differences.txt').write_text(''.join(f'{record}\n' for record in bad))
assert not bad and len(r)==21629
print('PASS',len(l),'identical unique station/dates and amounts',hashlib.sha256(Path('replication/daily.csv').read_bytes()).hexdigest())
