"""Cross-file spot tests: (ii) FDCC timestamp self-consistency on local files,
(iii) GLM local timestamp/geo spot-check, (i) S3 FDCC revision-duplicate listing.
Read-only re production; downloads only if --s3 given, max 2 pairs, <50MB.
Run: scripts/run_python.sh artifacts/next-frontiers/evidence/cross-file/spot_tests.py [--s3]
"""
from __future__ import annotations
import hashlib, json, re, sys, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
NS = {'s': 'http://s3.amazonaws.com/doc/2006-03-01/'}
TS_RE = re.compile(r"_([sec])(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})(\d)")

def parse_fn_ts(name):
    out = {}
    for kind, y, doy, hh, mm, ss, tenth in TS_RE.findall(name):
        dt = datetime(int(y),1,1,tzinfo=UTC)+timedelta(days=int(doy)-1,hours=int(hh),minutes=int(mm),seconds=int(ss),microseconds=int(tenth)*100000)
        out[kind] = dt
    return out

def parse_iso(s):
    if not s: return None
    try: return datetime.fromisoformat(s.replace('Z','+00:00'))
    except Exception: return None

def fdcc_check(path: Path):
    import netCDF4
    fn = parse_fn_ts(path.name)
    ds = netCDF4.Dataset(str(path))
    g = {k: str(ds.getncattr(k)) for k in ds.ncattrs()}
    t_raw = None; t_attrs = {}
    if 't' in ds.variables:
        v = ds.variables['t']; v.set_auto_maskandscale(False)
        try: t_raw = float(v[...].reshape(-1)[0])
        except Exception: pass
        t_attrs = {k: str(v.getncattr(k)) for k in v.ncattrs()}
    # EPOCH per decoder.py
    from ingest.fire.decoder import _iso_from_t
    sensing = _iso_from_t(ds)
    summary = {}
    for q in ('minimum_fire_radiative_power','maximum_fire_radiative_power','mean_fire_radiative_power',
              'minimum_fire_temperature','minimum_fire_area'):
        if q in ds.variables:
            v = ds.variables[q]; v.set_auto_maskandscale(False)
            try: summary[q] = float(v[...].reshape(-1)[0])
            except Exception: pass
    ds.close()
    tcs, tce = parse_iso(g.get('time_coverage_start')), parse_iso(g.get('time_coverage_end'))
    created = parse_iso(g.get('date_created'))
    sensing_dt = parse_iso(sensing)
    def diff(a,b): return (a-b).total_seconds() if a and b else None
    return {
        'file': path.name, 'size': path.stat().st_size,
        'filename_s': fn['s'].isoformat() if 's' in fn else None,
        'filename_e': fn['e'].isoformat() if 'e' in fn else None,
        'filename_c': fn['c'].isoformat() if 'c' in fn else None,
        'time_coverage_start': g.get('time_coverage_start'), 'time_coverage_end': g.get('time_coverage_end'),
        'date_created': g.get('date_created'), 'sensing_time_from_t': sensing,
        't_raw_seconds': t_raw, 't_attrs': t_attrs,
        'diff_s_minus_tcs_s': diff(fn.get('s'), tcs), 'diff_e_minus_tce_s': diff(fn.get('e'), tce),
        'diff_c_minus_created_s': diff(fn.get('c'), created),
        'diff_sensing_minus_s_s': diff(sensing_dt, fn.get('s')), 'diff_sensing_minus_tcs_s': diff(sensing_dt, tcs),
        'sensing_in_[tcs,tce]': bool(tcs and tce and sensing_dt and tcs <= sensing_dt <= tce),
        'summary_scalars': summary,
        'relevant_globals': {k:g.get(k) for k in ('platform_ID','scene_id','dataset_name','algorithm_version','product_version','spatial_resolution','time_coverage_start','time_coverage_end','date_created') if k in g},
    }

