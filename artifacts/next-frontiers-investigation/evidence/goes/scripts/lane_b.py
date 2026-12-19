#!/usr/bin/env python3
"""Lane B GOES deep audits. READ-ONLY re production; writes only under evidence/goes/.
Budget: <=60MB downloads total (ledger in data/budget_ledger.jsonl). Full downloads
for small mesoscale files; 32KiB-block range reads for large files.
Usage: run_python.sh lane_b.py <phase>   phases: deep | boundary | census | rrqpef | all
"""
import hashlib, io, json, math, re, sys, urllib.parse, urllib.request, urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path

import h5py
import numpy as np

BASE = Path(__file__).resolve().parent.parent          # evidence/goes
DATA = BASE / "data"
DATA.mkdir(parents=True, exist_ok=True)
BUCKET = "noaa-goes19"
NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
LIMIT = 59_500_000          # DATA bytes cap (full+range); listing XML metered+reported separately (see REPORT)
BUDGET = [0]                # all-network bytes
DATA_BUDGET = [0]           # full+range data bytes (capped)
LEDGER = DATA / "budget_ledger.jsonl"

def load_budget():
    BUDGET[0] = 0; DATA_BUDGET[0] = 0
    if LEDGER.exists():
        for l in LEDGER.read_text().splitlines():
            if not l.strip(): continue
            d = json.loads(l)
            BUDGET[0] += d.get("bytes", 0)
            if d.get("kind") in ("full", "range"): DATA_BUDGET[0] += d.get("bytes", 0)
    return BUDGET[0]

def ledger(kind, key, nbytes, note=""):
    BUDGET[0] += nbytes
    if kind in ("full", "range"): DATA_BUDGET[0] += nbytes
    with LEDGER.open("a") as f:
        f.write(json.dumps({"kind": kind, "key": key, "bytes": nbytes, "cum": BUDGET[0], "cum_data": DATA_BUDGET[0], "note": note}) + "\n")

def url_for(key):
    return f"https://{BUCKET}.s3.amazonaws.com/" + urllib.parse.quote(key)

def http_get(url, timeout=60):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read(), r

def list_keys(prefix, limit=5000):
    out, token = [], None
    while len(out) < limit:
        q = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if token: q["continuation-token"] = token
        url = f"https://{BUCKET}.s3.amazonaws.com/?" + urllib.parse.urlencode(q)
        data, _ = http_get(url, 30); ledger("listing", prefix, len(data))
        root = ET.fromstring(data)
        for e in root.findall(".//s:Contents", NS):
            k = e.findtext("s:Key", "", NS)
            if k.endswith(".nc"):
                out.append({"key": k, "size": int(e.findtext("s:Size", "0", NS)), "etag": e.findtext("s:ETag", "", NS)})
        if root.findtext("s:IsTruncated", "false", NS) != "true": break
        token = root.findtext("s:NextContinuationToken", "", NS)
        if not token: break
    return out

def parse_s_time(key):
    m = re.search(r"_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})", key)
    if not m: return None
    y, doy, hh, mm, ss = map(int, m.groups())
    return datetime(y, 1, 1) + timedelta(days=doy - 1, hours=hh, minutes=mm, seconds=ss)

def pick_in_slot(prefix, slot):
    ks = list_keys(f"{prefix}/{slot}")
    ks.sort(key=lambda x: x["key"])
    return ks[0] if ks else None

def pick_fallback(prefix, slots):
    for s in slots:
        c = pick_in_slot(prefix, s)
        if c: return c, s
    return None, None

class RangeFile(io.RawIOBase):
    BLOCK = 8192
    def __init__(self, key):
        self.key = key; self.url = url_for(key); self.pos = 0; self.cache = {}
        self.bytes_fetched = 0; self.requests = 0
        req = urllib.request.Request(self.url, method="HEAD")
        with urllib.request.urlopen(req, timeout=30) as r:
            self.size = int(r.headers["Content-Length"]); self.etag = r.headers.get("ETag", "")
            self.lastmod = r.headers.get("Last-Modified", "")
    def _block(self, n):
        if n in self.cache: return self.cache[n]
        if DATA_BUDGET[0] > LIMIT: raise RuntimeError("BUDGET_EXCEEDED")
        start = n * self.BLOCK; end = min(self.size, (n + 1) * self.BLOCK) - 1
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        self.bytes_fetched += len(data); self.requests += 1
        ledger("range", self.key, len(data))
        self.cache[n] = data; return data
    def read(self, n=-1):
        if n is None or n < 0: n = self.size - self.pos
        out = bytearray()
        while n > 0 and self.pos < self.size:
            b = self.pos // self.BLOCK; off = self.pos % self.BLOCK
            blk = self._block(b); chunk = blk[off:off + n]; out += chunk; self.pos += len(chunk); n -= len(chunk)
            if not chunk: break
        return bytes(out)
    def readinto(self, b):
        d = self.read(len(b)); b[:len(d)] = d; return len(d)
    def seek(self, off, whence=0):
        if whence == 0: self.pos = off
        elif whence == 1: self.pos += off
        elif whence == 2: self.pos = self.size + off
        return self.pos
    def tell(self): return self.pos
    def seekable(self): return True
    def readable(self): return True
    def flush(self): pass

def dec(v):
    if isinstance(v, bytes):
        try: return v.decode("utf-8")
        except Exception: return v.decode("utf-8", "replace")
    if hasattr(v, "dtype") and v.dtype == object:
        return str(v)[:300]
    if isinstance(v, np.ndarray):
        if v.size == 0: return []
        if v.size == 1:
            return dec(v.reshape(-1)[0])
        if v.size <= 32:
            return [dec(x) for x in v.reshape(-1).tolist()] if v.dtype.kind != "f" else [("NaN" if (isinstance(x, float) and math.isnan(x)) else x) for x in v.reshape(-1).tolist()]
        return f"<array len={v.size} dtype={v.dtype} first={[dec(x) for x in v.reshape(-1)[:3].tolist()]}>"
    if isinstance(v, float) and math.isnan(v): return "NaN"
    if isinstance(v, (np.floating,)): 
        x = float(v); return "NaN" if math.isnan(x) else x
    if isinstance(v, (np.integer,)): return int(v)
    return v

