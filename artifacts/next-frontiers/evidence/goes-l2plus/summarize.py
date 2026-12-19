import json,pathlib,re
BASE=pathlib.Path(__file__).resolve().parent
d=json.loads((BASE/'current_probes.json').read_text())
rows=[]
for p in d['probes']:
    if not p.get('ok'):
        rows.append([p.get('family'),p.get('prefix'),'MISS','',p.get('error','')]); continue
    g=p.get('globals',{})
    scal=[]
    for ds in p.get('datasets',[]):
        name=ds['name'].split('/')[-1]
        if re.search(r'(minimum_|^min_|maximum_|^max_|mean_|std_dev_|standard_deviation_|number_of_|number_|total_|percent_(?!uncorrectable)|outlier|valid_pixel|cloud_pixels|.*_pixel_count|.*_count$|lat_band_(min|max|mean|std|percent)|granule_)',name) and name not in ('number_of_LZA_bounds','number_of_SZA_bounds','number_of_image_bounds','number_of_time_bounds','number_of_latitude_band_bounds','number_of_sunglint_angle_bounds'):
            v=ds.get('value','<array/notread>')
            scal.append(f"{name}={v}{ds['shape'] if ds['shape'] not in ([],) else ''}")
    pct=[]
    for ds in p.get('datasets',[]):
        for ak,av in ds.get('attrs',{}).items():
            if ak.startswith('percent_'):
                pct.append(f"{ds['name']}.{ak}={av}")
    cont={}
    for ds in p.get('datasets',[]):
        if 'product_version_container' in ds['name']:
            cont['prodver']=ds['attrs'].get('product_version'); cont['algver']=ds['attrs'].get('algorithm_version')
        if 'dynamic' in ds['name']:
            cont['dyn_keys']=len(ds['attrs'])
    rows.append([p['family'],p.get('prefix'),g.get('spatial_resolution'),f"size={p.get('head_size')} fetched={p.get('bytes_fetched')} sha={str(p.get('sha256'))[:10]} ver={cont.get('prodver')} alg={str(cont.get('algver')).split('ALG-')[-1] if cont.get('algver') else ''} dynkeys={cont.get('dyn_keys')}", ' | '.join(scal)])
    rows.append(['','PCT_ATTRS('+str(len(pct))+')','', '', ' | '.join(pct[:40])])
    rows.append(['','PIXVARS','', '', ', '.join([ds['name'] for ds in p.get('datasets',[]) if len(ds['shape'])>=2])])
for r in rows: print('\t'.join(str(x) for x in r))
