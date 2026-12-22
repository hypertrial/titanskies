"""Non-self cyclic shifts inside the same source bulletin. Diagnostic only."""
import gzip,csv,itertools,collections as co,math
from fractions import Fraction
if not __debug__:raise RuntimeError('Run without optimization')
def match(a,b):
 if not b['candidate'] or b['site']==a['sid'] or not b['site'] or not b['width_hr']:return False
 h=int(b['width_hr'])
 return a['rain']==b['candidate'] and (1<=h<=24 if a['rule']=='w2' else h in (1,3,6,12,24))
def key(a):return tuple(a[k] for k in ('rule','arch','org','bu','seq','utc'))
totals=co.defaultdict(co.Counter);counts=co.defaultdict(lambda:Fraction(0)); seen=set()
with gzip.open('controls/rotations.csv.gz','rt') as f:
 for k,g in itertools.groupby(csv.DictReader(f),key):
  assert k not in seen;seen.add(k)
  group=list(g);n=len(group);rule=k[0];c=totals[rule]
  assert len({int(a['idx']) for a in group})==n
  pos=sum(match(a,a) for a in group)
  c['eligible']+=n;c['positive']+=pos
  if n<2:continue
  c['groups']+=1;c['comparable']+=n;c['actual']+=pos
  c['left']+=sum(match(a,group[i-1]) for i,a in enumerate(group))
  c['right']+=sum(match(a,group[(i+1)%n]) for i,a in enumerate(group))
  counts[rule]+=Fraction(sum(match(a,b) for a in group for b in group)-pos,n-1)
with open('controls/rotated.csv','w') as f:
 w=csv.writer(f);w.writerow('rule eligible positive groups comparable actual left right mean_nonzero_offset'.split())
 for rule,c in totals.items():
  w.writerow([rule,*[c[k] for k in 'eligible positive groups comparable actual left right'.split()],float(counts[rule])])
  print(rule,c,float(counts[rule]))
assert totals['w5']['positive']==39798 and totals['w2']['positive']==125496
for tests in [1,2,50]:
 n=math.ceil(math.log(.05/tests)/math.log(.999));upper=1-(.05/tests)**(1/n)
 assert upper<.001 and 1-(.05/tests)**(1/(n-1))>=.001
 print('Independent zero-error negatives required per claim',tests,n,upper)
