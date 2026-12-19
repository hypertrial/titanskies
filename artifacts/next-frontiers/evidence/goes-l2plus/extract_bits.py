import json,pathlib
BASE=pathlib.Path(__file__).resolve().parent
cur=json.loads((BASE/'current_probes.json').read_text())
for p in cur['probes']:
    if p.get('ok'): print(p['family'],'|',p['globals'].get('title'),'| site',p['globals'].get('production_site'),'| atm',p['globals'].get('_NCProperties'))
print('--- AICE after')
d=json.loads((BASE/'do15_probes.json').read_text())
for p in d['probes']:
    if p.get('family')=='AICE' and p.get('ok'):
        print(p['phase'],p['key'])
        for ds in p['datasets']:
            if any(s in ds['name'] for s in ('minimum_ice','mean_ice','maximum_ice','number_of_ice')): print(' ',ds['name'],ds.get('value'))
    if p.get('family')=='FSC' and p.get('ok'):
        pass
# totals
tot=0; n=0
for p in cur['probes']:
    if p.get('ok'): tot+=p.get('bytes_fetched') or 0; n+=1
print('current probes',n,'fetched',tot)
tot2=sum(p.get('bytes_fetched') or 0 for p in d['probes'] if p.get('ok'))
print('do15 probes fetched (excl listings counted in its counter)',tot2)