def clean_attrs(obj):
    out = {}
    for k, v in obj.attrs.items():
        if k in ("DIMENSION_LIST", "_Netcdf4Coordinates"): continue
        out[k] = dec(v)
    return out

def read_container(ds):
    try:
        v = ds[()]
        if isinstance(v, np.ndarray) and v.dtype.kind in "SU":
            flat = v.reshape(-1)
            parts = []
            for x in flat.tolist():
                if isinstance(x, bytes): x = x.decode("utf-8", "replace")
                s = str(x).strip("\x00")
                if s: parts.append(s)
            return "\n".join(parts)[:8000]
        if isinstance(v, bytes): return v.decode("utf-8", "replace")[:8000]
        return dec(v)
    except Exception as e:
        return f"<unreadable {e}>"

def inventory(f):
    globals_d = {k: dec(v) for k, v in f.attrs.items()}
    # dynamic container verbatim + null count
    dyn = globals_d.get("algorithm_dynamic_input_data_container")
    dyn_info = None
    if isinstance(dyn, str):
        dyn_info = {"verbatim_head": dyn[:2000], "len": len(dyn), "null_count": dyn.count("null"),
                    "keys_hint": dyn.count(":")}
    datasets = []
    def visitor(name, obj):
        if isinstance(obj, h5py.Dataset):
            e = {"name": name, "shape": list(obj.shape), "dtype": str(obj.dtype), "attrs": clean_attrs(obj)}
            if "container" in name:
                e["container_text"] = read_container(obj)
            elif obj.size <= 32:
                try:
                    v = obj[()]
                    e["value"] = dec(v)
                except Exception as ex:
                    e["value_error"] = str(ex)
            datasets.append(e)
    f.visititems(visitor)
    return globals_d, dyn_info, datasets

def num(x, default=None):
    if isinstance(x, list):
        return num(x[0], default) if len(x) == 1 else default
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return float(x)
    return default

def parse_int_list(s):
    if isinstance(s, list): return [int(x) for x in s]
    if isinstance(s, str):
        return [int(x) for x in re.findall(r"-?\d+", s)]
    return []

def ulp_diff32(a, b):
    """difference in float32 ulps between python floats a,b (via float32 bit patterns, sign-magnitude adjust)"""
    def bits(x):
        u = np.float32(x).view(np.int32)
        return int(u) if u >= 0 else int(-2**31 - u)
    return abs(bits(a) - bits(b))

def percent_tests(f, datasets):
    """For every dataset with percent_* attrs: map flag_meanings->flag_values->attr, test denominators."""
    results = []
    by_name = {d["name"]: d for d in datasets}
    for d in datasets:
        attrs = d["attrs"]
        pct_attrs = {k: v for k, v in attrs.items() if k.startswith("percent_") and k.endswith("_qf") and isinstance(v, (int, float))}
        if not pct_attrs: continue
        if "flag_meanings" not in attrs or "flag_values" not in attrs:
            results.append({"dataset": d["name"], "note": "no flag_meanings/values; percent attrs recorded in inventory", "pct_attrs": pct_attrs})
            continue
        meanings = str(attrs["flag_meanings"]).split() if isinstance(attrs["flag_meanings"], str) else []
        values = parse_int_list(attrs["flag_values"])
        if len(meanings) != len(values):
            # netCDF flag_values may include extra; zip shortest
            n = min(len(meanings), len(values)); meanings, values = meanings[:n], values[:n]
        try:
            grid = f[d["name"]][...]
        except Exception as e:
            results.append({"dataset": d["name"], "error": f"grid read failed {e}"}); continue
        fill = attrs.get("_FillValue")
        total = int(grid.size)
        produced = int(np.count_nonzero(grid != fill)) if fill is not None else total
        hist = {}
        vals, cnts = np.unique(grid, return_counts=True)
        for v, c in zip(vals.tolist(), cnts.tolist()): hist[dec(v) if not isinstance(v, int) else v] = int(c)
        denom_cands = {"total_grid_points": total, "produced_nonfill": produced}
        tests = []
        for meaning, fv in zip(meanings, values):
            attr = f"percent_{meaning}"
            if attr not in pct_attrs: continue
            stored = num(pct_attrs[attr]); count = int(np.count_nonzero(grid == fv))
            cand = {}
            for dn, den in denom_cands.items():
                if den == 0: continue
                frac = Fraction(count, den)
                f32_frac = float(np.float32(count / den)) if den else 0.0
                cand[dn] = {"count": count, "denominator": den, "fraction_count/den": f"{frac.numerator}/{frac.denominator}",
                            "float64": count / den, "ulp32_vs_stored": ulp_diff32(count / den, stored),
                            "diff_vs_stored": (count / den) - stored,
                            "frac100_ulp32": ulp_diff32(count / den * 100.0, stored)}
            tests.append({"meaning": meaning, "flag_value": fv, "attr": attr, "stored": stored, "count": count, "candidates": cand})
        # percent attrs without meaning mapping (e.g. SST invalid_due_to_unprocessed overlap)
        mapped = {t["attr"] for t in tests}
        unmapped = {k: v for k, v in pct_attrs.items() if k not in mapped}
        results.append({"dataset": d["name"], "shape": list(grid.shape), "fill": fill, "total": total, "produced": produced,
                        "histogram": hist, "tests": tests, "unmapped_percent_attrs": unmapped})
    return results

