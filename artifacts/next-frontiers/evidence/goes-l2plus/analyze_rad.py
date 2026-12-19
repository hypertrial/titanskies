import json,pathlib
BASE=pathlib.Path(__file__).resolve().parent
d=json.loads((BASE/'phase3_probes.json').read_text())
for p in d:
    if p.get('phase3','').startswith('rad'):
        print('\n',p['phase3'],p['key'].split('/')[-1],'sr',p['globals'].get('spatial_resolution'),'site',p['globals'].get('production_site'),'sha',str(p.get('sha256'))[:12])
        for ds in p['datasets']:
            n=ds['name']
            if any(s in n for s in ('focal','planck','radiance','valid_pixel','missing_pixel','saturated','kappa','esun')):
                print(' ',n,ds.get('value'),ds['shape'])
