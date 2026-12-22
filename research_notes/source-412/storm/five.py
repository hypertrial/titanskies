"""Norfolk positive control. Compare every consecutive five minutes under both adjacent label conventions."""
import datetime as dt,csv,collections
from pathlib import Path
from decimal import Decimal as D, ROUND_HALF_UP
here=Path(__file__).parent
if not __debug__:raise RuntimeError('Run without optimization')
day=dt.datetime(2026,11,6)
one=dt.timedelta(minutes=1)
tips=collections.defaultdict(set)
for row in (here/'korf-202611-pg2.dat').read_text().splitlines():
 if not row.startswith('13737KORF'):continue
 t=dt.datetime.strptime(row[13:25],'%Y%m%d%H%M')+dt.timedelta(hours=5)
 if day-10*one<=t<=day+dt.timedelta(days=1,minutes=10) and row[43:49].strip():
  assert row[25:29]==t.strftime('%H%M')
  tips[t].add(D(row[43:49].strip()))
def total(t,j):
 span=[tips[t+i*one] for i in range(j-4,j+1)]
 assert all(len(s)==1 for s in span)
 return sum(next(iter(s)) for s in span)*D('25.4')
with (here/'KORF-frozen.psv').open() as f:
 r=csv.reader(f,delimiter='|');k=next(r).index('precipitation_5_minute');blocks={}
 for a in r:
  if a[2][:10] in ('2026-11-06','2026-11-07') and a[k]:
   t=dt.datetime.fromisoformat(a[2])
   if day<=t<=day+dt.timedelta(days=1):
    assert a[0]=='USW00013737' and a[k+4:k+6]==['343','13737'] and not a[k+2] and t not in blocks
    blocks[t]=(D(a[k]),a[k+1])
assert set(blocks)=={day+i*one for i in range(0,1441,5)}
with (here/'five.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['label_utc','source343_mm','measurement_code','last_minute_before_mm','last_minute_at_mm','first_minute_at_mm'])
 for t in sorted(blocks):w.writerow([t,*blocks[t],*[total(t,j) for j in [-1,0,4]]])
for first in [0,5]:
 times=[day+i*one for i in range(first,1440+first,5)]
 print('first label',times[0],'last label',times[-1],'reports',len(times),'5 min mm',sum(blocks[t][0] for t in times))
 for j in [-1,0,4]:
  print('minute end offset',j,'sum mm',sum(total(t,j) for t in times),'matches in tenths',sum(total(t,j).quantize(D('.1'),rounding=ROUND_HALF_UP)==blocks[t][0] for t in times))
assert all(total(t,0).quantize(D('.1'),rounding=ROUND_HALF_UP)==blocks[t][0] for t in times)
assert sum(total(t,0) for t in times)==D('160.274')
