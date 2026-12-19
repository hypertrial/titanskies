import urllib.request, urllib.parse, xml.etree.ElementTree as ET, json, sys, io, os
import h5py
BASE='/Volumes/Mac SSD/hypertrial/titanskies/artifacts/next-frontiers/evidence/goes-l2plus'
NS={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
def list_keys(bucket,prefix,limit=50):
    q={'list-type':'2','prefix':prefix,'max-keys':str(limit)}
    url=f'https://{bucket}.s3.amazonaws.com/?'+urllib.parse.urlencode(q)
    with urllib.request.urlopen(url,timeout=30) as r: data=r.read()
    root=ET.fromstring(data)
    out=[]
    for e in root.findall('.//s:Contents',NS):
        out.append({'key':e.findtext('s:Key','',NS),'size':int(e.findtext('s:Size','0',NS)),'etag':e.findtext('s:ETag','',NS)})
    return out

class RangeFile(io.RawIOBase):
    BLOCK=131072
    def __init__(self,url):
        self.url=url; self.pos=0; self.cache={}; self.bytes_fetched=0; self.requests=0
        req=urllib.request.Request(url,method='HEAD')
        with urllib.request.urlopen(req,timeout=30) as r:
            self.size=int(r.headers['Content-Length']); self.etag=r.headers.get('ETag',''); self.lastmod=r.headers.get('Last-Modified','')
    def _block(self,n):
        if n in self.cache: return self.cache[n]
        start=n*self.BLOCK; end=min(self.size,(n+1)*self.BLOCK)-1
        req=urllib.request.Request(self.url,headers={'Range':f'bytes={start}-{end}'})
        with urllib.request.urlopen(req,timeout=30) as r:
            data=r.read(); self.bytes_fetched+=len(data); self.requests+=1
        self.cache[n]=data; return data
    def read(self,n=-1):
        if n is None or n<0: n=self.size-self.pos
        out=bytearray()
        while n>0 and self.pos<self.size:
            b=self.pos//self.BLOCK; off=self.pos%self.BLOCK
            blk=self._block(b); chunk=blk[off:off+n]; out+=chunk; self.pos+=len(chunk); n-=len(chunk)
            if not chunk: break
        return bytes(out)
    def readinto(self,b):
        data=self.read(len(b)); b[:len(data)]=data; return len(data)
    def seek(self,off,whence=0):
        if whence==0: self.pos=off
        elif whence==1: self.pos+=off
        elif whence==2: self.pos=self.size+off
        return self.pos
    def tell(self): return self.pos
    def seekable(self): return True
    def readable(self): return True
    def flush(self): pass

def probe(bucket,key):
    url=f'https://{bucket}.s3.amazonaws.com/'+urllib.parse.quote(key)
    rf=RangeFile(url)
    print('HEAD',rf.size,rf.etag,rf.lastmod,'url',url)
    f=h5py.File(rf,'r')
    def dec(v):
        if isinstance(v,bytes): return v.decode('utf-8','replace')
        if hasattr(v,'item'):
            try:
                it=v.item()
                if isinstance(it,bytes): return it.decode('utf-8','replace')
                return str(it)
            except Exception: return str(v)
        return str(v)
    print('GLOBAL', {k:dec(v) for k,v in f.attrs.items()})
    names=[]
    def visit(name,obj):
        names.append(name)
        if isinstance(obj,h5py.Dataset):
            pass
    f.visit(visit)
    print('NVARS',len(names),names[:80])
    for name in names:
        obj=f[name]
        if isinstance(obj,h5py.Dataset) and obj.size<=3:
            try: print(' SCALAR',name,obj.shape,obj.dtype, obj[()] if obj.size==1 else obj[...])
            except Exception as e: print(' SCALAR ERR',name,e)
    f.close()
    print('FETCHED',rf.bytes_fetched,rf.requests)

if __name__=='__main__':
    bucket=sys.argv[1]; prefix=sys.argv[2]
    ks=list_keys(bucket,prefix,20)
    for k in ks[:10]: print(k)
    if ks:
        # smallest
        k=min(ks,key=lambda x:x['size'])
        print('SMALLEST',k)
        probe(bucket,k['key'])
