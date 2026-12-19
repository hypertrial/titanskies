#!/usr/bin/env python3
"""List/download/classify RRQPEF samples from public NOAA S3 buckets (anonymous).
Usage: fetch_samples.py <sat-label G19|G18|G16> <YYYY-DDD:HH:MM:SS,... scan-start targets> [--manifest out.json]
For each target: list that hour prefix, pick file whose scan start >= target (first), download to samples/, classify.
Also lists mode census for the day and records spatial_resolution etc globals."""
import argparse, json, os, sys, urllib.parse, urllib.request, xml.etree.ElementTree as ET, hashlib
sys.path.insert(0,'artifacts/rrqpe-moments-impact/evidence/scope')
from classify import classify_file, sha256
import netCDF4

BUCKETS={'G19':'https://noaa-goes19.s3.amazonaws.com','G18':'https://noaa-goes18.s3.amazonaws.com','G16':'https://noaa-goes16.s3.amazonaws.com'}
UA='titanskies-scope-investigation/1.0'
NS={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
def list_objects(bucket_url, prefix):
    objs=[]; token=None
    while True:
        q={'list-type':'2','prefix':prefix,'max-keys':'1000'}
        if token: q['continuation-token']=token
        req=urllib.request.Request(f"{bucket_url}/?{urllib.parse.urlencode(q)}", headers={'User-Agent':UA})
        with urllib.request.urlopen(req, timeout=120) as r: root=ET.fromstring(r.read())
    # parse
        for c in root.findall('.//s:Contents', NS):
            objs.append((c.findtext('s:Key',namespaces=NS),(c.findtext('s:ETag',namespaces=NS) or '').strip('"'), int(c.findtext('s:Size',namespaces=NS) or 0)))
        trunc=root.findtext('s:IsTruncated',namespaces=NS)
        if trunc=='true': token=root.findtext('s:NextContinuationToken',namespaces=NS)
        else: break
    return objs
def download(url, dest):
    req=urllib.request.Request(url, headers={'User-Agent':UA})
    with urllib.request.urlopen(req, timeout=300) as r, open(dest,'wb') as f:
        while True:
            b=r.read(1<<20)
            if not b: break
            f.write(b)
def globals_of(p):
    with netCDF4.Dataset(p) as ds:
        g={k:str(ds.getncattr(k)) for k in ds.ncattrs()}
        out={k:g.get(k) for k in ['spatial_resolution','orbital_slot','platform_ID','dataset_name','date_created','production_site','production_cluster','timeline_id','scene_id']}
        try: out['DQF_percent_bad']=float(ds.variables['DQF'].getncattr('percent_bad_quality_qf'))
        except Exception: out['DQF_percent_bad']=None
        try: out['DQF_percent_good']=float(ds.variables['DQF'].getncattr('percent_good_quality_qf'))
        except Exception: out['DQF_percent_good']=None
        for vn in ['algorithm_product_version_container','processing_parm_version_container']:
            if vn in ds.variables:
                v=ds.variables[vn]
                out[vn+'.algorithm_version']=str(v.getncattr('algorithm_version')) if 'algorithm_version' in v.ncattrs() else None
                out[vn+'.product_version']=str(v.getncattr('product_version')) if 'product_version' in v.ncattrs() else None
                out[vn+'.L2_processing_parm_version']=str(v.getncattr('L2_processing_parm_version')) if 'L2_processing_parm_version' in v.ncattrs() else None
        out['n_variables']=len(ds.variables); out['var_names']=sorted(ds.variables.keys())
        if 'accounted_rainfall_rate_bounds' in ds.variables:
            v=ds.variables['accounted_rainfall_rate_bounds']; v.set_auto_maskandscale(False)
            out['accounted_rainfall_rate_bounds']=[float(x) for x in v[...]]
        if 'accounted_rainfall_rate' in ds.variables:
            v=ds.variables['accounted_rainfall_rate']; v.set_auto_maskandscale(False)
            out['accounted_rainfall_rate']=float(v[...])
        return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('sat'); ap.add_argument('targets', help='comma list YYYY-DDD-HH e.g. 2025-151-12')
    ap.add_argument('--manifest', required=True); ap.add_argument('--index', default=None, help='first-file index within hour (0-based)')
    ap.add_argument('--prefix-extra', default='ABI-L2-RRQPEF')
    args=ap.parse_args()
    base=BUCKETS[args.sat]
    rows=[]
    if os.path.exists(args.manifest): rows=json.load(open(args.manifest))
    seen={r['file'] for r in rows}
    for t in args.targets.split(','):
        y,doy,hh=t.split('-')
        prefix=f"{args.prefix_extra}/{y}/{doy}/{hh}/"
        objs=list_objects(base,prefix)
        nc=[o for o in objs if o[0].endswith('.nc')]
        print(t, 'listed', len(nc), flush=True)
        if not nc: continue
        idx=int(args.index) if args.index is not None else 0
        if idx>=len(nc): print(' index out of range'); continue
        key,etag,size=nc[idx]
        fn=os.path.basename(key)
        dest=f"artifacts/rrqpe-moments-impact/evidence/scope/samples/{args.sat}/{fn}"
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if fn in seen and os.path.exists(dest):
            print(' already in manifest, skip'); continue
        if not os.path.exists(dest) or os.path.getsize(dest)!=size:
            download(f"{base}/{urllib.parse.quote(key)}", dest)
            print(' downloaded', size, fn, flush=True)
        r=classify_file(dest, do_sha=True)
        r.update({'bucket_sat':args.sat,'s3_key':key,'s3_etag':etag,'target':t})
        r.update(globals_of(dest))
        rows.append(r); seen.add(fn)
        json.dump(rows, open(args.manifest,'w'), indent=1)
        print(' ->', r['scan_start'], r['classification'], 'spatial=',r.get('spatial_resolution'), 'pctbad=',r.get('DQF_percent_bad'), flush=True)
    print('manifest', args.manifest, len(rows))
if __name__=='__main__': main()
