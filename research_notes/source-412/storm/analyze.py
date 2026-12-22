import datetime as dt, collections, gzip, io, hashlib
from pathlib import Path
import eccodes as ec
import numpy as np
from PIL import Image
root=Path(__file__).parent
cases=[('kmsy','2026-06-18',6,29.9975,-90.2778,'12916'),('kilm','2026-08-21',5,34.2667,-77.9,'13748'),('korf','2026-11-06',5,36.9036,-76.1928,'13737'),('kmob','2026-05-22',6,30.6794,-88.24,'13894')]
for st,day,offset,lat,lon,wban in cases:
 p=next(root.glob(st+'-*-pg2.dat')); rows=collections.defaultdict(list); start=dt.datetime.fromisoformat(day)
 for l in p.open():
  if not l.startswith(wban+st.upper()):continue
  try:t=dt.datetime.strptime(l[13:25],'%Y%m%d%H%M')+dt.timedelta(hours=offset)
  except ValueError:continue
  if start<=t<start+dt.timedelta(days=1):
   assert l[25:29] == t.strftime('%H%M'), (st, t, l[25:29])
   rows[t].append(l)
 total=0; missing=[]; dup=[]; invalid=[]; flagged=[]
 for i in range(1440):
  t=start+dt.timedelta(minutes=i); a=rows[t]
  if not a:missing.append(t);continue
  if len(a)>1:dup.append(t)
  vals=set(x[43:49].strip() for x in a if x[43:49].strip())
  if len(vals)!=1:invalid.append(t);continue
  try:v=float(next(iter(vals)))
  except ValueError:invalid.append(t);continue
  total+=v
  if any(x[40:43].strip() for x in a):flagged.append((t,a[0][40:43]))
 print(st,'present',1440-len(missing),'missing',len(missing),'duplicates',len(dup),'invalid',len(invalid),'other_indicator_nonblank',len(flagged),'observed_mm',round(total*25.4,2),'missing_hours',dict(collections.Counter(x.hour for x in missing)))
 p=root/(st+'.grib2.gz');b=gzip.open(p).read();g=ec.codes_new_from_message(b);a=np.asarray(Image.open(io.BytesIO(b[b.index(b'\x89PNG'):]))); y=round((54.995-lat)/.01);x=round(((lon%360)-230.005)/.01);v=a[y-1:y+2,x-1:x+2].astype(float);v=(v*2**ec.codes_get(g,'binaryScaleFactor')+ec.codes_get(g,'referenceValue'))*10**(-ec.codes_get(g,'decimalScaleFactor'));print(' radar validity',ec.codes_get(g,'validityDate'),ec.codes_get(g,'validityTime'),'index',y,x,'mm',v.tolist());ec.codes_release(g)
 print(' hashes',hashlib.sha256(p.read_bytes()).hexdigest())
