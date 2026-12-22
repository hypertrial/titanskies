from pathlib import Path
import shutil,concurrent.futures as cf,subprocess,csv,hashlib,xml.etree.ElementTree as ET
out=Path('history')
jobs=[]
for el in ET.parse(out/'latest.xml').findall('{*}Contents'):
 key=el.find('{*}Key').text
 if key.endswith(('c20260405.tar.gz','c20260409.tar.gz')):
  jobs.append((key,int(el.find('{*}Size').text)))
for station in 'LGM00026544 LGM00026436 LGI0000EVVA BRM00081730 JAM00047772 CHM00057799 MXM00076647'.split():
 for y in [2024,2025]:
  jobs.append((f'hourly/access/by-year/{y}/psv/GHCNh_{station}_{y}.psv',0))
def get(job):
 key,n=job
 url='https://noaa-ghcnh-pds.s3.amazonaws.com/'+key
 f=out/Path(key).name
 assert shutil.disk_usage(out).free>60*2**30
 if not f.exists():
  tmp=f.with_suffix(f.suffix+'.part')
  p=subprocess.run(['curl','-fsSL','--max-time','420','--max-filesize',str(n or 40000000),'--retry','1','-o',str(tmp),url])
  if p.returncode:return [url,p.returncode,'','']
  if n and tmp.stat().st_size!=n:raise ValueError(f)
  tmp.rename(f)
 with f.open('rb') as h:sha=hashlib.file_digest(h,'sha256').hexdigest()
 return [url,0,f.stat().st_size,sha]
with cf.ThreadPoolExecutor(4) as pool, (out/'sources.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['URL','curl_code','bytes','sha256'])
 for r in pool.map(get,jobs):w.writerow(r);f.flush();print(r[0].split('/')[-1],r[1:3],flush=True)
