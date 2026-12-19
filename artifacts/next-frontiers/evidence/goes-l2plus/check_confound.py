import json,pathlib
BASE=pathlib.Path(__file__).resolve().parent
d=json.loads((BASE/'do15_probes.json').read_text())
for p in d['probes']:
    if p.get('family') in ('DSI/LAP','TPW/LAP') and p.get('ok'):
        print(p['family'],p['phase'],p['key'].split('/')[-1],'site',p['globals'].get('production_site'))
b=[p for p in d['probes'] if p.get('family')=='DSI/LAP' and p['phase']=='before_DO15'][0]
a=[p for p in d['probes'] if p.get('family')=='DSI/LAP' and p['phase']=='after_DO15'][0]
print('DSI onlyB',sorted(set(b['dataset_names'])-set(a['dataset_names'])))
print('DSI onlyA',sorted(set(a['dataset_names'])-set(b['dataset_names'])))
b=[p for p in d['probes'] if p.get('family')=='TPW/LAP' and p['phase']=='before_DO15'][0]
a=[p for p in d['probes'] if p.get('family')=='TPW/LAP' and p['phase']=='after_DO15'][0]
print('TPW onlyB',sorted(set(b['dataset_names'])-set(a['dataset_names'])))
print('TPW onlyA',sorted(set(a['dataset_names'])-set(b['dataset_names'])))
for p in d['probes']:
    if p.get('ok'):
        print(p['family'],p['phase'],p['globals'].get('production_site'),p['globals'].get('spatial_resolution'),p['key'].split('/')[-1][:60])
