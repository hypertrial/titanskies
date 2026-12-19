#!/usr/bin/env python3
"""Assemble scope summary: monthly table, boundary quartets (local + S3), discriminator verdicts."""
import json, collections, csv, hashlib, os
BASE='artifacts/rrqpe-moments-impact/evidence/scope'
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for c in iter(lambda:f.read(1<<20),b''): h.update(c)
    return h.hexdigest()
local=json.load(open(f'{BASE}/local_classification.json'))
monthly=[]
bymonth=collections.defaultdict(collections.Counter)
for r in local: bymonth[r['scan_start'][:7]][r['classification']]+=1
for m in sorted(bymonth):
    c=bymonth[m]; monthly.append({'month':m,'matches-positive':c.get('matches-positive',0),'matches-all':c.get('matches-all',0),
        'matches-neither':c.get('matches-neither',0),'indeterminate':c.get('indeterminate',0),'total':sum(c.values())})
with open(f'{BASE}/monthly_classification.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(monthly[0].keys())); w.writeheader(); w.writerows(monthly)
def quartet(rows, label, pathfn):
    pos=sorted([r for r in rows if r['classification']=='matches-positive'], key=lambda x:x['scan_start'])
    allr=sorted([r for r in rows if r['classification']=='matches-all'], key=lambda x:x['scan_start'])
    def slim(r):
        return {'file':r['file'],'scan_start':r['scan_start'],'creation_filename':r.get('creation'),'date_created':r.get('date_created'),
                'classification':r['classification'],'mean_class':r['mean_class'],'std_class':r['std_class'],
                'spatial_resolution':r.get('spatial_resolution'),'s3_key':r.get('s3_key'),'s3_etag':r.get('s3_etag'),
                'sha256': r.get('sha256') or sha(pathfn(r))}
    return {'label':label,'first_positive':slim(pos[0]),'last_positive':slim(pos[-1]),
            'first_all':slim(allr[0]),'last_all':slim(allr[-1])}
q_local=quartet(local,'local_cache_672', lambda r: r['path'])
g19=json.load(open(f'{BASE}/samples_g19_stageA.json'))
q_s3=quartet(g19,'G19_S3_boundary_samples_26', lambda r: r['path'])
g18=json.load(open(f'{BASE}/samples_g18.json')); g16=json.load(open(f'{BASE}/samples_g16.json'))
scores=json.load(open(f'{BASE}/discriminator_field_scores.json'))
# spatial concordance across all classified sets (by mean for G16-neither)
def concordance(rows):
    n=0; ok=0; disc=[]
    for r in rows:
        pred='positive' if r.get('spatial_resolution')=='2km at nadir' else ('all' if r.get('spatial_resolution')=='2.0km at nadir' else 'other')
        actual='positive' if r['mean_class']=='positive' else ('all' if r['mean_class']=='all' else 'other')
        n+=1
        if pred==actual and actual!='other': ok+=1
        else: disc.append(r['file'])
    return {'n':n,'concordant_by_mean':ok,'discordant':disc}
summary={
 'tolerances':'mean: |stored-computed| <= scale_factor + float32_ulp(stored); std: (stored-/+tol)^2 interval contains population (and separately sample) variance (checker.py). Combined matches-* requires mean and std(either pop/sample) both match same subset; both-match -> indeterminate; empty/missing -> indeterminate.',
 'local_monthly':monthly,
 'local_totals':dict(collections.Counter(r['classification'] for r in local)),
 'local_mean_class':dict(collections.Counter(r['mean_class'] for r in local)),
 'local_stdpop_class':dict(collections.Counter(r['stdpop_class'] for r in local)),
 'local_min_class_by_era':{era:dict(collections.Counter(r['min_class'] for r in local if r['classification']==era)) for era in ['matches-positive','matches-all']},
 'quartets':[q_local,q_s3],
 'G19_S3_samples_sorted':[{'scan_start':r['scan_start'],'classification':r['classification'],'spatial_resolution':r.get('spatial_resolution'),'file':r['file']} for r in sorted(g19,key=lambda x:x['scan_start'])],
 'G18_samples':[{'scan_start':r['scan_start'],'classification':r['classification'],'mean_class':r['mean_class'],'spatial_resolution':r.get('spatial_resolution'),'s3_key':r.get('s3_key')} for r in sorted(g18,key=lambda x:x['scan_start'])],
 'G16_samples':[{'scan_start':r['scan_start'],'classification':r['classification'],'mean_class':r['mean_class'],'std_class':r['std_class'],'stored_std':r['stored_std'],'computed_stdpop_pos':r['computed_stdpop_pos'],'spatial_resolution':r.get('spatial_resolution'),'s3_key':r.get('s3_key')} for r in sorted(g16,key=lambda x:x['scan_start'])],
 'discriminator':{
   'fields_checked_local':len(scores),
   'perfect_constant_in_era_disjoint':[r for r in scores if r['disjoint'] and r['constant_in_old'] and r['constant_in_new']],
   'purity_ge_099_low_distinct':[r for r in scores if r['majority_purity']>=0.99 and r['n_distinct']<=30],
   'next_best_low_distinct':[r for r in scores if r['n_distinct']<=20 and r['majority_purity']<0.99][:12],
   'spatial_concordance_G19S3':concordance(g19),'spatial_concordance_G18':concordance(g18),'spatial_concordance_G16_by_mean':concordance(g16),
   'DQF_percent_bad_novel_values_in_S3_samples':sorted({r.get('DQF_percent_bad') for r in g19+g18+g16}),
 },
 'hour17_2025-05-21_G19_listing': json.load(open(f'{BASE}/scope_census.json')).get('G19_2025-141-17_keys'),
 'census': {k:{kk:v[kk] for kk in ['n_nc','products','modes','sats']} for k,v in json.load(open(f'{BASE}/scope_census.json')).items() if isinstance(v,dict) and 'n_nc' in v},
}
json.dump(summary, open(f'{BASE}/summary_scope.json','w'), indent=1)
print(json.dumps(summary['quartets'],indent=1))
print('local totals', summary['local_totals'])
for m in monthly: print(m)