def glm_check(path: Path):
    import netCDF4, numpy as np
    fn = parse_fn_ts(path.name)
    ds = netCDF4.Dataset(str(path))
    g = {k: str(ds.getncattr(k)) for k in ds.ncattrs()}
    varnames = list(ds.variables.keys())
    info = {'globals_subset': {k:g.get(k) for k in ('time_coverage_start','time_coverage_end','date_created','platform_ID','scene_id','dataset_name') if k in g},
            'variables': varnames}
    for vn in ('event_time_offset','group_time_offset','flash_time_offset_of_first_event','flash_time_offset_of_last_event',
               'event_lat','event_lon','group_lat','group_lon','flash_lat','flash_lon','product_time','product_time_bounds',
               'lat_field_of_view','lat_field_of_view_bounds','lon_field_of_view','lon_field_of_view_bounds','t'):
        if vn in ds.variables:
            v = ds.variables[vn]; v.set_auto_maskandscale(False)
            raw_arr = np.asarray(v[...]).reshape(-1)
            # GLM packed ints carry _Unsigned=true in int16 storage: bits must be viewed uint16
            # (signed view gives lat -129deg / lon -208deg nonsense; verified vs netCDF auto-decode).
            unsigned = str(v.getncattr('_Unsigned')).lower() == 'true' if '_Unsigned' in v.ncattrs() else False
            if unsigned and raw_arr.dtype == np.int16:
                raw_arr = raw_arr.view(np.uint16)
            raw = raw_arr.astype(float)
            sf = float(v.getncattr('scale_factor')) if 'scale_factor' in v.ncattrs() else 1.0
            ao = float(v.getncattr('add_offset')) if 'add_offset' in v.ncattrs() else 0.0
            arr = raw*sf+ao
            finite = arr[np.isfinite(arr)] if arr.size else arr
            if finite.size:
                info[vn] = {'n': int(arr.size), 'decoded_min': float(finite.min()), 'decoded_max': float(finite.max()),
                            'raw_min': float(raw.min()), 'raw_max': float(raw.max()),
                            'attrs': {k: str(v.getncattr(k)) for k in v.ncattrs()}}
            else:
                info[vn] = {'n': int(arr.size), 'attrs': {k: str(v.getncattr(k)) for k in v.ncattrs()}}
    # decoded event times: units 'seconds since <time_coverage_start>'; range must lie in [0,20]s window
    if 'event_time_offset' in info:
        info['event_time_offset']['within_0_20s_of_coverage_start'] = bool(info['event_time_offset']['decoded_min'] >= -1e-9 and info['event_time_offset']['decoded_max'] <= 20.0+1e-9)
    # product_time: seconds since 2000-01-01 12:00:00 (same J2000 epoch as FDCC t); should == filename s
    if 'product_time' in info and 's' in fn:
        epoch = datetime(2000,1,1,12,0,0,tzinfo=UTC)
        pt = epoch + timedelta(seconds=info['product_time']['decoded_min'])
        info['product_time_minus_filename_s_s'] = (pt-fn['s']).total_seconds()
        info['product_time_iso'] = pt.isoformat()
    info['diff_s_minus_tcs_s'] = (fn['s']-parse_iso(info.get('globals_subset',{}).get('time_coverage_start'))).total_seconds() if 's' in fn and info.get('globals_subset',{}).get('time_coverage_start') else None
    info['diff_e_minus_tce_s'] = (fn['e']-parse_iso(info.get('globals_subset',{}).get('time_coverage_end'))).total_seconds() if 'e' in fn and info.get('globals_subset',{}).get('time_coverage_end') else None
    info['diff_c_minus_created_s'] = (fn['c']-parse_iso(info.get('globals_subset',{}).get('date_created'))).total_seconds() if 'c' in fn and info.get('globals_subset',{}).get('date_created') else None
    ds.close()
    info['file'] = path.name; info['filename'] = {k:v.isoformat() for k,v in fn.items()}
    # Interpret event_time if present: GLM event_time is seconds since epoch (check units attr above in output)
    return info

