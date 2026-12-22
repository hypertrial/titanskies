import concurrent.futures as cf, subprocess, pathlib, hashlib, os
root=pathlib.Path(__file__).parent
jobs=[('20260405',1597952432,'a51861e6685b18cf3ceb7614dabc85e2'),('20260409',1634555816,'bad19538ccaab3556ebb61e6a7621e90')]
chunk=16*1024*1024
for date,size,etag in jobs:
 name=f'ghcn-hourly_v1.1.0_d2026_c{date}.tar.gz'; url='https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/archive/'+name
 def fetch(i):
  start=i*chunk; end=min(size,start+chunk)-1; p=root/f'{date}.{i:03}.part'
  if p.exists() and p.stat().st_size==end-start+1:return
  subprocess.run(['curl','-fsSL','--retry','3','--max-time','240','--range',f'{start}-{end}','-o',str(p),url],check=True)
  if p.stat().st_size != end-start+1:raise RuntimeError(f'wrong length {p} {p.stat().st_size}')
 n=(size+chunk-1)//chunk
 with cf.ThreadPoolExecutor(max_workers=16) as pool:list(pool.map(fetch,range(n)))
 h=hashlib.md5(); out=root/name
 with out.open('wb') as w:
  for i in range(n):
   p=root/f'{date}.{i:03}.part'; data=p.read_bytes(); w.write(data); h.update(data); p.unlink()
 print(name,out.stat().st_size,h.hexdigest(),flush=True)
 if h.hexdigest()!=etag:raise RuntimeError('ETag mismatch')
