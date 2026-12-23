#!/usr/bin/env python3
import sys,re,json,hashlib,os
from pathlib import Path
D=Path(os.environ.get('TITANSKIES_SOURCE412_DATA',Path(__file__).resolve().parents[2]))/'japan-20261221/messages/table.txt'
if hashlib.sha256(D.read_bytes()).hexdigest() != '4b151a985934f524f8bbf4b346fe9d6ac5c033089344606745cf56115d728966': raise ValueError('unverified dictionary text')
seq={}; elem={}
for line in D.read_text().splitlines():
 p=[x.strip() for x in line.split('|')]
 if len(p)>=6 and re.fullmatch(r'-?\d+',p[2]) and re.fullmatch(r'-?\d+',p[3]) and re.fullmatch(r'\d+',p[4]):
  elem[p[1]]=(int(p[2]),int(p[3]),int(p[4]),p[5]); continue
 if len(p)==4 and p[1] and p[2] and not re.fullmatch(r'[0-9A-Z]{6}',p[2]):
  seq.setdefault(p[1],[]).extend(p[2].split())

def parse(data, weather=False):
 pos=0
 while True:
  start=data.find(b'BUFR',pos)
  if start<0:return
  n=int.from_bytes(data[start+4:start+7],'big'); msg=data[start:start+n]; pos=start+n
  if len(msg)!=n or msg[-4:]!=b'7777': raise ValueError('bad message')
  s1=8; l1=int.from_bytes(msg[s1:s1+3],'big'); s3=s1+l1
  if msg[s1+7]&128: s3+=int.from_bytes(msg[s3:s3+3],'big')
  l3=int.from_bytes(msg[s3:s3+3],'big'); desc=msg[s3+7:s3+l3]; s4=s3+l3
  if msg[s1+9]!=101 or bytes.fromhex('f333') not in desc:continue
  if msg[s3+6]&64: raise ValueError('compressed')
  subsets=int.from_bytes(msg[s3+4:s3+6],'big'); off=s4+4; end=s4+int.from_bytes(msg[s4:s4+3],'big')
  for i in range(subsets):
   length=int.from_bytes(msg[off:off+2],'big'); raw=msg[off:off+length]
   if length<2 or off+length>end: raise ValueError(('subset length',length,off,end))
   bits=int.from_bytes(raw,'big'); total=length*8; at=16; out={}; pairs=[]
   def read(n):
    nonlocal at
    if at+n>total: raise ValueError(('overrun',at,n,total,out,pairs))
    v=(bits>>(total-at-n))&((1<<n)-1); at+=n; return v
   def walk(name,path=''):
    if name.startswith('"'):
     m=re.fullmatch(r'"([^"]+)"(\d+)',name)
     if not m: raise ValueError(('fixed replication',name))
     for _ in range(int(m[2])): walk(m[1],path)
    elif name.startswith('.DTH') or name.startswith('.DTM') or name.startswith('.RE'):
     walk(name[:4]+'....' if name.startswith(('.DTH','.DTM')) else '.RE....',path)
    elif name[0] in '<{(':
     count=read({'<':1,'{':8,'(':16}[name[0]])
     for _ in range(count): walk(name[1:-1],path)
    elif name in elem:
     scale,ref,width,unit=elem[name]; v=read(width)
     if v==(1<<width)-1: val=None
     elif unit=='CCITT IA5': val=v.to_bytes(width//8,'big').decode('ascii','replace').strip()
     else: val=(v+ref)*10**(-scale)
     if name in ('WMOB','WMOS','STSN','YEAR','MNTH','DAYS','HOUR','MINU','CLATH','CLONH','BORG','BUHD','SEQNUM'):out[name]=val
     if weather and (name in ('TMDB','WSPD','PRES') or (path=='BSYWND1' and name=='TPMI')):
      out[name]=-1 if val is None else v
     if name=='TOPC' and val is not None: val=v+ref
     if path=='BSYPCP2': pairs.append((name,val))
    elif name in seq:
     for child in seq[name]: walk(child,name)
    else: raise ValueError(('unknown',name,path))
   walk('NC000101')
   pad=read(8)
   if pad>15 or total-at != pad: raise ValueError(('alignment',total-at,pad,out))
   read(pad)
   out.update(message_offset=start,subset=i+1,precip=pairs); yield out
   off+=length
if __name__=='__main__':
 for p in sys.argv[1:]:
  for x in parse(Path(p).read_bytes()): print(json.dumps(x))
