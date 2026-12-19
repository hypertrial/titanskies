import json,pathlib,re
BASE=pathlib.Path(__file__).resolve().parent
d=json.loads((BASE/'do15_probes.json').read_text())
by={}
for p in d['probes']:
    by.setdefault((p['family'],p.get('prefix')),{})[p['phase']]=p
SCAL=re.compile(r'(minimum_|^min_|maximum_|^max_|mean_|std_dev_|standard_deviation_|number_of_|number_|total_|percent_|outlier|valid_pixel|cloud_pixels|.*_count|retri|_pixels$|lat_band_)')
lines=[]
for (fam,pref),ph in by.items():
    b=ph.get('before_DO15'); a=ph.get('after_DO15')
    lines.append(f"\n== {fam} {pref}")
    if not b or not b.get('ok'): lines.append(f" BEFORE missing/err: {b.get('error') if b else 'none'}")
    if not a or not a.get('ok'): lines.append(f" AFTER missing/err: {a.get('error') if a else 'none'}")
    if not (b and b.get('ok') and a and a.get('ok')): continue
    lines.append(f" BEFORE {b['key'].split('/')[-1]} sr={b['globals'].get('spatial_resolution')!r} site={b['globals'].get('production_site')} env={b['globals'].get('production_environment')}")
    lines.append(f" AFTER  {a['key'].split('/')[-1]} sr={a['globals'].get('spatial_resolution')!r} site={a['globals'].get('production_site')} env={a['globals'].get('production_environment')}")
    def cont(p):
        o={}
        for ds in p['datasets']:
            n=ds['name'].split('/')[-1]
            if 'container' in n: o[n]={k:v for k,v in ds['attrs'].items() if k!='long_name'}
            if n=='algorithm_disabled_due_to_mitigation': o[n]=ds.get('value')
        return o
    cb,ca=cont(b),cont(a)
    lines.append(f" CONT_B {cb}")
    lines.append(f" CONT_A {ca}")
    def scalars(p):
        o={}
        for ds in p['datasets']:
            n=ds['name'].split('/')[-1]
            if SCAL.search(n) and not n.startswith('number_of_') or n in ('cloud_pixels',):
                if 'bounds' in n: continue
                o[ds['name']]=ds.get('value','<notread>')
        return o
    sb,sa=scalars(b),scalars(a)
    keys=sorted(set(sb)|set(sa))
    for k in keys:
        if sb.get(k)!=sa.get(k):
            lines.append(f"  SCALDIFF {k}: {sb.get(k)} -> {sa.get(k)}")
        else:
            # flag zero minima
            if ('minimum' in k or k.startswith('min_')) and sa.get(k)==0.0:
                lines.append(f"  SCALZERO both {k}={sa.get(k)}")
    # percent attrs diff summary count
    def pct(p):
        o={}
        for ds in p['datasets']:
            for ak,av in ds['attrs'].items():
                if ak.startswith('percent_'): o[f"{ds['name']}.{ak}"]=av
        return o
    pb,pa=pct(b),pct(a)
    if set(pb)!=set(pa): lines.append(f"  PCTATTR KEYS diff onlyB={sorted(set(pb)-set(pa))[:5]} onlyA={sorted(set(pa)-set(pb))[:5]}")
    # dataset name diffs
    if b['dataset_names']!=a['dataset_names']:
        lines.append(f"  DATASETNAMES onlyB={sorted(set(b['dataset_names'])-set(a['dataset_names']))} onlyA={sorted(set(a['dataset_names'])-set(b['dataset_names']))}")
    else:
        lines.append("  DATASETNAMES identical")
    # also print min scalars both
    mins={k:sa.get(k) for k in keys if 'minimum' in k or k.startswith('min_')}
    if mins: lines.append(f"  AFTER_MINIMA {mins}")
print('\n'.join(lines))
(BASE/'do15_diff.txt').write_text('\n'.join(lines))
