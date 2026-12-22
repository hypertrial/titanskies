"""Small fixed byte-range sample. Never infer absence in unsampled members."""
import csv,tarfile,io,zlib,hashlib,subprocess,sys,concurrent.futures as cf,xml.etree.ElementTree as ET
from pathlib import Path
if not __debug__:raise SystemExit('assertions required')
path=Path('history/prefix')
toc=[(e.find('{*}Key').text,e.find('{*}ETag').text,int(e.find('{*}Size').text)) for e in ET.parse('history/latest.xml').findall('{*}Contents')][8:]
def get(z):
 key,etag,n=z;d=key[-15:-7];url='https://noaa-ghcnh-pds.s3.amazonaws.com/'+key
 p=path/(d+'.slice'); h=p.with_suffix('.header')
 if not p.exists() and 'fetch' in sys.argv:
  tmp=p.with_suffix('.tmp')
  s=subprocess.run(['curl','-fsSL','--retry','1','--max-time','55','--range','0-1048575','--max-filesize','1048576','-H','If-Match: '+etag,'-D',str(h),'-o',str(tmp),url])
  if s.returncode:return [d,'unavailable',url,etag,'',0,0,0],[]
  tmp.rename(p)
 if not p.exists():return [d,'unavailable',url,etag,'',0,0,0],[]
 b=p.read_bytes()
 assert len(b)==1048576 and f'content-range: bytes 0-1048575/{n}' in h.read_text().lower() and etag in h.read_text()
 buf=zlib.decompressobj(31).decompress(b,100000000)
 members=0;rows=0;data=[]
 with tarfile.open(fileobj=io.BytesIO(buf),mode='r:') as t:
  for m in t:
   if not m.isfile():continue
   if m.offset_data+m.size+512>len(buf):break
   a=csv.reader(io.StringIO(t.extractfile(m).read().decode()),delimiter='|')
   header=next(a);members+=1
   j=[header.index(k) for k in ('precipitation','precipitation_3_hour','precipitation_24_hour','precipitation_15_minute')]
   for line in a:
    rows+=1
    for kind,i in enumerate(j):
     if line[i+4]=='412':data.append([d,line[0],line[2],kind,line[i],line[i+1],line[i+2],line[i+3],line[i+5]])
 return [d,'prefix',url,etag,hashlib.sha256(b).hexdigest(),members,rows,len(data)],data
if __name__=='__main__':
 with cf.ThreadPoolExecutor(5) as pool, (path/'sample.csv').open('w') as f, (path/'fields.csv').open('w') as g:
  w=csv.writer(f);w.writerow('release scope url etag sha256 members rows fields'.split())
  v=csv.writer(g);v.writerow('release station utc kind amt mc qc report native_id'.split())
  for r,a in pool.map(get,toc):
   w.writerow(r);v.writerows(a);f.flush();g.flush()
