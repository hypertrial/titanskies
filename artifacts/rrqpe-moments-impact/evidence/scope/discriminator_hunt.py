#!/usr/bin/env python3
"""Extract EVERY global/var attribute, dtype/shape, scalar-var value for local files;
score each candidate field vs era label (matches-positive=old, matches-all=new) from classify output.
A true discriminator: value set disjoint across eras AND (ideally) constant/finite-support within eras.
Uniquely-valued continuous fields trivially 'separate' by memorisation -- flagged via distinct-count."""
import json, os, glob, collections, re, math
import netCDF4, numpy as np
from datetime import datetime

BASE='artifacts/rrqpe-moments-impact/evidence/scope'
cls={r['file']:r for r in json.load(open(f'{BASE}/local_classification.json'))}
files=sorted(glob.glob('.cache/rrqpe-audit/files/*.nc'))
def s(v):
    if isinstance(v,(np.integer,)): return int(v)
    if isinstance(v,(np.floating,)): return float(v)
    if isinstance(v,np.ndarray): return [s(x) for x in v.tolist()]
    return v
rows=[]
for i,p in enumerate(files):
    fn=os.path.basename(p); era=cls[fn]['classification']
    rec={'file':fn,'era':era,'scan_start':cls[fn]['scan_start'],'size':os.path.getsize(p),
         'creation_scan_delta_s': None,'date_created':cls[fn].get('date_created')}
    # derived creation delta
    try:
        a=datetime.fromisoformat(cls[fn]['scan_start'].replace('Z','+00:00')); b=datetime.fromisoformat(cls[fn]['creation'].replace('Z','+00:00'))
        rec['creation_scan_delta_s']=(b-a).total_seconds()
    except Exception: pass
    with netCDF4.Dataset(p) as ds:
        rec['globals']={k:s(ds.getncattr(k)) for k in ds.ncattrs()}
        rec['variables']={}
        for vn,v in ds.variables.items():
            attrs={k:s(v.getncattr(k)) for k in v.ncattrs()}
            entry={'dtype':str(v.dtype),'shape':list(v.shape),'attrs':attrs}
            if v.size==1:
                try:
                    vv=v; vv.set_auto_maskandscale(False); entry['value']=s(np.asarray(vv[...]).reshape(-1)[0])
                except Exception as e: entry['value']=f'ERR {e}'
            rec['variables'][vn]=entry
        rec['var_names']=sorted(ds.variables.keys())
        rec['dim_names']={d:len(ds.dimensions[d]) for d in ds.dimensions}
    rows.append(rec)
    if (i+1)%200==0: print(i+1, flush=True)
json.dump(rows, open(f'{BASE}/discriminator_metadata.json','w'), indent=1, default=str)
print('metadata rows', len(rows))

# Build candidate fields: flatten paths
def flatten(rec):
    out={}
    for k,v in rec['globals'].items(): out[f'global.{k}']=json.dumps(v,sort_keys=True,default=str)
    for vn,ve in rec['variables'].items():
        out[f'var.{vn}.dtype']=ve['dtype']; out[f'var.{vn}.shape']=json.dumps(ve['shape'])
        for ak,av in ve['attrs'].items(): out[f'var.{vn}.attr.{ak}']=json.dumps(av,sort_keys=True,default=str)
        if 'value' in ve: out[f'var.{vn}.value']=json.dumps(ve['value'],sort_keys=True,default=str)
    out['var_names']=json.dumps(rec['var_names']); out['dim_names']=json.dumps(rec['dim_names'],sort_keys=True)
    out['size']=rec['size']; out['creation_scan_delta_s']=rec['creation_scan_delta_s']
    dc=rec.get('date_created') or ''
    out['date_created.frac_digits']=len(dc.split('.')[1].strip('Z')) if '.' in dc else 0
    out['date_created.length']=len(dc)
    out['file.mode_sat']=f"{cls[rec['file']]['mode']}_{cls[rec['file']]['sat']}"
    return out

flat=[flatten(r) for r in rows]
eras=[r['era'] for r in rows]
fields=sorted({k for f in flat for k in f})
results=[]
for fld in fields:
    vals=[f.get(fld,'<ABSENT>') for f in flat]
    # value -> era counts
    byv=collections.defaultdict(collections.Counter)
    for v,e in zip(vals,eras): byv[v][e]+=1
    correct=sum(max(c.values()) for c in byv.values()); purity=correct/len(rows)
    old_vals={v for v,e in zip(vals,eras) if e=='matches-positive'}
    new_vals={v for v,e in zip(vals,eras) if e=='matches-all'}
    disjoint = old_vals.isdisjoint(new_vals)
    results.append({'field':fld,'n_distinct':len(byv),'n_old_distinct':len(old_vals),'n_new_distinct':len(new_vals),
                    'disjoint':disjoint,'majority_purity':round(purity,4),
                    'old_values_sample':sorted(old_vals, key=str)[:6],'new_values_sample':sorted(new_vals, key=str)[:6],
                    'constant_in_old':len(old_vals)==1,'constant_in_new':len(new_vals)==1})
results.sort(key=lambda r:(-r['majority_purity'], r['n_distinct']))
json.dump(results, open(f'{BASE}/discriminator_field_scores.json','w'), indent=1, default=str)
import csv
with open(f'{BASE}/discriminator_field_scores.csv','w',newline='') as fh:
    w=csv.DictWriter(fh, fieldnames=list(results[0].keys())); w.writeheader(); w.writerows(results)
perfect=[r for r in results if r['disjoint'] and r['constant_in_old'] and r['constant_in_new']]
print('fields checked:',len(results))
print('PERFECT (constant-in-era & disjoint):', perfect)
near=[r for r in results if r['majority_purity']>=0.99]
print('purity>=0.99 fields:', len(near))
for r in near[:40]: print(r['field'], r['majority_purity'], 'distinct',r['n_distinct'],'old',r['n_old_distinct'],'new',r['n_new_distinct'],'disjoint',r['disjoint'],'constOld',r['constant_in_old'],'constNew',r['constant_in_new'])
print('--- top by purity among low-distinct (<=20) ---')
for r in [x for x in results if x['n_distinct']<=20][:25]: print(r['field'], r['majority_purity'], r['n_distinct'], r['old_values_sample'], r['new_values_sample'])
# explicit version-ish fields
print('--- version/container/date fields ---')
for r in results:
    if any(k in r['field'] for k in ['version','container','date_','dataset_name','orbital','timeline','production','accounted','cell_methods','valid_range','_FillValue','scale_factor']):
        print(r['field'], 'pur',r['majority_purity'],'dist',r['n_distinct'],'old',r['n_old_distinct'],'new',r['n_new_distinct'],'disj',r['disjoint'])
