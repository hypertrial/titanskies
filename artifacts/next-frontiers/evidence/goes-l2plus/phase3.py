import sys,json,pathlib
sys.path.insert(0,'/Volumes/Mac SSD/hypertrial/titanskies/artifacts/next-frontiers/evidence/goes-l2plus')
import census as C
BASE=pathlib.Path('/Volumes/Mac SSD/hypertrial/titanskies/artifacts/next-frontiers/evidence/goes-l2plus')
out=[]
def pick(bucket,prefix,substr=None):
    ks,err=C.list_keys(bucket,prefix,500)
    print('LIST',prefix,'n=',len(ks),err)
    if substr: ks=[k for k in ks if substr in k['key']]
    if not ks: return None
    return min(ks,key=lambda x:x['size'])
# Rad same-band C08 before/after
for phase,slot in [('rad_before_C08','2025/141/16/'),('rad_after_C08','2025/141/18/')]:
    cand=pick('noaa-goes19',f'ABI-L1b-RadM/{slot}','M6C08_')
    print(phase,cand)
    if cand:
        r=C.probe('noaa-goes19',cand['key'],cand['size'],cand['etag']); r['phase3']=phase; out.append(r)
        print(' ->',r.get('ok'),r.get('bytes_fetched'),r.get('error',''))
# FSC extra slots 17 and 15 (before/after style)
for phase,slot in [('fsc_15','2025/141/15/'),('fsc_17','2025/141/17/')]:
    cand=pick('noaa-goes19',f'ABI-L2-FSCM/{slot}')
    print(phase,cand)
    if cand:
        r=C.probe('noaa-goes19',cand['key'],cand['size'],cand['etag']); r['phase3']=phase; out.append(r)
        print(' ->',r.get('ok'),r.get('bytes_fetched'))
        if r.get('ok'):
            for ds in r['datasets']:
                if 'snow_fraction' in ds['name'] or 'minimum' in ds['name']: print('   ',ds['name'],ds.get('value'))
# AICE listings only
for slot in ['2025/141/13/','2025/141/14/','2025/141/15/','2025/141/17/','2025/141/19/','2025/140/18/']:
    ks,err=C.list_keys('noaa-goes19',f'ABI-L2-AICEF/{slot}',10)
    out.append({'phase3':'list_AICE','slot':slot,'count_first10':len(ks),'first':ks[0]['key'] if ks else None})
    print('AICE',slot,len(ks))
# RRQPE current listings
for slot in ['2026/353/16/','2026/353/17/','2026/353/18/','2026/353/19/','2026/352/18/','2026/350/12/']:
    ks,err=C.list_keys('noaa-goes19',f'ABI-L2-RRQPEF/{slot}',10)
    out.append({'phase3':'list_RRQPE','slot':slot,'count_first10':len(ks),'first':ks[0]['key'] if ks else None})
    print('RRQPE',slot,len(ks), ks[0]['key'] if ks else '')
    if ks and slot=='2026/353/16/':
        cand=min(ks,key=lambda x:x['size'])
        r=C.probe('noaa-goes19',cand['key'],cand['size'],cand['etag']); r['phase3']='rrqpe_current_353_16'; out.append(r)
        print(' RRQPE current probe ->',r.get('ok'),r.get('bytes_fetched'),r.get('error',''))
(BASE/'phase3_probes.json').write_text(json.dumps(out,indent=2,default=str))
print('phase3 fetched (census counter, this process)',C.BUDGET[0])
