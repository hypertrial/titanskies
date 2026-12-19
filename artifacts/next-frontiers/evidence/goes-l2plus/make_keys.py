import json,pathlib,csv
BASE=pathlib.Path(__file__).resolve().parent
rows=[]
for fn in ['current_probes.json','do15_probes.json','phase3_probes.json','phase4_probes.json']:
    d=json.loads((BASE/fn).read_text())
    probes=d['probes'] if isinstance(d,dict) else d
    for p in probes:
        if not p.get('key'): continue
        rows.append([fn,p.get('family') or p.get('phase4') or p.get('phase3') or '',p.get('phase',''),p.get('prefix',''),p['key'],p.get('bucket','noaa-goes19'),p.get('head_size') or p.get('listing_size'),p.get('head_etag') or p.get('listing_etag'),p.get('sha256') or '',p.get('method',''),p.get('bytes_fetched') or '',p.get('globals',{}).get('spatial_resolution','') if p.get('ok') else ('ERR '+str(p.get('error',''))[:80])])
with open(BASE/'sample_keys.tsv','w',newline='') as f:
    w=csv.writer(f,delimiter='\t'); w.writerow(['source_file','family','phase','prefix','key','bucket','size_bytes','etag','sha256','method','bytes_fetched','spatial_resolution_or_error']); w.writerows(rows)
print(len(rows),'rows')