def list_page(bucket, prefix, token=None):
    q = {'list-type':'2','prefix':prefix,'max-keys':'1000'}
    if token: q['continuation-token'] = token
    url = f'https://{bucket}.s3.amazonaws.com/?' + urllib.parse.urlencode(q)
    with urllib.request.urlopen(url, timeout=60) as r: data = r.read()
    root = ET.fromstring(data)
    keys = [{'key': e.findtext('s:Key','',NS), 'size': int(e.findtext('s:Size','0',NS)),
             'etag': (e.findtext('s:ETag','',NS) or '').strip('"'), 'lastModified': e.findtext('s:LastModified','',NS)}
            for e in root.findall('.//s:Contents', NS)]
    trunc = root.findtext('s:IsTruncated','false',NS) == 'true'
    tok = root.findtext('s:NextContinuationToken','',NS) if trunc else None
    return keys, trunc, tok

def fdcc_pixel_diff(pa: Path, pb: Path):
    import netCDF4, numpy as np
    def read(p):
        ds = netCDF4.Dataset(str(p)); out = {}
        for vn in ds.variables:
            v = ds.variables[vn]; v.set_auto_maskandscale(False)
            try: out[vn] = np.asarray(v[...])
            except Exception: out[vn] = None
        g = {k: str(ds.getncattr(k)) for k in ds.ncattrs()}
        ds.close(); return out, g
    a, ga = read(pa); b, gb = read(pb)
    diffs = {}
    for vn in sorted(set(a) & set(b)):
        if a[vn] is None or b[vn] is None or a[vn].shape != b[vn].shape:
            diffs[vn] = f'shape/type differ {None if a[vn] is None else a[vn].shape} vs {None if b[vn] is None else b[vn].shape}'; continue
        if a[vn].dtype.kind == 'f':
            eq = np.array_equal(a[vn], b[vn], equal_nan=True)
            nd = int(np.sum(~((a[vn]==b[vn]) | (np.isnan(a[vn]) & np.isnan(b[vn]))))) if a[vn].size else 0
        else:
            eq = bool(np.array_equal(a[vn], b[vn])); nd = int(np.sum(a[vn]!=b[vn])) if a[vn].size else 0
        diffs[vn] = {'equal': eq, 'n_diff': nd, 'n': int(a[vn].size)}
    gdiff = {k: [ga.get(k), gb.get(k)] for k in sorted(set(ga)|set(gb)) if ga.get(k)!=gb.get(k)}
    return {'var_diffs': diffs, 'global_attr_diffs': gdiff}

def s3_day(bucket, prefix):
    objs, token = [], None
    while True:
        keys, trunc, token = list_page(bucket, prefix, token)
        objs += keys
        if not trunc: break
    (OUT/'s3_listing_raw.json').write_text(json.dumps(objs, indent=1))
    # group by sensing slot ignoring creation: strip _c... from basename
    groups = defaultdict(list)
    for o in objs:
        base = o['key'].rsplit('/',1)[-1]
        m = re.match(r'(.*_s\d{7}\d{6}\d*)', base)  # up to sensing start; keep also end below
        ts = parse_fn_ts(base)
        slotkey = (base.split('_s')[0], ts.get('s').isoformat() if 's' in ts else '?', ts.get('e').isoformat() if 'e' in ts else '?')
        groups[slotkey].append(o)
        o['_slot'] = list(slotkey); o['_creation'] = ts.get('c').isoformat() if 'c' in ts else None
    dups = {str(k): v for k,v in groups.items() if len(v) > 1}
    # distinct creations within dup slot
    distinct_creation_dups = {}
    for k, v in groups.items():
        cs = {x['_creation'] for x in v}
        if len(v) > 1 and len(cs) > 1: distinct_creation_dups[str(k)] = v
    summary = {'bucket': bucket, 'prefix': prefix, 'n_objects': len(objs),
               'n_slots': len(groups), 'n_dup_slots': len(dups), 'n_dup_slots_distinct_creation': len(distinct_creation_dups),
               'dup_examples': list(distinct_creation_dups.items())[:5],
               'distinct_etags_among_dups': {k: sorted({x['etag'] for x in v}) for k,v in list(distinct_creation_dups.items())[:5]},
               'distinct_sizes_among_dups': {k: sorted({x['size'] for x in v}) for k,v in list(distinct_creation_dups.items())[:5]},
               'modes': sorted({o['key'].split('/')[0] for o in objs})}
    (OUT/'s3_day_summary.json').write_text(json.dumps(summary, indent=2, default=str))
    return summary, distinct_creation_dups