def unpack_stats(f, grid_name, scalars, dqf_name=None):
    """Envelope stats under candidate populations. scalars: dict stat->stored float."""
    ds = f[grid_name]
    attrs = clean_attrs(ds)
    grid = ds[...]
    fill = attrs.get("_FillValue")
    vr = parse_int_list(attrs.get("valid_range")) if "valid_range" in attrs else []
    scale = num(attrs.get("scale_factor"), 1.0); offset = num(attrs.get("add_offset"), 0.0)
    valid = np.ones(grid.shape, dtype=bool)
    if fill is not None: valid &= (grid != fill)
    if len(vr) == 2: valid &= (grid >= vr[0]) & (grid <= vr[1])
    vals_all = grid.astype(np.float64) * scale + offset
    masks = {}
    masks["produced_valid_any_dqf"] = valid
    dqf_hist = {}
    if dqf_name and dqf_name in f:
        dqf = f[dqf_name][...]
        dattrs = clean_attrs(f[dqf_name])
        dvals, dcnts = np.unique(dqf, return_counts=True)
        dqf_hist = {int(v): int(c) for v, c in zip(dvals.tolist(), dcnts.tolist())}
        meanings = str(dattrs.get("flag_meanings", "")).split()
        dvalues = parse_int_list(dattrs.get("flag_values"))
        good_vals = [v for m, v in zip(meanings, dvalues) if m.startswith("good")]
        if good_vals:
            masks["good_only"] = valid & (dqf == good_vals[0])
            if len(dvalues) >= 2:
                masks["good_or_next"] = valid & np.isin(dqf, dvalues[:2])
            if len(dvalues) >= 3:
                masks["good_or_next_two"] = valid & np.isin(dqf, dvalues[:3])
        masks["dqf_nonfill_valid"] = valid & (dqf != dattrs.get("_FillValue"))
    out = {"grid": grid_name, "dqF": dqf_name, "scale_factor": scale, "add_offset": offset, "fill": fill,
           "valid_range_packed": vr, "cell_methods": attrs.get("cell_methods"), "units": attrs.get("units"),
           "dqf_histogram": dqf_hist, "populations": {}}
    for mn, mask in masks.items():
        n = int(np.count_nonzero(mask))
        if n == 0:
            out["populations"][mn] = {"n": 0}; continue
        v = vals_all[mask]
        pmin, pmax = float(v.min()), float(v.max())
        # exact Fraction min/max via packed integer extrema (scale>0 assumed; handle sign)
        packed = grid[mask]
        pk_min, pk_max = int(packed.min()), int(packed.max())
        sf, of = Fraction(scale), Fraction(offset)
        frac_minmax = [str(sf * pk_min + of), str(sf * pk_max + of)] if scale >= 0 else [str(sf * pk_max + of), str(sf * pk_min + of)]
        entry = {"n": n, "min": pmin, "max": pmax, "mean": float(v.mean()),
                 "std_pop_ddof0": float(v.std(ddof=0)), "std_samp_ddof1": float(v.std(ddof=1)) if n > 1 else None,
                 "exact_fraction_minmax": frac_minmax, "packed_min": pk_min, "packed_max": pk_max}
        # diffs vs stored scalars (keys: min,max,mean,std)
        diffs = {}
        for k, rec in (("min", pmin), ("max", pmax), ("mean", entry["mean"]), ("std", entry["std_pop_ddof0"])):
            if k in scalars and isinstance(scalars[k], (int, float)):
                diffs[k] = {"stored": float(scalars[k]), "recomputed": rec, "diff": rec - float(scalars[k]),
                            "ulp32": ulp_diff32(rec, float(scalars[k]))}
        if "std" in scalars and isinstance(scalars["std"], (int, float)) and entry["std_samp_ddof1"] is not None:
            diffs["std_samp"] = {"stored": float(scalars["std"]), "recomputed": entry["std_samp_ddof1"],
                                 "diff": entry["std_samp_ddof1"] - float(scalars["std"]), "ulp32": ulp_diff32(entry["std_samp_ddof1"], float(scalars["std"]))}
        entry["diffs_vs_stored"] = diffs
        out["populations"][mn] = entry
    return out

def scalar_map(datasets):
    m = {}
    for d in datasets:
        if "value" in d and isinstance(d["value"], (int, float)):
            m[d["name"]] = d["value"]
    return m

def probe_full_download(key):
    url = url_for(key)
    data, resp = http_get(url, 90)
    ledger("full", key, len(data))
    sha = hashlib.sha256(data).hexdigest()
    etag = resp.headers.get("ETag", "")
    f = h5py.File(io.BytesIO(data), "r")
    try:
        globals_d, dyn_info, datasets = inventory(f)
        sm = scalar_map(datasets)
        pct = percent_tests(f, datasets)
        extra = {"scalars": sm}
        return f, data, sha, etag, globals_d, dyn_info, datasets, pct, extra
    except Exception:
        f.close(); raise

def probe_range(key, read_grid_names=None):
    rf = RangeFile(key)
    f = h5py.File(rf, "r")
    dname = None
    try:
        globals_d, dyn_info, datasets = inventory(f)
        sm = scalar_map(datasets)
        pct = []
        if read_grid_names:
            # read only named grids (percent QA grids) via range file
            sub = [d for d in datasets if d["name"] in read_grid_names]
            pct = percent_tests(f, sub)
        dname = {"bytes_fetched": rf.bytes_fetched, "requests": rf.requests}
        return globals_d, dyn_info, datasets, pct, sm, rf, dname
    finally:
        f.close()

def pick_smallest_in_slot(prefix, slot):
    ks = list_keys(f"{prefix}/{slot}")
    if not ks: return None
    return min(ks, key=lambda x: x["size"])

