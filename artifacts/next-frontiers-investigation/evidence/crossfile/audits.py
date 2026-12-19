"""Lane D bundle audits (research-only, read-only re production).

Modes:
  conformance  header-only metadata-vs-PUG audit (FDCC/RRQPE/ACM/GLM, era-stratified)
  timegap      FDCC timestamp audit (>=6 files/eras), GLM unsigned time fields,
               listing-oracle gap inventories (FDCC DO.15 day, current week, GLM day)
  census       expanded revision census (listings, >=7 days, >=2 products incl DO.15)
               + ETag longitudinal spot check vs scout recordings
  diagnostics  SST/LAP (TPW/DSI) DO.15-boundary + current generic-oracle diagnostics
               (Lane B dir was empty at run start; labelled research-only)

Downloads go to ./downloads (shared ProbeStore budget accounting with the
changepoint pipeline is by fresh-download log in each output; total lane fresh
bytes are summed in REPORT.md). Run from repo root via scripts/run_python.sh.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import netCDF4
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from changepoint_pipeline import (  # noqa: E402
    DOWNLOADS, ROOT, ProbeStore, fingerprint, generic_oracle, list_prefix,
    parse_fn_ts, sha256_file,
)

HERE = Path(__file__).resolve().parent


def parse_iso(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def header_extract(path: Path, varnames=None) -> dict:
    ds = netCDF4.Dataset(str(path))
    try:
        out = {"file": path.name, "path": str(path),
               "globals": {k: str(ds.getncattr(k)) for k in ds.ncattrs()
                           if k in ("spatial_resolution", "platform_ID", "scene_id", "dataset_name",
                                    "time_coverage_start", "time_coverage_end", "date_created",
                                    "processing_level", "timeline_id")},
               "vars": {}}
        for vn, v in ds.variables.items():
            if varnames and vn not in varnames and not vn.startswith(
                    ("minimum_", "maximum_", "mean_", "standard_deviation_")):
                continue
            d = {"dtype": str(v.dtype), "shape": list(v.shape)}
            for a in ("_FillValue", "valid_range", "valid_min", "valid_max", "cell_methods",
                      "flag_values", "flag_meanings", "_Unsigned", "scale_factor", "add_offset", "units"):
                if a in v.ncattrs():
                    d[a] = str(v.getncattr(a))[:600]
            out["vars"][vn] = d
        return out
    finally:
        ds.close()


def glob1(*patterns):
    out = []
    for pat in patterns:
        out += sorted(ROOT.glob(pat))
    return out


# PUG references (Vol.5 v3.0 effective 2025-09-11 text on disk; v2.5 values for
# FDCC Power from timeline log -- printed ranges identical in both editions).
PUG_REF = {
    "FDCC": {
        "Power": {"valid_range": "[75, 50000]"},
        "minimum_fire_radiative_power": {"valid_range": "[75, 50000]"},
        "maximum_fire_radiative_power": {"valid_range": "[75, 50000]"},
        "mean_fire_radiative_power": {"valid_range": "[75, 50000]"},
        "minimum_fire_temperature": {"valid_range": "[600, 1200]"},
        "maximum_fire_temperature": {"valid_range": "[600, 1200]"},
        "mean_fire_temperature": {"valid_range": "[600, 1200]"},
        "minimum_fire_area": {"valid_range": "[4000, 4000000]"},
        "maximum_fire_area": {"valid_range": "[4000, 4000000]"},
        "mean_fire_area": {"valid_range": "[4000, 4000000]"},
        "Temp": {"valid_range": "[0, 65530]"},
        "Area": {"valid_range": "[0, 65530]"},
    },
    "RRQPE": {
        "minimum_rainfall_rate": {"valid_range": "[1, 100]", "_FillValue": "-999"},
        "maximum_rainfall_rate": {"valid_range": "[1, 100]", "_FillValue": "-999"},
        "mean_rainfall_rate": {"valid_range": "[1, 100]", "_FillValue": "-999"},
        "standard_deviation_rainfall_rate": {"_FillValue": "-999"},
        "RRQPE": {"valid_range": "[0, 65530]"},
    },
    "GLM": {
        "event_time_offset": {"_Unsigned": "true", "scale_factor": "3.814756E-4", "add_offset": "-5.0"},
        "group_time_offset": {"_Unsigned": "true", "scale_factor": "3.814756E-4", "add_offset": "-5.0"},
        "event_lat": {"_Unsigned": "true"},
    },
}


def norm_range(s):
    if s is None:
        return None
    toks = [t for t in re.split(r"[\s,\[\]]+", str(s).strip()) if t]
    try:
        return [float(t) for t in toks[:2]]
    except ValueError:
        return s


def cmd_conformance(store: ProbeStore) -> dict:
    samples = []  # (product, era_label, path)
    tl = ROOT / "artifacts/goes19-power-minimum-investigation/evidence/external-docs/timeline-samples"
    for p in sorted(tl.glob("*.nc")):
        samples.append(("FDCC", "timeline-2019:" + p.name.split("_s")[1][:9], p))
    onset = ROOT / "artifacts/goes19-power-minimum-investigation/evidence/onset-hourly/G19"
    for pat, era in [("*s20251410001172*", "2025-05-21-preDO15"), ("*s2025141180117*", "2025-05-21-postDO15")]:
        for p in sorted(onset.glob(pat)):
            samples.append(("FDCC", era, p))
    may = sorted((ROOT / ".cache/fire/may-2026/files").glob("OR_ABI-L2-FDCC-M6*.nc"))[:1]
    samples += [("FDCC", "2026-current", p) for p in may]
    on18 = ROOT / "artifacts/goes19-power-minimum-investigation/evidence/onset-hourly/G18"
    for p in sorted(on18.glob("*"))[:1]:
        samples.append(("FDCC", "G18-2025-05-21", p))
    rs = ROOT / "artifacts/rrqpe-moments-impact/evidence/scope/samples"
    for sat in ("G16", "G18", "G19"):
        for p in sorted((rs / sat).glob("*.nc"))[:2]:
            era = "rrqpe-sample:" + p.name.split("_s")[1][:9]
            samples.append(("RRQPE", era, p))
    for p in sorted((ROOT / ".cache/rrqpe-audit/files").glob("*s2026*"))[:1]:
        samples.append(("RRQPE", "2026-current", p))
    glm = sorted((ROOT / ".cache/glm-audit/files").glob("*.nc"))
    for p in (glm[:1] + glm[-1:] + [glm[len(glm) // 2]]):
        samples.append(("GLM", "glm-cache:" + p.name.split("_s")[1][:9], p))
    # ACM fresh downloads (small M-mode files, keys from scout sample_keys.tsv)
    acm_keys = [
        ("ACM", "2025-05-21-preDO15", "noaa-goes19",
         "ABI-L2-ACMM/2025/141/16/OR_ABI-L2-ACMM1-M6_G19_s20251411602252_e20251411602309_c20251411602511.nc"),
        ("ACM", "2025-05-21-postDO15", "noaa-goes19",
         "ABI-L2-ACMM/2025/141/18/OR_ABI-L2-ACMM1-M6_G19_s20251411835252_e20251411835309_c20251411835519.nc"),
        ("ACM", "2026-current", "noaa-goes19",
         "ABI-L2-ACMM/2026/353/18/OR_ABI-L2-ACMM1-M6_G19_s20263531801262_e20263531801319_c20263531801417.nc"),
    ]
    acm_objs = {}
    for prod, era, bucket, key in acm_keys:
        acm_objs[key] = {"key": key, "bucket": bucket, "size": 301814,
                         "etag": "", "sensing_start": parse_fn_ts(key)["s"]}
    for prod, era, bucket, key in acm_keys:
        # resolve via store with real listing etag: list the hour prefix first
        prefix = "/".join(key.split("/")[:-1]) + "/"
        objs = list_prefix(bucket, prefix)
        match = [o for o in objs if o["key"] == key]
        if match:
            res = store.resolve(match[0])
            samples.append((prod, era, Path(res["path"])))
    rows, mismatches = [], []
    for prod, era, path in samples:
        h = header_extract(path)
        ref = PUG_REF.get(prod, {})
        rows.append({"product": prod, "era": era, "file": h["file"],
                     "spatial_resolution": h["globals"].get("spatial_resolution"),
                     "header": h})
        for vn, attrs in ref.items():
            if vn not in h["vars"]:
                mismatches.append({"product": prod, "era": era, "file": h["file"], "var": vn,
                                   "field": "presence", "file_value": "ABSENT", "pug_value": "present"})
                continue
            for field, pugval in attrs.items():
                fv = h["vars"][vn].get(field)
                if field == "valid_range":
                    ok = norm_range(fv) == norm_range(pugval)
                elif field == "_Unsigned":
                    ok = str(fv).lower() == pugval.lower()
                else:  # numeric fields compare as floats (-999.0 == -999)
                    try:
                        ok = float(fv) == float(pugval)
                    except (TypeError, ValueError):
                        ok = str(fv) == pugval
                if not ok:
                    mismatches.append({"product": prod, "era": era, "file": h["file"], "var": vn,
                                       "field": field, "file_value": fv, "pug_value": pugval})
    return {"samples": rows, "mismatches_vs_pug_ref": mismatches,
            "pug_ref": PUG_REF,
            "fresh_bytes_downloaded": store.bytes_downloaded,
            "note": "ACM has no PUG_REF entries extracted here (Vol.5 ACM table not grepped in this lane); "
                    "ACM headers recorded verbatim for manual table-vs-PUG follow-up. RRQPE cell_methods "
                    "population conformance is assessed in REPORT.md from oracle results, not attrs."}


def fdcc_time_check(path: Path) -> dict:
    fn = parse_fn_ts(path.name)
    ds = netCDF4.Dataset(str(path))
    try:
        g = {k: str(ds.getncattr(k)) for k in ds.ncattrs()
             if k in ("time_coverage_start", "time_coverage_end", "date_created", "spatial_resolution", "platform_ID")}
        sensing = None
        t_raw = None
        if "t" in ds.variables:
            v = ds.variables["t"]; v.set_auto_maskandscale(False)
            t_raw = float(np.asarray(v[...]).reshape(-1)[0])
            sensing = datetime(2000, 1, 1, 12, 0, 0, tzinfo=UTC) + timedelta(seconds=t_raw)
        keys = {}
        for vn in ("minimum_fire_radiative_power", "minimum_fire_temperature", "minimum_fire_area",
                   "mean_fire_radiative_power", "mean_fire_temperature"):
            if vn in ds.variables:
                sv = ds.variables[vn]; sv.set_auto_maskandscale(False)
                keys[vn] = float(np.asarray(sv[...]).reshape(-1)[0])
        ds.close()
    except Exception as e:
        return {"file": path.name, "error": f"{type(e).__name__}: {e}"}

    def diff(a, b):
        return (a - b).total_seconds() if a and b else None
    tcs, tce, dc = parse_iso(g.get("time_coverage_start")), parse_iso(g.get("time_coverage_end")), parse_iso(g.get("date_created"))
    mid = tcs + (tce - tcs) / 2 if tcs and tce else None
    return {"file": path.name, "path": str(path), "globals": g,
            "diff_s_minus_tcs_s": diff(fn.get("s"), tcs), "diff_e_minus_tce_s": diff(fn.get("e"), tce),
            "diff_c_minus_created_s": diff(fn.get("c"), dc),
            "sensing_time_iso": sensing.isoformat() if sensing else None,
            "sensing_minus_midpoint_s": round(diff(sensing, mid), 6) if sensing and mid else None,
            "sensing_in_[start,end]": bool(tcs and tce and sensing and tcs <= sensing <= tce),
            "summary_minima_raw": keys}


def glm_time_check(path: Path) -> dict:
    fn = parse_fn_ts(path.name)
    ds = netCDF4.Dataset(str(path))
    try:
        g = {k: str(ds.getncattr(k)) for k in ds.ncattrs()
             if k in ("time_coverage_start", "time_coverage_end", "date_created", "platform_ID", "spatial_resolution")}
        out = {"file": path.name, "path": str(path), "globals": g, "vars": {}}

        def decoded_stats(vn):
            if vn not in ds.variables:
                return None
            v = ds.variables[vn]; v.set_auto_maskandscale(False)
            raw = np.asarray(v[...]).reshape(-1)
            unsigned = str(v.getncattr("_Unsigned")).lower() == "true" if "_Unsigned" in v.ncattrs() else False
            if unsigned and raw.dtype == np.int16:
                raw = raw.view(np.uint16)
            sf = float(v.getncattr("scale_factor")) if "scale_factor" in v.ncattrs() else 1.0
            ao = float(v.getncattr("add_offset")) if "add_offset" in v.ncattrs() else 0.0
            arr = raw.astype(np.float64) * sf + ao
            d = {"n": int(arr.size), "unsigned": unsigned, "scale_factor": sf, "add_offset": ao,
                 "attrs": {k: str(v.getncattr(k))[:200] for k in v.ncattrs()}}
            if arr.size:
                d["min"] = float(arr.min()); d["max"] = float(arr.max())
                d["frac_lt_0"] = float(np.mean(arr < 0)); d["frac_gt_20"] = float(np.mean(arr > 20))
                d["quantiles"] = {str(q): float(np.quantile(arr, q)) for q in (0.0, 0.001, 0.01, 0.5, 0.99, 0.999, 1.0)}
            return d

        for vn in ("event_time_offset", "group_time_offset", "flash_time_offset_of_first_event",
                   "flash_time_offset_of_last_event", "group_frame_time_offset",
                   "event_lat", "event_lon", "group_lat", "group_lon", "flash_lat", "flash_lon",
                   "lat_field_of_view_bounds", "lon_field_of_view_bounds", "product_time"):
            out["vars"][vn] = decoded_stats(vn)
        ds.close()
    except Exception as e:
        return {"file": path.name, "error": f"{type(e).__name__}: {e}"}
    tcs, tce, dc = parse_iso(g.get("time_coverage_start")), parse_iso(g.get("time_coverage_end")), parse_iso(g.get("date_created"))

    def diff(a, b):
        return (a - b).total_seconds() if a and b else None
    out["diff_s_minus_tcs_s"] = diff(fn.get("s"), tcs)
    out["diff_e_minus_tce_s"] = diff(fn.get("e"), tce)
    out["diff_c_minus_created_s"] = diff(fn.get("c"), dc)
    if out["vars"].get("product_time") and fn.get("s"):
        pt = datetime(2000, 1, 1, 12, 0, 0, tzinfo=UTC) + timedelta(seconds=out["vars"]["product_time"]["min"])
        out["product_time_minus_filename_s_s"] = (pt - fn["s"]).total_seconds()
    return out


def gap_inventory(objs, expected_cadence_s, label):
    starts = sorted(o["sensing_start"] for o in objs if o["sensing_start"])
    mode_by_start = {}
    for o in objs:
        mode_by_start.setdefault(o["sensing_start"], []).append(o["mode"])
    gaps = []
    if starts and expected_cadence_s == 300:
        # Slot identity = (date, hour, minute) on the M6 minute grid {01,06,...,56}:
        # sensing-start seconds jitter by 0.1 s within a day, so an exact 300-s
        # grid anchored at slot 0 misaligns (observed). Minute identity is exact.
        have = {(s.date(), s.hour, s.minute) for s in starts}
        d0, d1 = starts[0].date(), starts[-1].date()
        cur_d = d0
        while cur_d <= d1:
            for h in range(24):
                for m in (1, 6, 11, 16, 21, 26, 31, 36, 41, 46, 51, 56):
                    t = datetime(cur_d.year, cur_d.month, cur_d.day, h, m, tzinfo=UTC)
                    if starts[0] <= datetime(cur_d.year, cur_d.month, cur_d.day, h, m, 59, tzinfo=UTC) and t <= starts[-1] and (cur_d, h, m) not in have:
                        # only count slots strictly inside [first,last] span by minute
                        if (h, m) >= (starts[0].hour, starts[0].minute) and (cur_d != d1 or (h, m) <= (starts[-1].hour, starts[-1].minute)):
                            gaps.append(t.isoformat())
            cur_d += timedelta(days=1)
    elif starts:
        cur = starts[0]
        have = set(starts)
        while cur <= starts[-1]:
            if cur not in have:
                gaps.append(cur.isoformat())
            cur += timedelta(seconds=expected_cadence_s)
    return {"label": label, "n_objects": len(objs), "n_distinct_sensing_starts": len(set(starts)),
            "first_slot": starts[0].isoformat() if starts else None,
            "last_slot": starts[-1].isoformat() if starts else None,
            "expected_cadence_s": expected_cadence_s,
            "n_expected_in_span": (len(set(starts)) + len(gaps)),
            "enumerated_missing_slots_in_span": gaps,
            "modes": {m: sum(1 for o in objs if o["mode"] == m) for m in sorted({o["mode"] for o in objs})},
            "hours": {h: sum(1 for o in objs if o["sensing_start"] and o["sensing_start"].hour == h)
                      for h in range(24)}}


def cmd_timegap(store: ProbeStore) -> dict:
    fdcc_files = []
    tl = ROOT / "artifacts/goes19-power-minimum-investigation/evidence/external-docs/timeline-samples"
    fdcc_files += sorted(tl.glob("*FDCC*.nc")) + sorted(tl.glob("*FDCF*.nc"))
    onset = ROOT / "artifacts/goes19-power-minimum-investigation/evidence/onset-hourly/G19"
    fdcc_files += sorted(onset.glob("*s20251410001172*")) + sorted(onset.glob("*s2025141180117*"))
    fdcc_files += sorted((ROOT / ".cache/fire/may-2026/files").glob("OR_ABI-L2-FDCC-M6*.nc"))[:2]
    fdcc_files += sorted((ROOT / ".cache/fire/may-2026").glob("OR_ABI-L2-FDCC-M6*.nc"))[:1]
    fdcc_audit = [fdcc_time_check(p) for p in fdcc_files[:10]]
    glm_files = sorted((ROOT / ".cache/glm-audit/files").glob("*.nc"))
    picks = [glm_files[i] for i in (0, len(glm_files) // 4, len(glm_files) // 2, 3 * len(glm_files) // 4, len(glm_files) - 1, 10)]
    glm_audit = [glm_time_check(p) for p in picks]
    # one fresh 2025 GLM file for era spread (slot at 2025-05-21 16:00Z)
    glm_objs = list_prefix("noaa-goes19", "GLM-L2-LCFA/2025/141/16/")
    glm2025 = None
    if glm_objs:
        res = store.resolve(glm_objs[0])
        glm2025 = glm_time_check(Path(res["path"]))
    gaps = {}
    gaps["FDCC_G19_2025-141_DO15day"] = gap_inventory(
        list_prefix("noaa-goes19", "ABI-L2-FDCC/2025/141/"), 300, "FDCC G19 2025-05-21 (5-min cadence)")
    cur_week = {}
    # current week: 2026 doy 347..353 (Dec 19 2026 = doy 353)
    for doy in range(347, 354):
        objs = list_prefix("noaa-goes19", f"ABI-L2-FDCC/2026/{doy:03d}/")
        cur_week[f"2026-{doy:03d}"] = gap_inventory(objs, 300, f"FDCC G19 2026 doy{doy}")
    gaps["FDCC_G19_current_week_2026doy347-353"] = cur_week
    gaps["GLM_G19_2026-145"] = gap_inventory(
        list_prefix("noaa-goes19", "GLM-L2-LCFA/2026/145/"), 20, "GLM G19 2026 doy145 (20-s cadence)")
    return {"fdcc_timestamps": fdcc_audit, "glm_timestamps": glm_audit, "glm_2025_fresh": glm2025,
            "gap_inventories": gaps, "fresh_bytes_downloaded": store.bytes_downloaded}


def cmd_census(store: ProbeStore) -> dict:
    days = [
        ("noaa-goes19", "ABI-L2-FDCC/2025/140/", "FDCC 2025-05-20"),
        ("noaa-goes19", "ABI-L2-FDCC/2025/141/", "FDCC 2025-05-21 DO.15 day"),
        ("noaa-goes19", "ABI-L2-FDCC/2025/142/", "FDCC 2025-05-22"),
        ("noaa-goes19", "ABI-L2-FDCC/2026/145/", "FDCC 2026-05-25"),
        ("noaa-goes19", "ABI-L2-FDCC/2026/353/", "FDCC 2026-12-19 current"),
        ("noaa-goes19", "ABI-L2-RRQPEF/2025/141/", "RRQPE 2025-05-21 DO.15 day"),
        ("noaa-goes19", "ABI-L2-RRQPEF/2026/145/", "RRQPE 2026-05-25"),
        ("noaa-goes19", "GLM-L2-LCFA/2026/145/", "GLM 2026-05-25"),
        ("noaa-goes16", "ABI-L2-FDCF/2019/210/", "FDCF G16 2019-07-29 widening day"),
    ]
    out = {}
    listings = {}
    for bucket, prefix, label in days:
        objs = list_prefix(bucket, prefix)
        listings[label] = objs
        groups: dict = {}
        for o in objs:
            k = (o["sensing_start"].isoformat() if o["sensing_start"] else "?", o["sensing_end"].isoformat() if o["sensing_end"] else "?")
            groups.setdefault(k, []).append(o)
        dups = {str(k): v for k, v in groups.items()
                if len(v) > 1 and len({x["creation"] for x in v}) > 1}
        out[label] = {"bucket": bucket, "prefix": prefix, "n_objects": len(objs),
                      "n_slots": len(groups), "n_dup_slots_distinct_creation": len(dups),
                      "dup_examples": [{kk: vv for kk, vv in x.items() if kk != "sensing_start"}
                                       for v in list(dups.values())[:3] for x in v],
                      "etags_32hex": sum(1 for o in objs if re.fullmatch(r"[0-9a-f]{32}", o["etag"] or "")),
                      "sizes_min_max": [min(o["size"] for o in objs), max(o["size"] for o in objs)] if objs else None}
    # ETag longitudinal: fresh 2026/145 + 2025/141 FDCC vs scout recordings
    scout_dir = ROOT / "artifacts/next-frontiers/evidence/cross-file"
    etag_check = {}
    for label, scout_name in [("FDCC 2026-05-25", "s3_listing_FDCC_2026-145_May25_2026.json"),
                              ("FDCC 2025-05-21 DO.15 day", "s3_listing_FDCC_2025-141_DO15day.json")]:
        sp = scout_dir / scout_name
        if sp.exists() and label in listings:
            scout = {o["key"]: o.get("etag", "").strip('"') for o in json.loads(sp.read_text())}
            fresh = {o["key"]: o["etag"] for o in listings[label]}
            both = sorted(set(scout) & set(fresh))
            etag_check[label] = {"scout_file": scout_name, "n_scout": len(scout), "n_fresh": len(fresh),
                                 "n_overlap_keys": len(both),
                                 "n_etag_changed": sum(1 for k in both if scout[k] != fresh[k]),
                                 "changed_examples": [k for k in both if scout[k] != fresh[k]][:5]}
    # goes-l2plus sample_keys FDCC/RRQPE rows vs fresh listings (2026/353 FDCC listed above)
    sk = ROOT / "artifacts/next-frontiers/evidence/goes-l2plus/sample_keys.tsv"
    sk_rows = []
    fresh_by_key = {o["key"]: o for objs in listings.values() for o in objs}
    if sk.exists():
        lines = sk.read_text().splitlines()
        hdr = lines[0].split("\t")
        for ln in lines[1:]:
            cols = dict(zip(hdr, ln.split("\t")))
            key = cols.get("key", "")
            if key in fresh_by_key:
                sk_rows.append({"key": key, "scout_etag": cols.get("etag", "").strip('"'),
                                "fresh_etag": fresh_by_key[key]["etag"],
                                "etag_match": cols.get("etag", "").strip('"').strip('"') == fresh_by_key[key]["etag"]})
    etag_check["goes-l2plus_sample_keys_overlap"] = sk_rows
    return {"days": out, "etag_longitudinal": etag_check}


def cmd_diagnostics(store: ProbeStore) -> dict:
    jobs = [
        ("TPW/LAP", "before_DO15", "ABI-L2-TPWM/2025/141/16/OR_ABI-L2-TPWM1-M6_G19_s20251411604252_e20251411604309_c20251411605073.nc"),
        ("TPW/LAP", "after_DO15", "ABI-L2-TPWM/2025/141/18/OR_ABI-L2-TPWM1-M6_G19_s20251411805252_e20251411805309_c20251411806124.nc"),
        ("TPW/LAP", "current", "ABI-L2-TPWM/2026/353/18/OR_ABI-L2-TPWM1-M6_G19_s20263531802262_e20263531802319_c20263531802490.nc"),
        ("DSI/LAP", "before_DO15", "ABI-L2-DSIM/2025/141/16/OR_ABI-L2-DSIM1-M6_G19_s20251411603252_e20251411603309_c20251411604075.nc"),
        ("DSI/LAP", "after_DO15", "ABI-L2-DSIM/2025/141/18/OR_ABI-L2-DSIM1-M6_G19_s20251411805252_e20251411805309_c20251411806123.nc"),
        ("DSI/LAP", "current", "ABI-L2-DSIM/2026/353/18/OR_ABI-L2-DSIM1-M6_G19_s20263531800291_e20263531800348_c20263531800547.nc"),
    ]
    out = []
    for fam, era, key in jobs:
        prefix = "/".join(key.split("/")[:-1]) + "/"
        objs = list_prefix("noaa-goes19", prefix)
        m = [o for o in objs if o["key"] == key]
        if not m:
            out.append({"family": fam, "era": era, "key": key, "error": "key not in listing"})
            continue
        res = store.resolve(m[0])
        path = Path(res["path"])
        try:
            diag = generic_oracle(path)
            fp = fingerprint(path)
            fp = {k: fp.get(k) for k in ("spatial_resolution", "hash", "var_set_sha")}
            containers = {}
        except Exception as e:
            diag, fp = {"error": f"{type(e).__name__}: {e}"}, {}
        out.append({"family": fam, "era": era, "key": key, "sha256": res["sha256"],
                    "source": res["source"], "etag_eq_md5": res["etag_eq_md5"],
                    "diagnostic": diag, "fingerprint_summary": fp})
    # SST header-range fingerprint (25 MB objects; range GET only, <=1 MiB each)
    sst = []
    for era, key in [("before_DO15", "ABI-L2-SSTF/2025/141/16/OR_ABI-L2-SSTF-M6_G19_s20251411600208_e20251411659516_c20251411705003.nc"),
                     ("after_DO15", "ABI-L2-SSTF/2025/141/18/OR_ABI-L2-SSTF-M6_G19_s20251411800205_e20251411859514_c20251411904544.nc"),
                     ("current", "ABI-L2-SSTF/2026/353/18/OR_ABI-L2-SSTF-M6_G19_s20263531800215_e20263531859524_c20263531902507.nc")]:
        url = "https://noaa-goes19.s3.amazonaws.com/" + urllib.parse.quote(key)
        req = urllib.request.Request(url, headers={"Range": "bytes=0-1048575"})
        with urllib.request.urlopen(req, timeout=60) as r:
            chunk = r.read()
        hits = sorted(set(re.findall(rb"\d+\.?\d*km at nadir", chunk)))
        sst.append({"era": era, "key": key, "range_bytes_fetched": len(chunk),
                    "spatial_resolution_strings_in_first_MiB": [h.decode() for h in hits]})
    return {"lap_diagnostics": out, "sst_range_header": sst,
            "fresh_bytes_downloaded": store.bytes_downloaded,
            "label": "RESEARCH-ONLY diagnostics; no verdict semantics claimed for TPW/DSI/SST"}


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    store = ProbeStore()
    fns = {"conformance": cmd_conformance, "timegap": cmd_timegap,
           "census": cmd_census, "diagnostics": cmd_diagnostics}
    dest = HERE / "audits_results.json"
    results = json.loads(dest.read_text()) if dest.exists() else {}
    for name in (["conformance", "timegap", "census", "diagnostics"] if mode == "all" else [mode]):
        results[name] = fns[name](store)
        print(f"done {name}: fresh_bytes={store.bytes_downloaded}", flush=True)
    dest.write_text(json.dumps(results, indent=2, default=str))
    print("wrote", dest, "total fresh bytes:", store.bytes_downloaded)


if __name__ == "__main__":
    main()
