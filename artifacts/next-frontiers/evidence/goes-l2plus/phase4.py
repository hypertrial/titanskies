import sys,json,pathlib
sys.path.insert(0,'/Volumes/Mac SSD/hypertrial/titanskies/artifacts/next-frontiers/evidence/goes-l2plus')
import census as C
C.RangeFile.BLOCK=32768
BASE=pathlib.Path('/Volumes/Mac SSD/hypertrial/titanskies/artifacts/next-frontiers/evidence/goes-l2plus')
out=[]
def probe_pick(label,bucket,prefix):
    ks,err=C.list_keys(bucket,prefix,500)
    print('LIST',prefix,len(ks))
    if not ks: out.append({'phase4':label,'ok':False,'error':'no keys'}); return
    cand=min(ks,key=lambda x:x['size']); print(label,cand)
    r=C.probe(bucket,cand['key'],cand['size'],cand['etag']); r['phase4']=label; out.append(r)
    print(' ->',r.get('ok'),r.get('bytes_fetched'),r.get('error',''))
    if r.get('ok'):
        print('  sr',r['globals'].get('spatial_resolution'))
        for ds in r['datasets']:
            if any(s in ds['name'] for s in ('snow_fraction','minimum_','maximum_','mean_snow')) and 'value' in ds: print('  ',ds['name'],ds['value'])
probe_pick('fscc_before_16','noaa-goes19','ABI-L2-FSCC/2025/141/16/')
probe_pick('fscc_after_18','noaa-goes19','ABI-L2-FSCC/2025/141/18/')
probe_pick('aice_before_15','noaa-goes19','ABI-L2-AICEF/2025/141/15/')
for slot in ['2026/160/12/','2026/100/12/','2026/050/12/','2025/353/12/']:
    ks,err=C.list_keys('noaa-goes19',f'ABI-L2-RRQPEF/{slot}',5)
    out.append({'phase4':'list_RRQPE','slot':slot,'n':len(ks),'first':ks[0]['key'] if ks else None})
    print('RRQPE list',slot,len(ks))
(BASE/'phase4_probes.json').write_text(json.dumps(out,indent=2,default=str))
print('phase4 fetched',C.BUDGET[0])
