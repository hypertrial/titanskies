"""Partial archive comparison with explicitly complete station files only."""
from pathlib import Path
import zlib,io,csv,subprocess,concurrent.futures as cf,hashlib,tarfile,sys
if not __debug__:raise SystemExit('assertions required')
path=Path('history/july')
size=8*2**20;n=20
m={a['release']:a for a in csv.DictReader(open('history/prefix/sample.csv'))}
def get(job):
 d,i=job
 f=path/f'{d}-{i:02}.slice';headers=f.with_suffix('.header')
 lo=i*size;hi=lo+size-1
 if not f.exists() and 'fetch' in sys.argv:
  tmp=f.with_suffix('.tmp')
  subprocess.run(['curl','-fsSL','--retry','2','--max-time','170','--range',f'{lo}-{hi}','--max-filesize',str(size),'-H','If-Match: '+m[d]['etag'],'-D',str(headers),'-o',str(tmp),m[d]['url']],check=True)
  tmp.rename(f)
 assert f.stat().st_size==size and f'content-range: bytes {lo}-{hi}/' in headers.read_text().lower() and m[d]['etag'] in headers.read_text()
 return f
with cf.ThreadPoolExecutor(8) as pool:
 files=list(pool.map(get,[(d,i) for d in ['20260719','20260720'] for i in range(n)]))
for d in ['20260719','20260720']:
 with (path/(d+'.psv')).open('wb') as out,(path/(d+'.csv')).open('w') as f:
  w=csv.writer(f);w.writerow(['member','size','sha256','first_date','last_date'])
  proc=subprocess.Popen(['vintage/scan'],stdin=subprocess.PIPE,stdout=out)
  raw=b''.join(p.read_bytes() for p in files if p.name.startswith(d))
  assert raw[:1048576]==Path('history/prefix',d+'.slice').read_bytes()
  # Stream complete regular members. The final incomplete member is deliberately ignored.
  with tarfile.open(fileobj=io.BytesIO(raw),mode='r|gz') as t:
   try:
    for member in t:
     if not member.isfile():continue
     body=t.extractfile(member).read()
     assert len(body)==member.size
     lines=body.splitlines()
     w.writerow([member.name,len(body),hashlib.sha256(body).hexdigest(),lines[1].split(b'|')[2].decode(),lines[-1].split(b'|')[2].decode()])
     proc.stdin.write(body)
     if not body.endswith(b'\n'):proc.stdin.write(b'\n')
   except tarfile.ReadError as e:
    if 'unexpected end of data' not in str(e):raise
  proc.stdin.close()
  assert proc.wait()==0
