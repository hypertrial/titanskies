"""Public PERSIANN daily files. Satellite context only. Source-day convention UTC midnight."""
import gzip,struct,math,csv,datetime as dt,sys,hashlib,subprocess,shutil,concurrent.futures as cf
from pathlib import Path
if not __debug__:raise RuntimeError('Run without optimization')
root=Path('satellite')
metadata=Path('../observations-20261221/stations/ghcnh-station-list.csv')
with metadata.open() as f:
 coords={r['GHCN_ID']:(float(r['LATITUDE']),float(r['LONGITUDE'])) for r in csv.DictReader(f) if r['LATITUDE'] and r['LONGITUDE']}
def idx(lat,lon):
 if not (-60<lat<=60 and -180<=lon<=360):return None
 return int((60-lat)*4),int((lon%360)*4)
assert idx(59.875,.125)==(0,0) and idx(-59.875,-.125)==(479,1439) and idx(-60,10) is None
def sample(b,ll):
 if not ll:return ['no coordinates',None,None,None,None]
 ij=idx(*ll)
 if ij is None:return ['outside grid',None,None,None,None]
 y,x=ij
 def val(i,j):
  if i<0 or i>=480:return None
  z=struct.unpack_from('>f',b,4*(i*1440+j%1440))[0]
  if z==-9999:return None
  assert math.isfinite(z) and z>=0,z
  return round(z,5)
 values=[v for i in range(y-1,y+2) for j in range(x-1,x+2) if (v:=val(i,j)) is not None]
 z=val(y,x)
 return ['sampled' if z is not None else 'nodata',z,max(values,default=None),len(values),f'{y}/{x}']
def name(d):return root/('ms6s4_d'+dt.date.fromisoformat(d).strftime('%y%j')+'.bin.gz')
def unpack(p):
 with gzip.open(p) as g:b=g.read(480*1440*4+1)
 assert len(b)==480*1440*4,p
 return b
def fetch(d):
 p=name(d);url='https://persiann.eng.uci.edu/CHRSdata/PERSIANN/daily/'+p.name
 if not p.exists():
  assert shutil.disk_usage(root).free>60*2**30
  tmp=p.with_suffix('.part')
  h=subprocess.run(['curl','-fsSL','--max-time','60','--retry','1','--max-filesize','3500000','-o',str(tmp),url])
  if h.returncode:return [d,url,h.returncode,'']
  unpack(tmp);tmp.rename(p)
 return [d,url,0,hashlib.sha256(p.read_bytes()).hexdigest()]
pilot=[('LGM00026544','2026-07-05'),('LGM00026436','2026-07-05'),('LGI0000EVVA','2026-06-06'),('JAM00047772','2026-09-27'),('BRM00081730','2026-04-04'),('USW00012916','2026-06-18'),('USW00013737','2026-11-06'),('USW00013748','2026-08-21'),('USW00013894','2026-05-22')]
if __name__=='__main__':
 keys={pair:{'pilot'} for pair in pilot}
 if 'all' in sys.argv:
  for source in ('analysis/extremes.csv','analysis/paired.csv','controls/sample.csv'):
   for line in csv.DictReader(open(source)):
    keys.setdefault((line['station'],line['dy']),set()).add(Path(source).stem)
 days=sorted({d for _,d in keys})
 if 'fetch' in sys.argv:
  with cf.ThreadPoolExecutor(4) as pool, (root/('manifest.csv' if 'all' in sys.argv else 'pilot-sources.csv')).open('w') as f:
   w=csv.writer(f);w.writerow(['date','URL','curl_code','sha256'])
   for row in pool.map(fetch,days):w.writerow(row);f.flush()
 with (root/('observations.csv' if 'all' in sys.argv else 'pilot.csv')).open('w') as f:
  w=csv.writer(f);w.writerow('station dy groups lat lon status cell_mm max_3x3_mm valid_cells row_col'.split())
  for d in days:
   b=unpack(name(d)) if name(d).exists() else None
   for (s,date),group in sorted(keys.items()):
    if date!=d:continue
    ll=coords.get(s)
    r=sample(b,ll) if b else ['absent date',None,None,None,None]
    w.writerow([s,d,'+'.join(sorted(group)),*(ll or ('','')),*r])
