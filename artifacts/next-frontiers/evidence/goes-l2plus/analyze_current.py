import json,pathlib,re
BASE=pathlib.Path(__file__).resolve().parent
d=json.loads((BASE/'current_probes.json').read_text())
for p in d['probes']:
    if not p.get('ok'):
        print(f"{p.get('family')} {p.get('prefix')} MISS {p.get('error')}"); continue
    g=p.get('globals',{})
    scalars=[]; pct=[]
    for ds in p.get('datasets',[]):
        name=ds['name'].split('/')[-1]
        shape=ds['shape']
        if (not shape or shape==[1]) and name not in ('t','x','y','algorithm_product_version_container','processing_parm_version_container','algorithm_dynamic_input_data_container') and not name.startswith('goes_'):
            scalars.append((ds['name'],ds.get('value'),shape))
        elif re.search(r'minimum_|maximum_|mean_|standard_deviation_|total_.*|_count$',name):
            scalars.append((ds['name'],'<non-scalar?>',shape))
        for ak in ds.get('attrs',{}):
            if ak.startswith('percent_') or 'percent' in ak.lower():
                pct.append(f"{ds['name']}.{ak}={ds['attrs'][ak]}")
    cont={ds['name'].split('/')[-1]:ds['attrs'] for ds in p.get('datasets',[]) if 'container' in ds['name']}
    print(f"\n== {p['family']} {p.get('phase')} {p.get('prefix')} keys={p['key'].split('/')[-1]} size={p.get('head_size')} fetched={p.get('bytes_fetched')} sha={str(p.get('sha256'))[:12]} sr={g.get('spatial_resolution')} title={g.get('title')}")
    print(' DATASETS:',p.get('dataset_names'))
    print(' SCALARS:',scalars)
    print(' PCT_ATTRS:',pct)
    print(' CONTAINERS:',{k:{kk:vv for kk,vv in v.items() if kk in ('product_version','algorithm_version','L2_processing_parm_version','L1b_processing_parm_version')} for k,v in cont.items()})
    # other attrs interesting on pixel vars
    for ds in p.get('datasets',[]):
        an=list(ds.get('attrs',{}).keys())
        inter=[a for a in an if any(s in a for s in ('percent','valid','fill') )]
        if inter: print('  varattrs',ds['name'],{k:ds['attrs'][k] for k in inter})