def probe_range_pixels(key, short=None, do_percent=True, do_envelope=True):
    """Range-open; inventory + percent tests (reads QA grids) + envelope (reads primary grid).
    Returns dict with record fields; sha256=None (ETag provenance)."""
    rf = RangeFile(key)
    f = h5py.File(rf, "r")
    try:
        globals_d, dyn_info, datasets = inventory(f)
        sm = scalar_map(datasets)
        pct = percent_tests(f, datasets) if do_percent else []
        env = envelope_block(f, short, datasets) if (do_envelope and short) else []
        acm_extra = {}
        if short == "ACMM" and "ACM" in f:
            g = f["ACM"][...]; a = clean_attrs(f["ACM"])
            vals, cnts = np.unique(g, return_counts=True)
            acm_extra = {"ACM_histogram": {int(v): int(c) for v, c in zip(vals.tolist(), cnts.tolist())},
                         "ACM_attrs": {k: a.get(k) for k in ("flag_values", "flag_meanings", "valid_range", "_FillValue", "cell_methods", "long_name") if k in a}}
        sha = None
        if rf.bytes_fetched >= rf.size and len(rf.cache) * rf.BLOCK >= rf.size:
            try:
                buf = b"".join(rf.cache[i] for i in range((rf.size + rf.BLOCK - 1) // rf.BLOCK))[:rf.size]
                if len(buf) == rf.size: sha = hashlib.sha256(buf).hexdigest()
            except Exception:
                sha = None
        out = {"globals": globals_d, "dynamic_container_info": dyn_info, "datasets": datasets, "percent_tests": pct,
               "scalars": sm, "envelope": env, "etag_head": rf.etag, "sha256": sha,
               "bytes_fetched_range": rf.bytes_fetched, "range_requests": rf.requests}
        out.update(acm_extra)
        return out
    finally:
        f.close()

def file_record(product, prefix, era, cand, method, sha, etag, globals_d, dyn_info, datasets, pct, extra=None, slot=None):
    rec = {"product": product, "prefix": prefix, "era": era, "slot": slot, "key": cand["key"] if cand else None,
           "size": cand["size"] if cand else None, "etag_listing": cand.get("etag") if cand else None,
           "etag": etag, "sha256": sha, "method": method, "s_time": str(parse_s_time(cand["key"])) if cand and parse_s_time(cand["key"]) else None,
           "spatial_resolution": globals_d.get("spatial_resolution") if globals_d else None,
           "globals": globals_d, "dynamic_container_info": dyn_info, "datasets": datasets,
           "percent_tests": pct}
    if extra: rec.update(extra)
    return rec

# ---------- product mappings for envelope stats ----------
ENVELOPE = {
    "ACHAM": [("HT", "minimum_cloud_top_height", "maximum_cloud_top_height", "mean_cloud_top_height", "std_dev_cloud_top_height", "DQF")],
    "ACHA2KMM": [("HT", "minimum_cloud_top_height", "maximum_cloud_top_height", "mean_cloud_top_height", "std_dev_cloud_top_height", "DQF")],
    "ACHTM": [("TEMP", "minimum_cloud_top_temperature", "maximum_cloud_top_temperature", "mean_cloud_top_temperature", "std_dev_cloud_top_temperature", "DQF")],
    "ACHP2KMM": [("PRES", "minimum_cloud_top_pressure", "maximum_cloud_top_pressure", "mean_cloud_top_pressure", "std_dev_cloud_top_pressure", "DQF")],
    "CTPC": [("PRES", "minimum_cloud_top_pressure", "maximum_cloud_top_pressure", "mean_cloud_top_pressure", "std_dev_cloud_top_pressure", "DQF")],
    "TPWM": [("TPW", "minimum_total_precipitable_water", "maximum_total_precipitable_water", "mean_total_precipitable_water", "standard_deviation_total_precipitable_water", "DQF_Overall")],
    "DSIM": [("CAPE", "minimum_CAPE", "maximum_CAPE", "mean_CAPE", "standard_deviation_CAPE", "DQF_Overall"),
             ("KI", "minimum_k_index", "maximum_k_index", "mean_k_index", "standard_deviation_k_index", "DQF_Overall"),
             ("LI", "minimum_lifted_index", "maximum_lifted_index", "mean_lifted_index", "standard_deviation_lifted_index", "DQF_Overall"),
             ("SI", "minimum_showalter_index", "maximum_showalter_index", "mean_showalter_index", "standard_deviation_showalter_index", "DQF_Overall"),
             ("TT", "minimum_total_totals_index", "maximum_total_totals_index", "mean_total_totals_index", "standard_deviation_total_totals_index", "DQF_Overall")],
}

def envelope_block(f, prefix_short, datasets):
    sm = scalar_map(datasets)
    out = []
    for (grid, kmin, kmax, kmean, kstd, dqf) in ENVELOPE.get(prefix_short, []):
        if grid not in f: 
            out.append({"grid": grid, "error": "absent"}); continue
        scalars = {}
        if kmin in sm: scalars["min"] = sm[kmin]
        if kmax in sm: scalars["max"] = sm[kmax]
        if kmean in sm: scalars["mean"] = sm[kmean]
        if kstd in sm: scalars["std"] = sm[kstd]
        st = unpack_stats(f, grid, scalars, dqf_name=dqf)
        st["scalar_names"] = {"min": kmin, "max": kmax, "mean": kmean, "std": kstd}
        # count scalars candidates
        out.append(st)
    return out

def deep_phase():
    print("budget start", load_budget(), flush=True)
    products = [  # (label, prefix, short)
        ("ACM", "ABI-L2-ACMM", "ACMM"),
        ("ACHA", "ABI-L2-ACHAM", "ACHAM"),
        ("ACHA2KM", "ABI-L2-ACHA2KMM", "ACHA2KMM"),
        ("ACHT", "ABI-L2-ACHTM", "ACHTM"),
        ("ACHP2KM", "ABI-L2-ACHP2KMM", "ACHP2KMM"),
        ("CTP", "ABI-L2-CTPC", "CTPC"),
        ("TPW", "ABI-L2-TPWM", "TPWM"),
        ("DSI", "ABI-L2-DSIM", "DSIM"),
        ("LVMP", "ABI-L2-LVMPM", "LVMPM"),
        ("LVTP", "ABI-L2-LVTPM", "LVTPM"),
    ]
    pre_slots = ["2025/090/12", "2025/090/18", "2025/120/12", "2025/120/18"]
    cur_slots = ["2026/300/12", "2026/300/18", "2026/320/12", "2026/320/18", "2026/340/12", "2026/340/18"]
    all_recs = []
    for label, prefix, short in products:
        recs = []
        frames = [(f"pre_{s}", s, f"pre-DO15 {s}") for s in pre_slots] + [(f"current_{s}", s, f"current {s}") for s in cur_slots]
        # boundary pair inserted later by boundary phase; here add two boundary slots (16Z/18Z on 141) as boundary-week stratum,
        # but boundary phase will pinpoint exact times and may replace/add records flagged boundary_pair.
        frames += [("boundary_2025/141/16", "2025/141/16", "boundary-week 2025-05-21 16Z"), ("boundary_2025/141/18", "2025/141/18", "boundary-week 2025-05-21 18Z")]
        for tag, slot, era in frames:
            if BUDGET[0] > LIMIT - 2_000_000:
                print("BUDGET STOP", label, slot, flush=True); break
            cand = pick_in_slot(prefix, slot)
            if not cand:
                recs.append({"product": label, "prefix": prefix, "era": era, "slot": slot, "ok": False, "error": "no file in slot"})
                print("MISS", label, slot, flush=True); continue
            try:
                f, data, sha, etag, globals_d, dyn_info, datasets, pct, extra = probe_full_download(cand["key"])
                try:
                    env = envelope_block(f, short, datasets)
                    # ACM histogram scalars check
                    acm_extra = {}
                    if short == "ACMM" and "ACM" in f:
                        g = f["ACM"][...]; a = clean_attrs(f["ACM"])
                        vals, cnts = np.unique(g, return_counts=True)
                        acm_extra = {"ACM_histogram": {int(v): int(c) for v, c in zip(vals.tolist(), cnts.tolist())},
                                     "ACM_attrs": {k: a.get(k) for k in ("flag_values", "flag_meanings", "valid_range", "_FillValue", "cell_methods", "long_name") if k in a}}
                    rec = file_record(label, prefix, era, cand, "full_download", sha, etag, globals_d, dyn_info, datasets, pct, extra, slot)
                    rec["envelope"] = env; rec.update(acm_extra); rec["ok"] = True
                    recs.append(rec)
                    print("OK", label, slot, cand["size"], "cumMB", round(BUDGET[0]/1e6, 2), flush=True)
                finally:
                    f.close()
            except Exception as e:
                recs.append({"product": label, "prefix": prefix, "era": era, "slot": slot, "key": cand["key"], "size": cand["size"], "etag_listing": cand.get("etag"), "ok": False, "error": f"{type(e).__name__}: {e}"[:400]})
                print("ERR", label, slot, e, flush=True)
        all_recs.extend(recs)
        (DATA / "deep_records.json").write_text(json.dumps(all_recs, indent=1, default=str))
    print("deep done budget", BUDGET[0])

def deep2_phase():
    """Retry failed deep products (ACHA/ACHA2KM/ACHP2KM/CTP/TPW/DSI) via range-pixel reads,
    smallest-in-slot selection; boundary stratum = precise DO.15 pinpoint pair.
    Also tops up successful products (ACM/ACHT/LVMP/LVTP) with 2 pre-DO15 2025/130 files
    (their 2025/090 slots were empty and deep-record count was 10)."""
    print("budget start", load_budget(), flush=True)
    # ordered cheapest-first under remaining budget; ok4 top-up dropped (boundary pinpoint files bring them to 12)
    failed6 = [("TPW", "ABI-L2-TPWM", "TPWM"), ("DSI", "ABI-L2-DSIM", "DSIM"),
               ("ACHA", "ABI-L2-ACHAM", "ACHAM"), ("CTP", "ABI-L2-CTPC", "CTPC"),
               ("ACHA2KM", "ABI-L2-ACHA2KMM", "ACHA2KMM"), ("ACHP2KM", "ABI-L2-ACHP2KMM", "ACHP2KMM")]
    ok4 = []
    pre_slots = ["2025/120/12", "2025/120/18", "2025/130/12", "2025/130/18"]
    cur_slots = ["2026/300/12", "2026/300/18", "2026/320/12", "2026/320/18", "2026/340/12", "2026/340/18"]
    recs = []
    def do_range(label, prefix, short, era, cand, slot):
        if not cand:
            return {"product": label, "prefix": prefix, "era": era, "slot": slot, "ok": False, "error": "no file in slot"}
        try:
            r = probe_range_pixels(cand["key"], short=short)
            rec = {"product": label, "prefix": prefix, "era": era, "slot": slot, "key": cand["key"], "size": cand["size"],
                   "etag_listing": cand.get("etag"), "etag": r.pop("etag_head"), "sha256": None,
                   "method": "range_pixels_8k", "s_time": str(parse_s_time(cand["key"])),
                   "spatial_resolution": r["globals"].get("spatial_resolution"), "ok": True}
            rec.update(r)
            print("DEEP2 OK", label, era, slot, cand["size"], "cumMB", round(BUDGET[0]/1e6, 2), flush=True)
            return rec
        except Exception as e:
            print("DEEP2 ERR", label, era, slot, e, flush=True)
            return {"product": label, "prefix": prefix, "era": era, "slot": slot, "key": cand["key"], "size": cand["size"],
                    "etag_listing": cand.get("etag"), "ok": False, "error": f"{type(e).__name__}: {e}"[:400]}
    for label, prefix, short in failed6:
        for slot in pre_slots:
            recs.append(do_range(label, prefix, short, f"pre-DO15 {slot}", pick_smallest_in_slot(prefix, slot), slot))
            (DATA / "deep2_records.json").write_text(json.dumps(recs, indent=1, default=str))
        # precise boundary pair
        before, after, _ = boundary_candidates(prefix)
        recs.append(do_range(label, prefix, short, "boundary_pair_before_17:01Z", before, "2025/141"))
        (DATA / "deep2_records.json").write_text(json.dumps(recs, indent=1, default=str))
        recs.append(do_range(label, prefix, short, "boundary_pair_after_17:31Z", after, "2025/141"))
        (DATA / "deep2_records.json").write_text(json.dumps(recs, indent=1, default=str))
        for slot in cur_slots:
            recs.append(do_range(label, prefix, short, f"current {slot}", pick_smallest_in_slot(prefix, slot), slot))
            (DATA / "deep2_records.json").write_text(json.dumps(recs, indent=1, default=str))
    for label, prefix, short in ok4:
        for slot in ["2025/130/12", "2025/130/18"]:
            recs.append(do_range(label, prefix, short, f"pre-DO15 topup {slot}", pick_smallest_in_slot(prefix, slot), slot))
            (DATA / "deep2_records.json").write_text(json.dumps(recs, indent=1, default=str))
    print("deep2 done budget", BUDGET[0])

def deep2b_phase():
    """Missing items after deep2 budget stop: ACHP2KM (12), ACHA2KM current x5, TPW boundary_after retry (connection reset)."""
    print("budget start total/data", load_budget(), DATA_BUDGET[0], flush=True)
    recs = []
    if (DATA / "deep2b_records.json").exists():
        recs = json.loads((DATA / "deep2b_records.json").read_text())
    def do_range(label, prefix, short, era, cand, slot):
        if not cand:
            return {"product": label, "prefix": prefix, "era": era, "slot": slot, "ok": False, "error": "no file"}
        try:
            r = probe_range_pixels(cand["key"], short=short)
            rec = {"product": label, "prefix": prefix, "era": era, "slot": slot, "key": cand["key"], "size": cand["size"],
                   "etag_listing": cand.get("etag"), "etag": r.pop("etag_head"), "sha256": None,
                   "method": "range_pixels_8k", "s_time": str(parse_s_time(cand["key"])),
                   "spatial_resolution": r["globals"].get("spatial_resolution"), "ok": True}
            rec.update(r)
            print("DEEP2B OK", label, era, cand["size"], "dataMB", round(DATA_BUDGET[0]/1e6, 2), flush=True)
            return rec
        except Exception as e:
            print("DEEP2B ERR", label, era, e, flush=True)
            return {"product": label, "prefix": prefix, "era": era, "slot": slot, "key": cand["key"], "size": cand["size"],
                    "etag_listing": cand.get("etag"), "ok": False, "error": f"{type(e).__name__}: {e}"[:400]}
    def save():
        (DATA / "deep2b_records.json").write_text(json.dumps(recs, indent=1, default=str))
    # TPW boundary after retry (pinpoint recomputed; listings for TPWM hours are small)
    before, after, _ = boundary_candidates("ABI-L2-TPWM")
    recs.append(do_range("TPW", "ABI-L2-TPWM", "TPWM", "boundary_pair_after_17:31Z_retry", after, "2025/141")); save()
    # ACHA2KM missing current
    for slot in ["2026/300/18", "2026/320/12", "2026/320/18", "2026/340/12", "2026/340/18"]:
        recs.append(do_range("ACHA2KM", "ABI-L2-ACHA2KMM", "ACHA2KMM", f"current {slot}", pick_smallest_in_slot("ABI-L2-ACHA2KMM", slot), slot)); save()
    # ACHP2KM full 12
    for slot in ["2025/120/12", "2025/120/18", "2025/130/12", "2025/130/18"]:
        recs.append(do_range("ACHP2KM", "ABI-L2-ACHP2KMM", "ACHP2KMM", f"pre-DO15 {slot}", pick_smallest_in_slot("ABI-L2-ACHP2KMM", slot), slot)); save()
    b, a, _ = boundary_candidates("ABI-L2-ACHP2KMM")
    recs.append(do_range("ACHP2KM", "ABI-L2-ACHP2KMM", "ACHP2KMM", "boundary_pair_before_17:01Z", b, "2025/141")); save()
    recs.append(do_range("ACHP2KM", "ABI-L2-ACHP2KMM", "ACHP2KMM", "boundary_pair_after_17:31Z", a, "2025/141")); save()
    for slot in ["2026/300/12", "2026/300/18", "2026/320/12", "2026/320/18", "2026/340/12", "2026/340/18"]:
        recs.append(do_range("ACHP2KM", "ABI-L2-ACHP2KMM", "ACHP2KMM", f"current {slot}", pick_smallest_in_slot("ABI-L2-ACHP2KMM", slot), slot)); save()
    print("deep2b done total/data", BUDGET[0], DATA_BUDGET[0])

def acht_phase():
    """ACHT envelope re-read (TEMP grid) for 4 era keys: boundary pair + pre120/12 + current340/18 (keys from prior records; no new listings)."""
    print("budget data start", load_budget(), DATA_BUDGET[0], flush=True)
    deep = json.loads((DATA / "deep_records.json").read_text())
    bp = json.loads((DATA / "boundary_pairs.json").read_text())
    acht_bp = [p for p in bp["pairs"] if p["product"] == "ACHT"][0]
    keys = [("boundary_pair_before", acht_bp["before"]["key"], acht_bp["before"]["size"], acht_bp["before"]["etag_listing"]),
            ("boundary_pair_after", acht_bp["after"]["key"], acht_bp["after"]["size"], acht_bp["after"]["etag_listing"])]
    for era_sub in ("2025/120/12", "2026/340/18"):
        for x in deep:
            if x.get("product") == "ACHT" and x.get("ok") and era_sub in (x.get("era") or ""):
                keys.append((f"deep {x['era']}", x["key"], x["size"], x.get("etag_listing"))); break
    recs = []
    for era, key, size, etag in keys:
        try:
            r = probe_range_pixels(key, short="ACHTM")
            rec = {"product": "ACHT", "prefix": "ABI-L2-ACHTM", "era": era, "key": key, "size": size, "etag_listing": etag,
                   "etag": r.pop("etag_head"), "method": "range_pixels_8k_acht_reread", "s_time": str(parse_s_time(key)),
                   "spatial_resolution": r["globals"].get("spatial_resolution"), "ok": True}
            rec.update(r); recs.append(rec)
            print("ACHT OK", era, size, "dataMB", round(DATA_BUDGET[0]/1e6, 2), flush=True)
        except Exception as e:
            recs.append({"product": "ACHT", "era": era, "key": key, "ok": False, "error": str(e)[:300]})
            print("ACHT ERR", era, e, flush=True)
        (DATA / "acht_reread_records.json").write_text(json.dumps(recs, indent=1, default=str))
    print("acht done data", DATA_BUDGET[0])

def boundary_candidates(prefix):
    ks = []
    for hh in ("15", "16", "17", "18", "19"):
        ks.extend(list_keys(f"{prefix}/2025/141/{hh}"))
    ks = [k for k in ks if parse_s_time(k["key"])]
    ks.sort(key=lambda x: parse_s_time(x["key"]))
    pre_cut = datetime(2025, 5, 21, 17, 1)
    post_cut = datetime(2025, 5, 21, 17, 31)
    before = [k for k in ks if parse_s_time(k["key"]) < pre_cut]
    after = [k for k in ks if parse_s_time(k["key"]) > post_cut]
    return (before[-1] if before else None, after[0] if after else None, ks)

def boundary_phase():
    print("budget start", load_budget(), flush=True)
    # failed6 boundary pairs are already in deep2_records (range_pixels); this phase covers the rest + SST.
    targets = [
        ("ACM", "ABI-L2-ACMM", "ACMM"), ("ACHT", "ABI-L2-ACHTM", "ACHTM"),
        ("LVMP", "ABI-L2-LVMPM", "LVMPM"), ("LVTP", "ABI-L2-LVTPM", "LVTPM"), ("SST", "ABI-L2-SSTF", "SSTF"),
    ]
    out = {"pairs": []}
    for label, prefix, short in targets:
        before, after, allks = boundary_candidates(prefix)
        pair = {"product": label, "prefix": prefix, "before": None, "after": None,
                "n_candidates_day141_15_19h": len(allks)}
        for side, cand in (("before", before), ("after", after)):
            if not cand:
                pair[side] = {"ok": False, "error": "no candidate"}; continue
            entry = {"key": cand["key"], "size": cand["size"], "etag_listing": cand["etag"], "s_time": str(parse_s_time(cand["key"]))}
            try:
                if label == "SST":
                    globals_d, dyn_info, datasets, pct, sm, rf, rn = probe_range(cand["key"])
                    entry.update({"ok": True, "method": "range_header_32k", "sha256": None, "etag_head": rf.etag,
                                  "bytes_fetched_range": rn["bytes_fetched"], "spatial_resolution": globals_d.get("spatial_resolution"),
                                  "globals": globals_d, "dynamic_container_info": dyn_info, "datasets": datasets, "scalars": sm})
                else:
                    r = probe_range_pixels(cand["key"], short=short)
                    entry.update({"ok": True, "method": "range_pixels_8k", "sha256": None, "etag": r.pop("etag_head"),
                                  "spatial_resolution": r["globals"].get("spatial_resolution"), "globals": r["globals"],
                                  "dynamic_container_info": r["dynamic_container_info"], "datasets": r["datasets"],
                                  "percent_tests": r["percent_tests"], "scalars": r["scalars"], "envelope": r["envelope"],
                                  "bytes_fetched_range": r.get("bytes_fetched_range")})
                    for k in ("ACM_histogram", "ACM_attrs"):
                        if k in r: entry[k] = r[k]
            except Exception as e:
                entry.update({"ok": False, "error": f"{type(e).__name__}: {e}"[:400]})
            pair[side] = entry
            print("BOUND", label, side, entry.get("key", "")[-70:], "cumMB", round(BUDGET[0]/1e6, 2), flush=True)
        out["pairs"].append(pair)
        (DATA / "boundary_pairs.json").write_text(json.dumps(out, indent=1, default=str))
    print("boundary done", BUDGET[0])

CENSUS = [  # label, prefix, mode -- ordered small-first; all range-read (8k blocks), 1 current file each (SST via boundary pair + 1 here if budget)
    ("ADP", "ABI-L2-ADPM", "range"),
    ("ACTP", "ABI-L2-ACTPM", "range"),
    ("LST", "ABI-L2-LSTM", "range"),
    ("FSC", "ABI-L2-FSCM", "range"),
    ("CMIP", "ABI-L2-CMIPM", "range"),
    ("RadC", "ABI-L1b-RadM", "range"),
    ("LSA", "ABI-L2-LSAM", "range"),
    ("BRF", "ABI-L2-BRFM", "range"),
    ("DMW", "ABI-L2-DMWM", "range"),
    ("CPS", "ABI-L2-CPSM", "range"),
    ("AOD", "ABI-L2-AODC", "range"),
    ("COD", "ABI-L2-CODC", "range"),
    ("MCMIP", "ABI-L2-MCMIPM", "range"),
    ("AICE", "ABI-L2-AICEF", "range"),
    ("AITA", "ABI-L2-AITAF", "range"),
    ("SRB", "ABI-L2-DSRF", "range"),
    # SST census via boundary pair (2 range headers) - overlap declared; SRB-PAR/RSR same alg container per scout, DSR representative
]

def census_phase():
    print("budget start", load_budget(), flush=True)
    slots = [("current 2026/340/18", ["2026/340/18", "2026/340/12", "2026/353/18"])]
    recs = []
    for label, prefix, mode in CENSUS:
        for era, slotlist in slots:
            # SST: current 1 + pre 1 range (boundary pair separate)
            if DATA_BUDGET[0] > LIMIT - 1_500_000:
                print("BUDGET STOP census", label, flush=True); break
            cand, slot = pick_fallback(prefix, slotlist)
            if not cand:
                recs.append({"product": label, "prefix": prefix, "era": era, "ok": False, "error": "no file in slots", "slots_tried": slotlist})
                print("CENSUS MISS", label, era, flush=True); continue
            try:
                if cand["size"] > 2_000_000:
                    # header only for large files (QA grid reads would burn MBs); percent test deferred, declared
                    globals_d, dyn_info, datasets, pct, sm, rf, rn = probe_range(cand["key"])
                    rec = file_record(label, prefix, era, cand, "range_header_8k", None, rf.etag, globals_d, dyn_info, datasets, pct, {"scalars": sm}, slot)
                    rec["bytes_fetched_range"] = rn["bytes_fetched"]; rec["ok"] = True; recs.append(rec)
                else:
                    r = probe_range_pixels(cand["key"], short=None, do_percent=True, do_envelope=False)
                    rec = file_record(label, prefix, era, cand, "range_pixels_8k", None, r.pop("etag_head"), r["globals"], r["dynamic_container_info"], r["datasets"], r["percent_tests"], {"scalars": r["scalars"]}, slot)
                    rec["bytes_fetched_range"] = r.get("bytes_fetched_range"); rec["ok"] = True; recs.append(rec)
                print("CENSUS OK", label, era, mode, cand["size"], "cumMB", round(BUDGET[0]/1e6, 2), flush=True)
            except Exception as e:
                recs.append({"product": label, "prefix": prefix, "era": era, "key": cand["key"], "size": cand["size"], "etag_listing": cand.get("etag"), "ok": False, "error": f"{type(e).__name__}: {e}"[:400]})
                print("CENSUS ERR", label, era, e, flush=True)
            (DATA / "census_records.json").write_text(json.dumps(recs, indent=1, default=str))
    # SRB extra already 3 prefixes; print done
    print("census done", BUDGET[0])

def rrqpef_phase():
    print("budget start", load_budget(), flush=True)
    days = {}
    present_files = []
    for doy in range(335, 366):
        ks = list_keys(f"ABI-L2-RRQPEF/2026/{doy:03d}")
        by_hour = {}
        for k in ks:
            hh = k["key"].split("/")[3] if len(k["key"].split("/")) > 3 else "?"
            by_hour[hh] = by_hour.get(hh, 0) + 1
        days[f"2026/{doy:03d}"] = {"count": len(ks), "by_hour": by_hour, "first_keys": [k["key"] for k in ks[:2]]}
        present_files.extend(ks)
        print("RRQPEF day", doy, len(ks), flush=True)
    # also spot-check adjacent months for context: last present day search Oct/Nov 2026 sample days
    context = {}
    for doy in (300, 320, 334):
        ks = list_keys(f"ABI-L2-RRQPEF/2026/{doy:03d}")
        context[f"2026/{doy:03d}"] = {"count": len(ks)}
    out = {"dec2026_by_day": days, "context_days": context, "samples": []}
    # if present in Dec, sample 2 files scalar check
    dec_files = [k for k in present_files]
    if dec_files:
        for cand in [dec_files[0], dec_files[-1]]:
            try:
                globals_d, dyn_info, datasets, pct, sm, rf, rn = probe_range(cand["key"])
                out["samples"].append({"key": cand["key"], "size": cand["size"], "etag": cand["etag"], "head_etag": rf.etag,
                                       "sha256": None, "method": "range_header_32k", "bytes_fetched": rn["bytes_fetched"],
                                       "spatial_resolution": globals_d.get("spatial_resolution"), "scalars": sm,
                                       "globals_keys": sorted(globals_d.keys())})
            except Exception as e:
                out["samples"].append({"key": cand["key"], "ok": False, "error": str(e)[:300]})
    (DATA / "rrqpef_listing.json").write_text(json.dumps(out, indent=1, default=str))
    print("rrqpef done", BUDGET[0], "dec files", len(dec_files))

if __name__ == "__main__":
    phase = sys.argv[1] if len(sys.argv) > 1 else "deep"
    load_budget()
    print("starting budget MB", BUDGET[0] / 1e6, "phase", phase, flush=True)
    if phase in ("deep", "all"): deep_phase()
    if phase == "deep2": deep2_phase()
    if phase == "deep2b": deep2b_phase()
    if phase == "acht": acht_phase()
    if phase in ("boundary", "all"): boundary_phase()
    if phase in ("census", "all"): census_phase()
    if phase in ("rrqpef", "all"): rrqpef_phase()
    print("FINAL budget bytes", BUDGET[0])
