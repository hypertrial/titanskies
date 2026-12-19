"""Cheap S3 listing-only scan: several FDCC days + filename-mode inventory. No downloads."""
import json, re, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
NS={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
OUT=Path(__file__).parent
def list_all(bucket,prefix):
    objs=[]; token=None
    while True:
        q={'list-type':'2','prefix':prefix,'max-keys':'1000'}
        if token: q['continuation-token']=token
        url=f'https://{bucket}.s3.amazonaws.com/?'+urllib.parse.urlencode(q)
        with urllib.request.urlopen(url,timeout=60) as r: data=r.read()
        root=ET.fromstring(data)
        objs+=[{'key':e.findtext('s:Key','',NS),'size':int(e.findtext('s:Size','0',NS)),
                'etag':(e.findtext('s:ETag','',NS) or '').strip('"'),'lastModified':e.findtext('s:LastModified','',NS)}
               for e in root.findall('.//s:Contents',NS)]
        if root.findtext('s:IsTruncated','false',NS)!='true': break
        token=root.findtext('s:NextContinuationToken','',NS)
    return objs
def analyse(bucket,prefix,label):
    objs=list_all(bucket,prefix)
    finals=[]
    slots=defaultdict(list)
    modes=Counter()
    for o in objs:
        base=o['key'].rsplit('/',1)[-1]
        m=re.search(r'-(M[346])_',base); modes[m.group(1) if m else '?']+=1
        s=re.search(r'_s(\d+)_e(\d+)_c(\d+)',base)
        if s: slots[(s.group(1),s.group(2))].append(o)
        finals.append({**o,'basename':base})
    dups={str(k):v for k,v in slots.items() if len(v)>1}
    # distinct creation within dup
    dc={}
    for k,v in slots.items():
        cs={re.search(r'_c(\d+)',x['key']).group(1) for x in v if '_c' in x['key']}
        if len(v)>1 and len(cs)>1: dc[str(k)]=v
    etag_multipart=sum(1 for o in objs if '-' in o['etag'])
    etag_single=sum(1 for o in objs if re.fullmatch(r'[0-9a-f]{32}',o['etag']))
    res={'label':label,'bucket':bucket,'prefix':prefix,'n':len(objs),'n_slots_s_e':len(slots),
         'modes_in_filename':dict(modes),'n_dup_slots':len(dups),'n_dup_distinct_creation':len(dc),
         'dup_examples':list(dc.items())[:3],'etag_singlepart_md5like':etag_single,'etag_multipart_dash':etag_multipart,
         'sizes_min_max':[min((o['size'] for o in objs),default=0),max((o['size'] for o in objs),default=0)]}
    print(json.dumps(res,default=str)[:2000])
    return res, finals
results={}
for label,prefix in [
 ('FDCC_2026-145_May25_2026','ABI-L2-FDCC/2026/145/'),
 ('FDCC_2025-141_DO15day','ABI-L2-FDCC/2025/141/'),
 ('FDCC_2025-140_day_before_DO15','ABI-L2-FDCC/2025/140/'),
 ('FDCC_2019-210_Jul29_2019_widening','ABI-L2-FDCC/2019/210/'),
]:
    res,objs=analyse('noaa-goes19',prefix,label); results[label]=res
    (OUT/f's3_listing_{label}.json').write_text(json.dumps(objs,indent=1))
(OUT/'s3_multi_day_summary.json').write_text(json.dumps(results,indent=2,default=str))
print('done')
