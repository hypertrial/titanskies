import json,pathlib,re
BASE=pathlib.Path(__file__).resolve().parent
d=json.loads((BASE/'do15_probes.json').read_text())
by={}
for p in d['probes']: by.setdefault((p['family'],p.get('prefix')),{})[p['phase']]=p
def cont(p):
    prod=parm=None; dyn={}; 
    for ds in p.get('datasets',[]):
        n=ds['name'].split('/')[-1]
        if n=='algorithm_product_version_container': prod=(ds['attrs'].get('algorithm_version'),ds['attrs'].get('product_version'))
        if n=='processing_parm_version_container': parm=list(ds['attrs'].values())[1] if len(ds['attrs'])>1 else ds['attrs']
        if n=='algorithm_dynamic_input_data_container': dyn=ds['attrs']
    return prod,parm,dyn
def scal(p):
    o={}
    for ds in p.get('datasets',[]):
        n=ds['name'].split('/')[-1]
        if ds.get('shape') in ([],[1],[2],[3],[4],[7],[18]) and ('value' in ds):
            o[ds['name']]=ds['value']
    return o
for (fam,pref),ph in by.items():
    b=ph.get('before_DO15'); a=ph.get('after_DO15')
    print(f"\n== {fam} {pref}")
    if not b or not b.get('ok'): print('  BEFORE MISSING', b.get('error') if b else '')
    if not a or not a.get('ok'): print('  AFTER MISSING', a.get('error') if a else '')
    if not (b and b.get('ok') and a and a.get('ok')): continue
    pb,parm_b,dynb=cont(b); pa,parm_a,dyna=cont(a)
    print(f"  sr: {b['globals'].get('spatial_resolution')!r} -> {a['globals'].get('spatial_resolution')!r}")
    print(f"  prodver: {pb} -> {pa}  parm_same={parm_b==parm_a}")
    print(f"  dynkeys {len(dynb)}->{len(dyna)} nulls {sum(1 for v in dynb.values() if v=='null')}->{sum(1 for v in dyna.values() if v=='null')} keys_same={set(dynb)==set(dyna)}")
    if set(dynb)!=set(dyna): print(f"   dynkey onlyB={sorted(set(dynb)-set(dyna))} onlyA={sorted(set(dyna)-set(dynb))}")
    print(f"  datasets_same={b['dataset_names']==a['dataset_names']}")
    sb,sa=scal(b),scal(a)
    mins=[k for k in sb if 'minimum' in k or k.split('/')[-1].startswith('min_')]
    for k in sorted(mins):
        print(f"  MIN {k}: {sb.get(k)} -> {sa.get(k)}")
    # zero / sentinel anomalies after
    for k,v in sa.items():
        kn=k.split('/')[-1]
        if isinstance(v,(int,float)) and v==0.0 and ('minimum' in kn or kn.startswith('min_')):
            print(f"  ** AFTER_MIN_ZERO {k} (before={sb.get(k)})")
        if v==-999.0 or v==1000000000.0:
            print(f"  ** AFTER_SENTINEL {k}={v} (before={sb.get(k)})")
    # total_volume-like
    for k in sb:
        if 'total_rain_volume' in k or 'volume' in k:
            print(f"  VOL {k}: {sb.get(k)} -> {sa.get(k)}")
    # FDC/RRQPE counts
    for k in sorted(sb):
        if re.search(r'total_number|total_pixels|number_of_pixels_with',k):
            print(f"  CNT {k}: {sb.get(k)} -> {sa.get(k)}")
