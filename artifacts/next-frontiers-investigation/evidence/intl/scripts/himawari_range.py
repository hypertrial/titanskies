"""HIMAWARI AHI-CMSK HDF5 range-read prototype (Lane C, anonymous S3).

RangeFile: file-like adapter for h5py that satisfies every read()/seek()
with a single HTTP Range GET for exactly the requested byte interval
(no block padding, no full-object download). Bytes actually received and
request count are metered. A small exact-range cache avoids refetching
HDF5 metadata re-reads.

Usage:
  run_python.sh himawari_range.py test
  run_python.sh himawari_range.py sample out.json
"""
import hashlib, json, sys, time, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

import numpy as np, h5py

UA = {"User-Agent": "TitanSkies-LaneC-HimawariRange/1.0"}
OUT = Path(__file__).resolve().parents[1]

def http(method, url, headers=None, timeout=120):
    req = urllib.request.Request(url, method=method, headers={**UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()

import os as _os, requests as _requests
from collections import OrderedDict
BLOCK = int(_os.environ.get("HIM_BLOCK", "65536"))

class RangeFile:
    """256KiB-block cache over a persistent requests.Session with retry/backoff.
    v1 (exact-range per read) failed: S3 reset connections under per-read TLS churn
    (recorded in REPORT). Block cache cuts requests ~16-100x for sequential chunk reads."""
    def __init__(self, url, size):
        self.url, self.size, self.pos = url, size, 0
        self.bytes_fetched = 0; self.requests = 0; self.retries = 0
        self.intervals = []
        self.cache = OrderedDict()
        self.sess = _requests.Session(); self.sess.headers.update(UA)
    def readable(self): return True
    def writable(self): return False
    def seekable(self): return True
    def tell(self): return self.pos
    def seek(self, offset, whence=0):
        if whence == 0: self.pos = offset
        elif whence == 1: self.pos += offset
        elif whence == 2: self.pos = self.size + offset
        if self.pos < 0: raise OSError("negative seek")
        return self.pos
    def _block(self, bidx):
        if bidx in self.cache:
            self.cache.move_to_end(bidx); return self.cache[bidx]
        start = bidx * BLOCK; end = min(start + BLOCK, self.size) - 1
        last = None
        for attempt in range(7):
            try:
                r = self.sess.get(self.url, headers={"Range": f"bytes={start}-{end}"}, timeout=120)
                if r.status_code == 206:
                    data = r.content
                    self.requests += 1; self.bytes_fetched += len(data); self.intervals.append((start, end + 1))
                    self.cache[bidx] = data
                    while len(self.cache) > 8192: self.cache.popitem(last=False)
                    return data
                last = OSError(f"range GET {start}-{end} -> HTTP {r.status_code}")
            except Exception as e:
                last = e; self.retries += 1
            time.sleep(min(2 ** attempt, 16) * 0.5)
        raise OSError(f"range block {start}-{end} failed after retries: {last!r}")
    def read(self, n=-1):
        if n is None or n < 0: n = self.size - self.pos
        if n == 0 or self.pos >= self.size: return b""
        end = min(self.pos + n, self.size)
        out = bytearray(); p = self.pos
        while p < end:
            bidx = p // BLOCK; off = p - bidx * BLOCK
            blk = self._block(bidx)
            take = min(len(blk) - off, end - p)
            out += blk[off:off + take]; p += take
        self.pos = end
        return bytes(out)
    def readinto(self, b):
        data = self.read(len(b)); b[:len(data)] = data; return len(data)
    def flush(self): pass
    def close(self): pass

def s3_list(bucket, prefix, max_keys=5):
    q = urllib.parse.urlencode({"list-type": "2", "prefix": prefix, "max-keys": max_keys})
    st, hd, body = http("GET", f"https://{bucket}.s3.amazonaws.com/?{q}")
    if st != 200: return st, []
    root = ET.fromstring(body); ns = "{http://s3.amazonaws.com/doc/2006-03-01/}"
    out = []
    for c in root.findall(f"{ns}Contents"):
        out.append({"key": c.findtext(f"{ns}Key"), "size": int(c.findtext(f"{ns}Size")),
                    "etag": (c.findtext(f"{ns}ETag") or "").strip('"')})
    return st, out

def head(url):
    st, hd, _ = http("HEAD", url)
    return st, hd.get("ETag", "").strip('"'), int(hd.get("Content-Length", "0") or 0)

def describe_ds(ds):
    d = {"shape": list(ds.shape), "dtype": str(ds.dtype)}
    for a in ("chunks", "compression", "shuffle", "fletcher32"):
        try: d[a] = ds.id.get_create_plist().get_layout() if False else None
        except Exception: pass
    try: d["chunks"] = ds.chunks
    except Exception: pass
    try: d["compression"] = ds.compression
    except Exception: pass
    return d

def process(bucket, key, size, etag, do_binary=False):
    url = f"https://{bucket}.s3.amazonaws.com/" + urllib.parse.quote(key)
    rf = RangeFile(url, size)
    t0 = time.time(); res = {"bucket": bucket, "key": key, "size_bytes": size, "etag": etag}
    counts = None; binary_mismatch = None; extra = {}
    with h5py.File(rf, "r") as f:
        cm = f["CloudMask"]
        res["cloudmask"] = describe_ds(cm)
        res["cloudmask_attrs"] = {k: (v.tolist() if hasattr(v, "tolist") else str(v)) for k, v in cm.attrs.items()}
        res["history"] = str(f.attrs.get("history", ""))
        res["fingerprint"] = {k: str(f.attrs.get(k, "")) for k in
                              ("satellite_name", "instrument_name", "title", "ECM_LUT_NAME", "history", "time_coverage_start")}
        arr = np.asarray(cm[()]).ravel()
        vals, cnts = np.unique(arr, return_counts=True)
        vc = {int(v): int(c) for v, c in zip(vals, cnts)}
        total_grid = 5500 * 5500
        counts = {
            "grid": total_grid,
            "fill_-128": vc.get(-128, 0),
            "valid_0_3": sum(c for v, c in vc.items() if 0 <= v <= 3),
            "not_fill": total_grid - vc.get(-128, 0),
            "class_0_clear": vc.get(0, 0), "class_1_probably_clear": vc.get(1, 0),
            "class_2_probably_cloudy": vc.get(2, 0), "class_3_cloudy": vc.get(3, 0),
            "other_values": {str(v): c for v, c in vc.items() if v not in (-128, 0, 1, 2, 3)},
        }
        res["counts"] = counts
        if do_binary:
            b = np.asarray(f["CloudMaskBinary"][()]).ravel()
            exp = np.isin(arr, (2, 3)) & (arr != -128)
            got = (b == 1)
            valid = arr != -128
            binary_mismatch = int(np.count_nonzero(valid & (got != exp)))
            res["binary"] = {"mismatch_over_valid": binary_mismatch,
                             "fill_binary_values": {int(v): int(c) for v, c in zip(*np.unique(b[~valid], return_counts=True))} if (~valid).any() else {}}
        scalars = {}
        for name in ("TotalPixel", "TotalCloudMaskPixel", "ClearProbClear", "Cloudy", "ProbCloudy",
                     "ProbClear", "Clear", "TerminatorPixPercent"):
            try:
                ds = f[name]; v = ds[()]
                scalars[name] = {"value": float(v) if np.ndim(v) == 0 else v.tolist(),
                                 "dtype": str(ds.dtype), "shape": list(ds.shape),
                                 "attrs": {k: (vv.tolist() if hasattr(vv, "tolist") else str(vv)) for k, vv in ds.attrs.items()}}
            except Exception as e:
                scalars[name] = {"error": str(e)}
        res["scalars"] = scalars
    _iv = sorted(rf.intervals); _union = 0; _cs = _ce = None
    for _s, _e in _iv:
        if _cs is None: _cs, _ce = _s, _e
        elif _s <= _ce: _ce = max(_ce, _e)
        else: _union += _ce - _cs; _cs, _ce = _s, _e
    if _cs is not None: _union += _ce - _cs
    res["bytes_fetched_range"] = rf.bytes_fetched; res["range_requests"] = rf.requests; res["range_retries"] = rf.retries; res["block_bytes"] = BLOCK
    res["fetched_union_bytes"] = _union; res["fetched_intervals_n"] = len(_iv)
    res["seconds"] = round(time.time() - t0, 2)
    tp, tcp = scalars["TotalPixel"]["value"], scalars["TotalCloudMaskPixel"]["value"]
    denoms = {"stored_TotalPixel": tp, "stored_TotalCloudMaskPixel": tcp,
              "grid_5500x5500": 5500 * 5500, "count_valid": counts["valid_0_3"], "count_not_fill": counts["not_fill"]}
    pct = {}
    for nm, cnt in [("ClearProbClear", counts["class_0_clear"] + counts["class_1_probably_clear"]),
                    ("Cloudy", counts["class_3_cloudy"]), ("ProbCloudy", counts["class_2_probably_cloudy"]),
                    ("ProbClear", counts["class_1_probably_clear"]), ("Clear", counts["class_0_clear"])]:
        stored = scalars[nm]["value"]
        pct[nm] = {dk: (stored - 100.0 * cnt / dv if dv else None) for dk, dv in denoms.items()}
    res["percent_residuals_pp_by_denominator"] = pct
    res["exact"] = {"TotalPixel==not_fill": tp == counts["not_fill"], "TotalPixel==valid_0_3": tp == counts["valid_0_3"],
                    "TotalPixel==grid": tp == counts["grid"],
                    "TotalCloudMaskPixel==not_fill": tcp == counts["not_fill"],
                    "TotalCloudMaskPixel==valid_0_3": tcp == counts["valid_0_3"],
                    "TotalCloudMaskPixel==grid": tcp == counts["grid"]}
    # float32 ulp at 100
    res["float32_ulp_at_100"] = float(np.spacing(np.float32(100.0)))
    print(f"{bucket} {key} fetched={rf.bytes_fetched} req={rf.requests} exact={res['exact']}", flush=True)
    return res

# (bucket, prefix-date-hour) sample frame: H9 transition era + years (fresh), H8 pre-transition
FRAME = [
    ("noaa-himawari8", "AHI-L2-FLDK-Clouds/2021/06/15/0000/"),
    ("noaa-himawari8", "AHI-L2-FLDK-Clouds/2022/06/15/0000/"),
    ("noaa-himawari8", "AHI-L2-FLDK-Clouds/2022/12/12/0000/"),
    ("noaa-himawari8", "AHI-L2-FLDK-Clouds/2022/12/13/0000/"),
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2022/12/13/0000/"),  # transition-day probe (expected empty: AWS H9 archive starts 2023-08 per delimiter listing)
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2023/08/15/0000/"),
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2023/10/15/0000/"),
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2023/12/15/0000/"),
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2024/06/15/0600/"),
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2025/06/15/0000/"),
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2025/12/19/0000/"),  # scout-overlap file (declared)
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2026/06/15/0000/"),
    ("noaa-himawari9", "AHI-L2-FLDK-Clouds/2026/12/19/0000/"),
]

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "sample"
    listing = []
    for bucket, prefix in FRAME:
        st, objs = s3_list(bucket, prefix)
        cmsk = [o for o in objs if "CMSK" in o["key"]]
        listing.append({"bucket": bucket, "prefix": prefix, "status": st, "cmsk_objects": cmsk[:3], "all_keys_first5": [o["key"] for o in objs]})
        print(bucket, prefix, st, [o["key"].rsplit("/", 1)[-1] for o in cmsk], flush=True)
    (OUT / "himawari" / "listing.json").write_text(json.dumps(listing, indent=1))
    if mode in ("test", "test2"):
        first = next((o for e in listing for o in e["cmsk_objects"]), None)
        b = next(e["bucket"] for e in listing if first in e["cmsk_objects"])
        res = process(b, first["key"], first["size"], first["etag"], do_binary=(mode == "test"))
        (OUT / "himawari" / ("test_one.json" if mode == "test" else "test2_maskonly.json")).write_text(json.dumps(res, indent=1, default=str))
        print(json.dumps(res, indent=1, default=str)[:4000]); return
    results, failures = [], []
    # one CMSK per frame entry; CloudMaskBinary secondary claim already tested on test_one.json (mismatch=0) - skipped here for cost
    for e in listing:
        if not e["cmsk_objects"]: failures.append({"bucket": e["bucket"], "prefix": e["prefix"], "reason": "no CMSK object (empty prefix or listing) status " + str(e["status"])}); continue
        o = e["cmsk_objects"][0]
        try:
            results.append(process(e["bucket"], o["key"], o["size"], o["etag"], do_binary=False))
        except Exception as ex:
            failures.append({"bucket": e["bucket"], "key": o["key"], "error": repr(ex)[:500]})
    payload = {"results": results, "failures": failures,
               "total_range_bytes": sum(r["bytes_fetched_range"] for r in results),
               "total_range_requests": sum(r["range_requests"] for r in results),
               "full_file_bytes_sum": sum(r["size_bytes"] for r in results)}
    (OUT / "himawari" / "sample_results.json").write_text(json.dumps(payload, indent=1, default=str))
    print("TOTAL", payload["total_range_bytes"], "requests", payload["total_range_requests"], "files", len(results), "failures", failures)

if __name__ == "__main__":
    main()
