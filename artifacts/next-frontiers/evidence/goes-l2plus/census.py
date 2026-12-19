import urllib.request, urllib.parse, urllib.error, xml.etree.ElementTree as ET, json, hashlib, io, re, sys, time, pathlib
import h5py
BASE=pathlib.Path(__file__).resolve().parent
NS={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
BUDGET=[0]; LIMIT=55_000_000
BUDGET_HIT=[False]

def http_get(url,timeout=30):
    with urllib.request.urlopen(url,timeout=timeout) as r: return r.read(),r

def dec(v):
    if isinstance(v,bytes): return v.decode('utf-8','replace')
    if hasattr(v,'tolist') and getattr(v,'size',99)>20:
        try: return f'<array len={v.size} first={v.reshape(-1)[:5].tolist()}>'
        except Exception: return str(v)
    if hasattr(v,'item'):
        try:
            it=v.item()
            if isinstance(it,bytes): return it.decode('utf-8','replace')
            if isinstance(it,float) and it!=it: return 'NaN'
            return it
        except Exception: pass
    if isinstance(v,float) and v!=v: return 'NaN'
    return v

def list_keys(bucket,prefix,limit=200):
    out=[]; token=None
    while len(out)<limit:
        q={'list-type':'2','prefix':prefix,'max-keys':str(min(1000,limit))}
        if token: q['continuation-token']=token
        url=f'https://{bucket}.s3.amazonaws.com/?'+urllib.parse.urlencode(q)
        try:
            with urllib.request.urlopen(url,timeout=30) as r: data=r.read()
        except Exception as e:
            return out,f'ERR {e}'
        root=ET.fromstring(data)
        for e in root.findall('.//s:Contents',NS):
            k=e.findtext('s:Key','',NS)
            if k.endswith('.nc'):
                out.append({'key':k,'size':int(e.findtext('s:Size','0',NS)),'etag':e.findtext('s:ETag','',NS)})
        if root.findtext('s:IsTruncated','false',NS)!='true': break
        token=root.findtext('s:NextContinuationToken','',NS)
        if not token: break
    return out,None

class RangeFile(io.RawIOBase):
    BLOCK=131072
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

def probe(bucket,key,meta_size=None,etag_list=None):
    url=f'https://{bucket}.s3.amazonaws.com/'+urllib.parse.quote(key)
    rec={'bucket':bucket,'key':key,'url':url,'listing_size':meta_size,'listing_etag':etag_list}
    try:
        # HEAD first for size
        req=urllib.request.Request(url,method='HEAD')
        with urllib.request.urlopen(req,timeout=30) as r:
            size=int(r.headers['Content-Length']); rec['head_size']=size; rec['head_etag']=r.headers.get('ETag',''); rec['last_modified']=r.headers.get('Last-Modified','')
        sha=None; fetched=0; reqs=0
        if size<=1_000_000 and BUDGET[0]+size<LIMIT:
            # full download for sha256 (small mesoscale)
            h=hashlib.sha256()
            with urllib.request.urlopen(url,timeout=60) as r:
                data=r.read(); h.update(data); fetched+=len(data); BUDGET[0]+=len(data)
            sha=h.hexdigest(); rec['method']='full_download_small'; rec['sha256']=sha
            f=h5py.File(io.BytesIO(data),'r')
        else:
            rf=RangeFile(url); rec['method']='range_header'; rec['sha256']=None; rec['sha256_note']='not computed: range-header only, full file not downloaded'
            f=h5py.File(rf,'r')
            # fetched updated after close
        try:
            rec['globals']={k:dec(v) for k,v in f.attrs.items()}
            groups=[]; datasets=[]
            def visitor(name,obj):
                if isinstance(obj,h5py.Group):
                    groups.append(name)
                elif isinstance(obj,h5py.Dataset):
                    attrs={k:dec(v) for k,v in obj.attrs.items()}
                    entry={'name':name,'shape':list(obj.shape),'dtype':str(obj.dtype),'attrs':attrs}
                    is_scalarish = obj.size<=1 or re.search(r'(minimum_|maximum_|mean_|standard_deviation_|total_|.*_count$|percent_|number_of)',name)
                    if is_scalarish and obj.size<=8:
                        try:
                            val=obj[()]
                            entry['value']=dec(val) if not hasattr(val,'tolist') or getattr(val,'size',0)<=8 else str(val)[:200]
                            if hasattr(val,'tolist'):
                                try: entry['value']=dec(val)
                                except Exception: pass
                        except Exception as e: entry['value_error']=str(e)[:200]
                    datasets.append(entry)
            f.visititems(visitor)
            rec['groups']=groups; rec['datasets']=datasets
            rec['dataset_names']=[d['name'] for d in datasets]
        finally:
            f.close()
            if rec['method']=='range_header':
                rec['bytes_fetched']=rf.bytes_fetched; rec['range_requests']=rf.requests
            else:
                rec['bytes_fetched']=fetched
        rec['ok']=True
    except Exception as e:
        rec['ok']=False; rec['error']=f'{type(e).__name__}: {e}'[:500]
        if 'BUDGET' in str(e): BUDGET_HIT[0]=True
    return rec

def smallest(bucket,prefix):
    ks,err=list_keys(bucket,prefix,500)
    if not ks: return None,err,ks
    return min(ks,key=lambda x:x['size']),err,ks

def family_of(prefix_code):
    # prefix_code like ABI-L2-FDCM  -> family FDC mode M ; ABI-L1b-RadC -> Rad
    m=re.match(r'ABI-L[12]b?-(.+)$',prefix_code)
    code=m.group(1) if m else prefix_code
    if code and code[-1] in 'CFM' and len(code)>2:
        return code[:-1],code[-1]
    return code,''

def main():
    phase=sys.argv[1] if len(sys.argv)>1 else 'current'
    root=json.loads((BASE/'list_noaa-goes19_root.json').read_text())
    prefixes=[p.strip('/') for p in root['abi_l2_plus']]
    # group
    fams={}
    for p in prefixes:
        fam,mode=family_of(p)
        fams.setdefault(fam,[]).append((mode,p))
    print('FAMILIES',len(fams))
    for fam in sorted(fams): print(fam,fams[fam])
    results={'families':{k:[p for _,p in v] for k,v in fams.items()},'probes':[]}
    # current slot candidates
    current_slots=['2026/353/18/','2026/353/17/','2026/353/19/']
    cur={}
    if phase in ('current','all'):
        for fam, lst in sorted(fams.items()):
            # mode preference M,C,F
            ordered=sorted(lst,key=lambda x:{'M':0,'C':1,'F':2,'':3}[x[0]])
            found=None
            for mode,pref in ordered:
                for slot in current_slots:
                    cand,err,ks=smallest('noaa-goes19',f'{pref}/{slot}')
                    if cand: found=(pref,slot,cand); break
                if found: break
            if not found:
                results['probes'].append({'family':fam,'phase':'current','ok':False,'error':'no file in current slots','prefixes':[p for _,p in lst]})
                print('CURRENT MISS',fam,flush=True); continue
            pref,slot,cand=found
            print(f'CURRENT {fam} {pref} {cand["key"].split("/")[-1]} size={cand["size"]}',flush=True)
            rec=probe('noaa-goes19',cand['key'],cand['size'],cand['etag']); rec['family']=fam; rec['phase']='current'; rec['prefix']=pref; rec['lot']=slot
            results['probes'].append(rec)
            print(' -> ok',rec.get('ok'),'fetched',rec.get('bytes_fetched'),'budget',BUDGET[0], rec.get('error',''),flush=True)
            if BUDGET_HIT[0]: break
        # extras: FDCF, RadC(fulldisk/conus smallest), CMIPF if not rep, GLM
        extras=[]
        # FDCF specifically
        extras.append(('FDC','ABI-L2-FDCF'))
        extras.append(('Rad','ABI-L1b-RadC'))
        extras.append(('Rad','ABI-L1b-RadM'))
        extras.append(('CMIP','ABI-L2-CMIPF'))
        extras.append(('GLM','GLM-L2-LCFA'))
        for fam,pref in extras:
            # avoid duplicate if same key already probed as current for that family with same pref? still probe (mode diff important)
            found=None
            for slot in current_slots:
                cand,err,ks=smallest('noaa-goes19',f'{pref}/{slot}')
                if cand: found=(slot,cand); break
            if not found:
                results['probes'].append({'family':fam,'phase':'current_extra','prefix':pref,'ok':False,'error':'no file in current slots'})
                print('EXTRA MISS',pref,flush=True); continue
            slot,cand=found
            print(f'EXTRA {pref} size={cand["size"]} {cand["key"]}',flush=True)
            rec=probe('noaa-goes19',cand['key'],cand['size'],cand['etag']); rec['family']=fam; rec['phase']='current_extra'; rec['prefix']=pref
            results['probes'].append(rec); print(' ->',rec.get('ok'),rec.get('bytes_fetched'),BUDGET[0],rec.get('error',''),flush=True)
            if BUDGET_HIT[0]: break
        (BASE/'current_probes.json').write_text(json.dumps(results,indent=2,default=str))
        print('WROTE current_probes.json budget',BUDGET[0])
    print('done budget',BUDGET[0])

if __name__=='__main__': main()
