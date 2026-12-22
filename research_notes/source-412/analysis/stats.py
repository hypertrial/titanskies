"""Reproduce the station-day contrasts. Run from the audit root."""
import csv, datetime as dt, collections as co
import numpy as np
from pathlib import Path
if not __debug__:raise RuntimeError('Run without optimization')
out=Path('analysis')
def read(name):
 with (out/name).open() as f:yield from csv.DictReader(f)
def save(file,cols,rows):
 with (out/file).open('w',newline='') as f:
  w=csv.writer(f);w.writerow(cols.split());w.writerows(rows)
def days():
 for a in read('extended.csv'):
  b={k:int(a[k]) if a[k] else None for k in ['pub10','ref_all','at23','at00','next00','nflags','template_count','flagged','nr','same_id','nfm12','traces']}
  yield {**a,**b,'date':dt.date.fromisoformat(a['dy'])}
data=list(days())
primary=[a for a in data if a['complete']=='true']
assert len(primary)==len(set((a['station'],a['dy']) for a in primary))==21629
assert all(a['same_id']==1 and not a['nfm12'] and a['reproduced']=='true' and a['from24']=='true' for a in primary)
def signs(ds,k=50,ref='ref_all'):
 return np.array([(int(a['pub10']>=10*k),int(a[ref]>=10*k)) for a in ds],dtype=np.int64)
def rate(z):return round(float(z)*1000,6)
def metric(tag,ds,k=50,ref='ref_all'):
 assert ds
 x,y=signs(ds,k,ref).T
 diff=x-y
 def avg(key):
  v=co.defaultdict(list)
  for a,d in zip(ds,diff):v[a[key]].append(d)
  return len(v),rate(np.mean([np.mean(vals) for vals in v.values()]))
 ns,ews=avg('station');nc,ewc=avg('cc')
 return [tag,k,len(ds),ns,nc,x.sum(),y.sum(),(diff==1).sum(),(diff==-1).sum(),(x*y).sum(),((x+y)==0).sum(),rate(diff.mean()),ews,ewc]
cohorts={'primary':primary,'no_codes':[a for a in primary if not a['nflags']], 'trailing_agrees_no_codes':[a for a in primary if a['at23']==a['ref_all'] and not a['nflags']], 'no_prior_screen':[a for a in primary if a['original']=='false'],'no_primary_signature':[a for a in primary if a['hit']=='false'],'archival_signature':[a for a in primary if a['hit']=='true'],'all_ref_complete_unambiguous':[a for a in data if a['same_id']==1 and not a['nfm12']],'unequal_coverage_only':[a for a in data if a['same_id']==1 and not a['nfm12'] and a['complete']=='false']}
meta='group mm n stations codes published reference published_only reference_only both neither net_per_1000 equal_station equal_prefix'
save('thresholds.csv',meta,[metric(t,d,k) for t,d in cohorts.items() for k in (1,10,25,50,100,200,500)])
shift=[dict(a,shift=a['ref_all']-a['at00']+a['next00']) for a in primary if a['next00'] is not None]
save('windows.csv',meta,[metric('00-23',shift),metric('01-24',shift,50,'shift'),metric('trailing-23',[a for a in primary if a['at23'] is not None],50,'at23')])
def strata(f):
 g=co.defaultdict(list)
 for a in primary:g[f(a)].append(a)
 return [metric(k,v) for k,v in sorted(g.items())]
save('strata.csv',meta,strata(lambda a:'code-'+a['cc'])+strata(lambda a:a['dy'][:7])+strata(lambda a:'template-'+('all' if a['template_count']==24 else 'some' if a['template_count'] else 'none'))+strata(lambda a:'origin-'+a['origin']))
save('omit.csv',meta,[metric(c,[a for a in primary if a['cc']!=c]) for c in sorted(set(a['cc'] for a in primary))])
def ci(tag,ds):
 # Each replicate samples C whole prefixes, then moving blocks of calendar
 # days shared by all prefixes. Circular wrap with truncation to D days.
 start=dt.date(2026,3,30)
 D=(dt.date(2026,12,16)-start).days+1
 ix={c:i for i,c in enumerate(sorted(set(a['cc'] for a in ds)))}
 C=len(ix)
 n=np.zeros((C,D),dtype=np.int64);v=n.copy()
 for a in ds:
  key=ix[a['cc']],(a['date']-start).days
  n[key]+=1;v[key]+=int(a['pub10']>=500)-int(a['ref_all']>=500)
 for length in (3,7,14):
  rng=np.random.default_rng(41220261221)
  geo=rng.multinomial(C,[1/C]*C,size=2000)
  first=rng.integers(D,size=(2000,(D+length-1)//length))
  ids=((first[:,:,None]+np.arange(length))%D).reshape(2000,-1)[:,:D]
  counts=np.zeros((2000,D),dtype=np.int64)
  np.add.at(counts,(np.arange(2000)[:,None],ids),1)
  denom=((geo@n)*counts).sum(axis=1)
  net=((geo@v)*counts).sum(axis=1)
  ok=denom>0
  z=1000*net[ok]/denom[ok]
  yield [tag,length,D,C,len(z),rate(v.sum()/n.sum()),*np.round(np.percentile(z,[2.5,50,97.5]),6)]
save('blocks.csv','group days_per_block calendar_days codes valid point p025 p500 p975',[r for t in ['primary','no_codes','trailing_agrees_no_codes','all_ref_complete_unambiguous'] for r in ci(t,cohorts[t])])
coverage=list(read('coverage.csv'))
n,m,pos,neg=[sum(int(r[k] or 0) for r in coverage) for k in ('n','eligible','no_positive','no_negative')]
delta=int((signs(primary)[:,0]-signs(primary)[:,1]).sum())
assert m==len(primary) and pos+neg==n-m and delta==280
save('bounds.csv','all_days paired unknown unknown_pub_low unknown_pub_high worst best unrestricted_worst unrestricted_best',[[n,m,n-m,pos,neg,rate((delta-pos)/n),rate((delta+neg)/n),rate((delta-(n-m))/n),rate((delta+n-m)/n)]])
print('PASS',len(data),'broader pairs before identity and FM12 filters;',len(primary),'complete, net count',delta)