def main():
    do_s3 = '--s3' in sys.argv
    results = {}
    # (ii) 3 local FDCC: regression + first 2 may-2026 files (sorted, include regression file explicitly)
    may = sorted((ROOT/'.cache/fire/may-2026/files').glob('OR_ABI-L2-FDCC-M6*.nc'))
    reg = ROOT/'.cache/fire/may-2026/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc'
    picks = []
    if reg.exists(): picks.append(reg)
    for p in may[:3]:
        if p not in picks: picks.append(p)
    picks = picks[:3] if reg.exists() else may[:3]
    # also one pre-DO15 onset-hourly file if present
    onset = sorted((ROOT/'artifacts/goes19-power-minimum-investigation/evidence/onset-hourly/G19').glob('*.nc'))
    results['fdcc_timestamps_3'] = [fdcc_check(p) for p in picks]
    if onset: results['fdcc_preDO15_one'] = fdcc_check(onset[0])
    # (iii) GLM local 2 files
    glm_files = sorted((ROOT/'.cache/glm-audit/files').glob('*.nc'))[:2]
    results['glm_2'] = [glm_check(p) for p in glm_files]
    if do_s3:
        # Day 145 2026 (2026-05-25), M6 and M4 prefixes separately (listing only)
        results['s3'] = {}
        all_dups = {}
        # S3 layout is ABI-L2-FDCC/YYYY/DOY/HH/ (mode is in filename, per backfill.jsonl keys)
        summ, dups = s3_day('noaa-goes19', 'ABI-L2-FDCC/2026/145/')
        summ['mode'] = 'ABI-L2-FDCC(all modes)'; results['s3']['ABI-L2-FDCC'] = summ; all_dups['ABI-L2-FDCC'] = dups
        print('ABI-L2-FDCC', summ['n_objects'], 'slots', summ['n_slots'], 'dup_slots_distinct_creation', summ['n_dup_slots_distinct_creation'], 'modes', summ['modes'])
        # download up to 2 pairs total, diff
        pairs_done = 0; pair_results = []
        for mode, dups in all_dups.items():
            for slot, objs in dups.items():
                if pairs_done >= 2: break
                objs_sorted = sorted(objs, key=lambda x: x['_creation'])
                dl_dir = OUT/'downloads'; dl_dir.mkdir(exist_ok=True)
                paths = []
                total = 0
                for o in objs_sorted[:2]:
                    dest = dl_dir / o['key'].rsplit('/',1)[-1]
                    if not dest.exists():
                        url = f"https://noaa-goes19.s3.amazonaws.com/{urllib.parse.quote(o['key'])}"
                        with urllib.request.urlopen(url, timeout=120) as r: data = r.read()
                        dest.write_bytes(data)
                    total += dest.stat().st_size
                    # verify ETag==MD5 (single-part check)
                    md5 = hashlib.md5(dest.read_bytes()).hexdigest()
                    paths.append({'path': str(dest), 'etag': o['etag'], 'md5_local': md5, 'etag_eq_md5': md5 == o['etag'].lower(), 'size': dest.stat().st_size})
                if total > 50_000_000: pair_results.append({'slot': slot, 'error': f'would exceed budget {total}'}); continue
                pair_results.append({'slot': slot, 'files': paths, 'diff': fdcc_pixel_diff(Path(paths[0]['path']), Path(paths[1]['path']))})
                pairs_done += 1
            if pairs_done >= 2: break
        results['s3_pairs_diffed'] = pair_results
        print('pairs diffed', pairs_done)
    (OUT/'spot_results.json').write_text(json.dumps(results, indent=2, default=str))
    print(json.dumps(results, indent=2, default=str)[:12000])

if __name__ == '__main__':
    main()
