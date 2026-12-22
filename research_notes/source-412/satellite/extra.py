from compare import *
g={}
for filename in ('all-published-extremes','all-reference-extremes','all-24h-maxima'):
 for x in csv.DictReader(open('analysis/'+filename+'.csv')):
  x={a.lower():v for a,v in x.items()}
  k=(x['dy'],x['station'],x.get('sid','') if not x['station'] else '')
  g.setdefault(k,[]).append(filename)
days=sorted(set(d for d,_,_ in g))
if 'fetch' in sys.argv:
 with cf.ThreadPoolExecutor(4) as pool, (root/'all-dates.csv').open('w') as f:
  w=csv.writer(f);w.writerow(['date','URL','curl_code','sha256'])
  for row in pool.map(fetch,days):w.writerow(row);f.flush()
with (root/'extra.csv').open('w') as f:
 w=csv.writer(f);w.writerow('station dy archive_id_if_unmapped groups status cell_mm max_3x3_mm valid_cells row_col'.split())
 for d in days:
  grid=unpack(name(d)) if name(d).exists() else None
  for (date,s,sid),groups in sorted(g.items()):
   if d==date:w.writerow([s,d,sid,'+'.join(groups),*(sample(grid,coords.get(s)) if grid else ['absent date',None,None,None,None])])
