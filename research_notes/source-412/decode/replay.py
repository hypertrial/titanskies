"""Re-read raw BUFR using the DX-based compiled projection and validate whole lines against NCEPLIBS."""
import tarfile,subprocess,csv,hashlib,sys,concurrent.futures as cf
from pathlib import Path
if not __debug__:raise RuntimeError('Run without optimization')
root=Path('decode')
expected={r[0]:r[1:] for r in (line.split() for line in open('../radius/replay.log'))}
assert len(expected)==266
sha=lambda b:hashlib.sha256(b).hexdigest()
def decode(b):
 p=subprocess.run([root/'fast'],input=b,capture_output=True,check=True)
 return p.stdout,tuple(map(int,p.stderr.split()))
def fixtures():
 for stem in ('synthetic','five','compressed'):
  f=Path('fixtures',stem+'.bufr')
  if stem=='compressed':
   p=subprocess.run([root/'fast'],input=f.read_bytes(),capture_output=True)
   assert p.returncode==2 and not p.stdout
  else:
   out,counts=decode(f.read_bytes())
   assert b'\n'.join(l.replace(b' - - -',b'') for l in out.splitlines())==f.with_suffix('.txt').read_bytes().strip()
def replay(day):
 name=Path('../radius/raw',day+'.tar.gz')
 raw=name.with_name(day+'.txt').read_bytes()
 parts=[];counts=[];cycles=[]
 with tarfile.open(name,'r:gz') as t:
  members={m.name:m for m in t if m.name.startswith('gdas.adpsfc.') and m.name.endswith('.bufr')}
  for c in ('00','06','12','18'):
   file=f'gdas.adpsfc.t{c}z.{day}.bufr'
   if (day,c)==('20260901','18'):
    assert file not in members
    continue
   b=t.extractfile(members[file]).read()
   end=0
   for _ in range(5):
    i=b.index(b'BUFR',end);end=i+int.from_bytes(b[i+4:i+7],'big')
   if sha(b[:end])!='d70150c214d5f3c6643d0224c60ac99948da17d61cfaec057d2f83db75ed16ad':
    raise ValueError(('dictionary change',day,c,sha(b[:end])))
   out,k=decode(b)
   counts.append(k);parts.append(out);cycles.append(c)
  assert len(cycles)==len(members)==int(expected[day][0])
 total=b''.join(parts)
 if total!=raw:
  (root/(day+'.quarantine')).write_bytes(total)
  raise ValueError(('difference',day))
 assert sha(raw)==expected[day][2]
 return [day,'+'.join(cycles),len(cycles),*map(sum,zip(*counts)),sha(total),sha(raw)]
if __name__=='__main__':
 fixtures()
 pilot=['20260705','20260927','20260708','20260804','20261001','20261202','20260404','20260606','20260901']
 from manifest import validate
 tmp=root/'replay.tmp'
 with tmp.open('w') as f,cf.ThreadPoolExecutor(3) as pool:
  w=csv.writer(f);w.writerow('day cycles ncycle messages subsets lines bitreader_sha256 ncep_sha256'.split())
  for batch in [pilot,sorted(set(expected)-set(pilot))]:
   for rec in pool.map(replay,batch):
    w.writerow(rec);f.flush()
   print('Passed',len(batch),'dates',flush=True)
 validate(tmp)
 tmp.replace(root/'replay.csv')
