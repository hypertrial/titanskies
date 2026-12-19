#!/usr/bin/env python3
"""S3 listing-only census: RRQPEF modes per day, RRQPEC existence, hour-17 2025-05-21 slot list."""
import json, sys, collections, re
sys.path.insert(0,'artifacts/rrqpe-moments-impact/evidence/scope')
from fetch_samples import list_objects, BUCKETS
out={}
def census(sat, prefix, label):
    objs=list_objects(BUCKETS[sat], prefix)
    nc=[o[0] for o in objs if o[0].endswith('.nc')]
    modes=collections.Counter()
    prods=collections.Counter()
    sats=collections.Counter()
    for k in nc:
        m=re.search(r'ABI-L2-(RRQPE[FC])-(M\d)_(G\d\d)_', k)
        if m: prods[m.group(1)]+=1; modes[m.group(2)]+=1; sats[m.group(3)]+=1
    out[label]={'sat':sat,'prefix':prefix,'n_nc':len(nc),'products':dict(prods),'modes':dict(modes),'sats':dict(sats),
                'sample_keys':nc[:3]}
    print(label, out[label])
# mode census whole days (all hours) G19 boundary era + a 2026 day; G18/G16 2024 day
census('G19','ABI-L2-RRQPEF/2025/141/','G19_2025-05-21_RRQPEF_day')
census('G19','ABI-L2-RRQPEF/2026/015/','G19_2026-01-15_RRQPEF_day')
census('G18','ABI-L2-RRQPEF/2025/135/','G18_2025-05-15_RRQPEF_day')
census('G16','ABI-L2-RRQPEF/2024/015/','G16_2024-01-15_RRQPEF_day')
# RRQPEC existence on sample days + broad prefix (first 1000 keys)
for sat in ['G19','G18','G16']:
    census(sat,'ABI-L2-RRQPEC/2025/015/12/',f'{sat}_RRQPEC_2025-015-12')
census('G19','ABI-L2-RRQPEC/2025/','G19_RRQPEC_2025_prefix')
census('G19','ABI-L2-RRQPEC/','G19_RRQPEC_broad_prefix')
# hour 17 and 18 on 2025-05-21 G19 explicit
for hh in ['17','18']:
    objs=list_objects(BUCKETS['G19'], f'ABI-L2-RRQPEF/2025/141/{hh}/')
    keys=[o[0].split('/')[-1] for o in objs if o[0].endswith('.nc')]
    out[f'G19_2025-141-{hh}_keys']={'keys':keys,'n':len(keys)}
    print(f'hour {hh}', keys)
json.dump(out, open('artifacts/rrqpe-moments-impact/evidence/scope/scope_census.json','w'), indent=1)
print('wrote scope_census.json')
