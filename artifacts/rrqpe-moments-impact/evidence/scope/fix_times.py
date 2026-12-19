#!/usr/bin/env python3
"""Backfill scan_start/scan_end/creation/mode/sat into classification JSONs (filename has tenths digit)."""
import json, sys, glob
sys.path.insert(0, 'artifacts/rrqpe-moments-impact/evidence/scope')
from classify import parse_times
for p in sys.argv[1:]:
    rows=json.load(open(p))
    for r in rows:
        t=parse_times(r['file'])
        for k,v in t.items():
            if k=='mode_sat': r['mode'],r['sat']=v
            else: r[k]=v
    json.dump(rows, open(p,'w'), indent=1)
    # also refresh sibling csv if exists
    csvp=p.replace('.json','.csv')
    if glob.os.path.exists(csvp):
        import csv as _csv
        keys=sorted({k for r in rows for k in r})
        with open(csvp,'w',newline='') as f:
            w=_csv.DictWriter(f,fieldnames=keys); w.writeheader(); [w.writerow(r) for r in rows]
    print(p, 'patched', len(rows))
