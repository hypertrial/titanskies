"""Emit source locations while requiring byte-identical projected lines a second time."""
import subprocess,os,tarfile,csv,hashlib,concurrent.futures as cf
from pathlib import Path
if not __debug__:raise RuntimeError('Run without optimization')
from manifest import validate
p=Path('decode')
valid=validate(p/'replay.csv')
raw=Path('../radius/raw')
src=(p/'fast.c').read_text()
assert src.count('subset();')==1
src=src.replace('static long nb=0','static long byte_offset=0;static int subset_no;static long nb=0').replace('nr++;','nr++;printf("%ld %d ",byte_offset,subset_no);').replace('if(c!=\'B\')continue;',"""if(c!='B'){byte_offset++;continue;}
  long start=byte_offset;""").replace('int s=8+wide', 'byte_offset+=n; int s=8+wide').replace('subset();','subset_no=j+1;byte_offset=start;subset();byte_offset=start+n;')
(p/'locator.c').write_text(src)
subprocess.run(['cc','-O3','-fmodules-cache-path='+str(Path('tmp/modules').resolve()),'decode/locator.c','-o','decode/locator'],check=True)
def day(r):
 d=r['day']
 path=p/(d+'.psv')
 f=path.with_suffix('.tmp')
 sha=hashlib.sha256();n=0
 with tarfile.open(raw/(d+'.tar.gz'),'r:gz') as t,f.open('wb') as out:
  for c in r['cycles'].split('+'):
   b=t.extractfile(f'gdas.adpsfc.t{c}z.{d}.bufr').read()
   rows=subprocess.run([p/'locator'],input=b,capture_output=True,check=True).stdout.splitlines(keepends=True)
   prefix=(d+' '+c+' ').encode()
   for row in rows:
    pos,subset,orig=row.split(b' ',2)
    assert b[int(pos):int(pos)+4]==b'BUFR'
    sha.update(orig);n+=1
    out.write(prefix+pos+b' '+subset+b' '+str(n).encode()+b' '+orig[:18]+b'\n')
 assert n==int(r['lines']) and sha.hexdigest()==r['ncep_sha256']
 f.replace(path)
 return n
with cf.ThreadPoolExecutor(3) as pool:
 print('PASS indexed',sum(pool.map(day,valid)))
