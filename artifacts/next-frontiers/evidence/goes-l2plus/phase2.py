import urllib.request, urllib.parse, xml.etree.ElementTree as ET, json, io, re, sys, pathlib
import h5py
BASE=pathlib.Path(__file__).resolve().parent
NS={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
BUDGET=[26376632]; LIMIT=26376632+28500000  # cumulative incl phase1; stay <~54.9MB fetched
def dec(v):
    if isinstance(v,bytes): return v.decode('utf-8','replace')
    if hasattr(v,'item'):
        try:
            it=v.item()
            if isinstance(it,bytes): return it.decode('utf-8','replace')
            if isinstance(it,float) and it!=it: return 'NaN'
            return it
        except Exception: pass
    if isinstance(v,float) and v!=v: return 'NaN'
    return v
def list_keys(bucket,prefix,limit=500):
    out=[]
    q={'list-type':'2','prefix':prefix,'max-keys':str(limit)}
    url=f'https://{bucket}.s3.amazonaws.com/?'+urllib.parse.urlencode(q)
    try:
        with urllib.request.urlopen(url,timeout=30) as r: data=r.read(); BUDGET[0]+=len(data)
    except Exception as e: return out,f'ERR {e}'
    root=ET.fromstring(data)
    for e in root.findall('.//s:Contents',NS):
        k=e.findtext('s:Key','',NS)
        if k.endswith('.nc'): out.append({'key':k,'size':int(e.findtext('s:Size','0',NS)),'etag':e.findtext('s:ETag','',NS)})
    return out,None
class RangeFile(io.RawIOBase):
    BLOCK=32768
    def __init__(self,url):
        self.url=url; self.pos=0; self.cache={}; self.bytes_fetched=0; self.requests=0
        req=urllib.request.Request(url,method='HEAD')
        with urllib.request.urlopen(req,timeout=30) as r:
            self.size=int(r.headers['Content-Length']); self.etag=r.headers.get('ETag',''); self.lastmod=r.headers.get('Last-Modified','')
    def _block(self,n):
        if n in self.cache: return self.cache[n]
        if BUDGET[0]>LIMIT: raise RuntimeError('BUDGET_EXCEEDED')
        start=n*self.BLOCK; end=min(self.size,(n+1)*self.BLOCK)-1
        req=urllib.request.Request(self.url,headers={'Range':f'bytes={start}-{end}'})
        with urllib.request.urlopen(req,timeout=30) as r:
            data=r.read(); self.bytes_fetched+=len(data); BUDGET[0]+=len(data); self.requests+=1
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
def probe(bucket,key,meta):
    url=f'https://{bucket}.s3.amazonaws.com/'+urllib.parse.quote(key)
    rec={'bucket':bucket,'key':key,'url':url,'listing_size':meta['size'] if meta else None,'listing_etag':meta['etag'] if meta else None,'method':'range_header_32k','sha256':None,'sha256_note':'not computed: range-header only'}
    try:
        rf=RangeFile(url); rec['head_size']=rf.size; rec['head_etag']=rf.etag; rec['last_modified']=rf.lastmod
        f=h5py.File(rf,'r')
        try:
            rec['globals']={k:dec(v) for k,v in f.attrs.items()}
            datasets=[]
            def visitor(name,obj):
                if isinstance(obj,h5py.Dataset):
                    attrs={k:dec(v) for k,v in obj.attrs.items()}
                    e={'name':name,'shape':list(obj.shape),'dtype':str(obj.dtype),'attrs':attrs}
                    if obj.size<=20:
                        try:
                            val=obj[()]
                            if hasattr(val,'tolist'):
                                lst=val.tolist() if hasattr(val,'tolist') else val
                                e['value']=dec(val.reshape(-1)[0]) if getattr(val,'size',0)==1 else [dec(x) for x in (lst if isinstance(lst,list) else [lst])]
                            else: e['value']=dec(val)
                        except Exception as ex: e['value_error']=str(ex)[:200]
                    datasets.append(e)
            f.visititems(visitor); rec['datasets']=datasets; rec['dataset_names']=[d['name'] for d in datasets]
        finally:
            f.close(); rec['bytes_fetched']=rf.bytes_fetched; rec['range_requests']=rf.requests
        rec['ok']=True
    except Exception as e:
        rec['ok']=False; rec['error']=f'{type(e).__name__}: {e}'[:500]; rec['bytes_fetched']=locals().get('rf',None) and rf.bytes_fetched
    return rec
PAIRS=[
 ('ACH','ABI-L2-ACHAM'),('ACM','ABI-L2-ACMM'),('ACTP','ABI-L2-ACTPM'),('ADP','ABI-L2-ADPM'),
 ('AICE','ABI-L2-AICEF'),('AOD','ABI-L2-AODC'),('BRF/LSA','ABI-L2-LSAM'),('CCL','ABI-L2-CCLM'),
 ('CMIP','ABI-L2-CMIPM'),('COD/COMP','ABI-L2-CODC'),('DMW','ABI-L2-DMWM'),('DSI/LAP','ABI-L2-DSIM'),
 ('TPW/LAP','ABI-L2-TPWM'),('SRB-DSR','ABI-L2-DSRF'),('FDC','ABI-L2-FDCM'),('FDC','ABI-L2-FDCF'),
 ('FSC','ABI-L2-FSCM'),('LST','ABI-L2-LSTM'),('MCMIP','ABI-L2-MCMIPM'),('Rad','ABI-L1b-RadM'),
 ('SST','ABI-L2-SSTF'),('RRQPE','ABI-L2-RRQPEF'),
]
BEFORE='2025/141/16/'; AFTER='2025/141/18/'
results={'pairs':PAIRS,'before_slot':BEFORE,'after_slot':AFTER,'probes':[],'phase1_budget_offset':26376632}
for fam,pref in PAIRS:
    for phase,slot in [('before_DO15',BEFORE),('after_DO15',AFTER)]:
        ks,err=list_keys('noaa-goes19',f'{pref}/{slot}')
        if not ks:
            results['probes'].append({'family':fam,'phase':phase,'prefix':pref,'ok':False,'error':f'no .nc in {slot} ({err})','list_count':0})
            print('MISS',fam,phase,pref,flush=True); continue
        cand=min(ks,key=lambda x:x['size'])
        print(f'{phase} {fam} {pref} size={cand["size"]} {cand["key"].split("/")[-1]}',flush=True)
        rec=probe('noaa-goes19',cand['key'],cand); rec['family']=fam; rec['phase']=phase; rec['prefix']=pref; rec['slot']=slot
        results['probes'].append(rec)
        print(' -> ok',rec.get('ok'),'fetched',rec.get('bytes_fetched'),'cum_budget',BUDGET[0],rec.get('error',''),flush=True)
        (BASE/'do15_probes.json').write_text(json.dumps(results,indent=2,default=str))
        if BUDGET[0]>LIMIT:
            print('BUDGET LIMIT HIT stopping'); sys.exit(0)
print('DONE budget',BUDGET[0])
(BASE/'do15_probes.json').write_text(json.dumps(results,indent=2,default=str))
