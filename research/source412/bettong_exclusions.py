"""Raw NCEPLIBS subset missing-identity masks; independent of coordinate bit offsets."""
import argparse, hashlib, json, os, resource, shutil, stat, subprocess, tarfile, tempfile, time
from pathlib import Path
R=Path(__file__).resolve().parents[3]; D=R/'titanskies-data'; O=R/'output/bettong-412-02/exclusions02'
REPLAY=D/'radius/replay.log'; RPIN='065b03c280e9820b0023c3a710000bcdc7db8d458f7a2070020ed88229cd7dbd'
F90='''program masks
 implicit none
 integer ireadmg,ireadsb,ibfms,date,n,i,mask,counts(0:127)
 real(8) a(7,1)
 character(8) subset
 character(1024) path
 counts=0
 call get_command_argument(1,path)
 open(20,file=trim(path),form='unformatted',status='old')
 call datelen(10)
 call openbf(20,'IN',20)
 do while(ireadmg(20,subset,date)==0)
  if(subset/='NC000101')cycle
  do while(ireadsb(20)==0)
   call ufbint(20,a,7,1,n,'WMOB WMOS YEAR MNTH DAYS HOUR MINU')
   if(n/=1)error stop 'identity missing sequence'
   mask=0
   do i=1,7
    if(ibfms(a(i,1))/=0)mask=ibset(mask,i-1)
   enddo
   counts(mask)=counts(mask)+1
  enddo
 enddo
 call closbf(20)
 do i=0,127
  if(counts(i)>0)write(*,'(i0,1x,i0)')i,counts(i)
 enddo
end program masks
'''
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while b:=f.read(1048576): h.update(b)
 return h.hexdigest()
def snapshot(path, expected):
 raw=path.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=expected: raise ValueError('snapshot digest mismatch: '+str(path))
 return raw

def parse_snapshots(replay, coordinates, weather):
 lines=[line.split() for line in replay.decode().splitlines()]
 if len(lines)!=266 or any(len(x)!=4 for x in lines): raise ValueError('invalid replay')
 inv={x[0]:x[1:] for x in lines}
 coords=[json.loads(l) for l in coordinates.splitlines()]
 weather=[json.loads(l) for l in weather.splitlines()]
 coord_rows=[x for x in coords if 'day' in x]
 if len(coord_rows)!=266 or len(weather)!=266 or any(x.get('mismatches')!=0 for x in weather): raise ValueError('invalid receipts')
 coords={x['day']:x for x in coord_rows}; weather={x['day']:x for x in weather}
 if len(inv)!=266 or len(coords)!=266 or len(weather)!=266 or set(inv)!=set(coords) or set(inv)!=set(weather): raise ValueError('inventory discrepancy')
 return inv,coords,weather

def publish_decoder(source, destination_dir):
 source.chmod(0o500)
 with source.open('rb') as binary: os.fsync(binary.fileno())
 pin=sha(source); target=destination_dir/('decoder-'+pin)
 try:
  os.link(source,target)
 except FileExistsError:
  if sha(target)!=pin or stat.S_IMODE(target.stat().st_mode)!=0o500: raise ValueError('existing decoder differs')
 source.unlink()
 fd=os.open(destination_dir,os.O_RDONLY)
 try: os.fsync(fd)
 finally: os.close(fd)
 return target,pin

def compile_decoder():
 O.mkdir(parents=True,exist_ok=True)
 env=D/'baker-rerun/model/env'; lib=D/'japan-20261221/messages/build5/src'
 with tempfile.TemporaryDirectory(prefix='build-',dir=O) as td:
  build=Path(td); (build/'decoder.f90').write_text(F90)
  subprocess.run([str(env/'bin/arm64-apple-darwin20.0.0-gfortran'),'-I'+str(lib/'include/bufr_4'),'-S',str(build/'decoder.f90'),'-o',str(build/'decoder.s')],check=True)
  subprocess.run(['clang','-c',str(build/'decoder.s'),'-o',str(build/'decoder.o')],check=True)
  subprocess.run(['clang',str(build/'decoder.o'),str(lib/'libbufr_4.a'),'-L'+str(env/'lib'),'-Wl,-rpath,'+str(env/'lib'),'-lgfortran','-o',str(build/'decoder')],check=True)
  return publish_decoder(build/'decoder',O)

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--first',action='store_true'); a=ap.parse_args()
 replay=snapshot(REPLAY,RPIN)
 coordinates=snapshot(R/'output/bettong-412-02/coordinates01.jsonl','2ff7affc7e571e5143ccf9cfb0746ab36b83766297aa839d12c188483d8eec8f')
 weather=snapshot(R/'output/bettong-412-02/weather/full.log','61ba6593557d941bc963ae6326d11d9901fecc98d682c511f482c189d485da3c')
 inv,coords,weather=parse_snapshots(replay,coordinates,weather)
 decoder,pin=compile_decoder()
 for day in sorted(inv):
  start=time.monotonic(); archive=D/'radius/raw'/f'{day}.tar.gz'; n,pinraw,_=inv[day]; c=coords[day]; w=weather[day]
  if sha(archive)!=pinraw or c['archive']!=pinraw or w['archive_sha256']!=pinraw: raise ValueError('archive mismatch')
  cycles=['00','06','12']+([] if day=='20260901' else ['18'])
  if int(n)!=len(cycles): raise ValueError('cycle count')
  totals=[0]*128; per={}
  with tempfile.TemporaryDirectory(dir=O) as tmp,tarfile.open(archive,'r:gz') as ar:
   names=[f'gdas.adpsfc.t{x}z.{day}.bufr' for x in cycles]
   members=[m for m in ar if m.name.startswith('gdas.adpsfc.') and m.name.endswith('.bufr')]
   if sorted(x.name for x in members)!=names: raise ValueError('members')
   for cycle,name in zip(cycles,names,strict=True):
    m=ar.getmember(name)
    if not m.isfile() or m.size>40_000_000: raise ValueError('staging cap')
    path=Path(tmp)/'cycle.bufr'
    with ar.extractfile(m) as src,path.open('wb') as out: shutil.copyfileobj(src,out,1048576)
    p=subprocess.run([str(decoder),str(path)],capture_output=True,check=True)
    if len(p.stdout)>4096 or len(p.stderr)>4096: raise ValueError('unexpected output')
    pairs=[tuple(map(int,l.split())) for l in p.stdout.splitlines()]
    if len({k for k,v in pairs})!=len(pairs) or any(k<0 or k>127 or v<=0 for k,v in pairs): raise ValueError('invalid masks')
    for k,v in pairs: totals[k]+=v
    per[cycle]=dict(pairs); path.unlink()
    valid=dict(pairs).get(0,0)
    if valid!=c['cycles'][cycle] or valid!=w['cycles'][name]: raise ValueError('cycle mismatch')
  if totals[0]!=c['rows'] or totals[0]!=w['rows'] or sum(totals[1:])!=c['excluded'] or c['projection']!=w['projection_sha256']: raise ValueError('daily mismatch')
  if sha(archive)!=pinraw or sha(decoder)!=pin: raise ValueError('input changed')
  out={'day':day,'valid':totals[0],'excluded':sum(totals[1:]),'mask_counts':{str(i):v for i,v in enumerate(totals) if v},'cycles':per,'seconds':time.monotonic()-start,'rss_bound':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss+resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,'decoder':pin}
  if out['rss_bound']>=1_000_000_000: raise ValueError('RSS bound')
  print(json.dumps(out),flush=True)
  if a.first: break
if __name__=='__main__': main()
