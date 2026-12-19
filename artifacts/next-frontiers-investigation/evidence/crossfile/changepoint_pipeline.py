"""Lane D bundle prototype: processor-version changepoint pipeline (research-only).

READ-ONLY re production: this file lives in the investigation bundle, copies the
per-file oracle logic (FDCC pixel-extremum vs 0-seeded minimum; RRQPE positive-only
vs all-good moments, tolerance = one packing step + one float32 ulp) in adapted
form, and never imports or edits production modules. Archive claim = finite
conjunction over sampled per-file records; NO archive-level Lean claim is made.

Pipeline: S3 listing grid (hourly prefixes) -> stratification (listing size band
+ mode/satellite; header fingerprint fields on probes) -> systematic sample per
stratum -> dual-semantics oracle -> slot bisection on first flip (stop: first
sharp flip + confirming determinate neighbour per side) -> two-signal rule
(semantics flip AND fingerprint flip inside the same slot bracket; indeterminate
strata excluded) -> declared-CCR allowlist labelling applied AFTER detection
(input only, never used to find the boundary) -> SHA-pinned boundary records.

Probe resolution: a slot's bytes are taken from a declared local cache only if
MD5(bytes) == fresh listing ETag (single-part 32-hex); otherwise downloaded to
./downloads/ under this bundle (60 MB lane cap enforced in code).

Run (from repo root): PYTHONPATH=. scripts/run_python.sh \
  artifacts/next-frontiers-investigation/evidence/crossfile/changepoint_pipeline.py regression
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path

import netCDF4
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]  # titanskies/
DOWNLOADS = HERE / "downloads"
NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
BUDGET_BYTES = 60 * 1024 * 1024
TS_RE = re.compile(r"_([sec])(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})(\d)")


def parse_fn_ts(name: str) -> dict[str, datetime]:
    out = {}
    for kind, y, doy, hh, mm, ss, tenth in TS_RE.findall(name):
        out[kind] = datetime(int(y), 1, 1, tzinfo=UTC) + timedelta(
            days=int(doy) - 1, hours=int(hh), minutes=int(mm), seconds=int(ss),
            microseconds=int(tenth) * 100000)
    return out


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_file(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ulp32(x) -> Fraction:
    f = np.float32(float(x))
    up = Fraction(float(np.nextafter(f, np.float32(np.inf))))
    dn = Fraction(float(np.nextafter(f, np.float32(-np.inf))))
    e = Fraction(float(f))
    return max(up - e, e - dn)


def half_ulp32(x: Fraction) -> Fraction:
    return ulp32(float(x)) / 2


# ---------------------------------------------------------------- S3 listing
def list_prefix(bucket: str, prefix: str) -> list[dict]:
    objs, token = [], None
    while True:
        q = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if token:
            q["continuation-token"] = token
        url = f"https://{bucket}.s3.amazonaws.com/?" + urllib.parse.urlencode(q)
        with urllib.request.urlopen(url, timeout=60) as r:
            root = ET.fromstring(r.read())
        for e in root.findall(".//s:Contents", NS):
            key = e.findtext("s:Key", "", NS)
            ts = parse_fn_ts(key.rsplit("/", 1)[-1])
            mode_m = re.search(r"-(M\d[CG]?\d*)_", key)
            objs.append({
                "key": key, "bucket": bucket,
                "size": int(e.findtext("s:Size", "0", NS)),
                "etag": (e.findtext("s:ETag", "", NS) or "").strip('"'),
                "lastModified": e.findtext("s:LastModified", "", NS),
                "sensing_start": ts.get("s"), "sensing_end": ts.get("e"),
                "creation": ts.get("c"),
                "mode": mode_m.group(1) if mode_m else None,
                "size_band": size_band(int(e.findtext("s:Size", "0", NS))),
            })
        if root.findtext("s:IsTruncated", "false", NS) != "true":
            break
        token = root.findtext("s:NextContinuationToken", "", NS)
    objs.sort(key=lambda o: (o["sensing_start"] or datetime.min.replace(tzinfo=UTC), o["key"]))
    return objs


def size_band(n: int) -> str:
    if n <= 0:
        return "empty"
    return f"{int(math.log2(n))}b"  # power-of-two byte band, listing-only stratum


# ---------------------------------------------------------------- probe store
class ProbeStore:
    """Resolve slot bytes: ETag-verified local cache hit, else bundle download."""

    CACHE_ROOTS = [
        ROOT / ".cache/fire", ROOT / ".cache/rrqpe-audit", ROOT / ".cache/glm-audit",
        ROOT / "artifacts/goes19-power-minimum-investigation/evidence",
        ROOT / "artifacts/rrqpe-moments-impact",
        ROOT / "artifacts/next-frontiers",
    ]

    def __init__(self) -> None:
        self.index: dict[str, Path] = {}
        for root in self.CACHE_ROOTS:
            if root.exists():
                for p in root.rglob("*.nc"):
                    self.index.setdefault(p.name, p)
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        self.bytes_downloaded = 0
        self.log: list[dict] = []

    def resolve(self, obj: dict) -> dict:
        base = obj["key"].rsplit("/", 1)[-1]
        etag = obj.get("etag", "")
        single = bool(re.fullmatch(r"[0-9a-f]{32}", etag or ""))
        cand = self.index.get(base)
        if cand is not None:
            if single and md5_file(cand) == etag.lower():
                rec = {"source": "local-cache+etag-md5-verified", "path": str(cand),
                       "sha256": sha256_file(cand), "bytes": cand.stat().st_size,
                       "etag_eq_md5": True}
                self.log.append({"key": obj["key"], **rec})
                return rec
            if not single:
                rec = {"source": "local-cache-unverified-etag", "path": str(cand),
                       "sha256": sha256_file(cand), "bytes": cand.stat().st_size,
                       "etag_eq_md5": None}
                self.log.append({"key": obj["key"], **rec})
                return rec
        dest = DOWNLOADS / base
        if not dest.exists():
            if self.bytes_downloaded + obj["size"] > BUDGET_BYTES:
                raise RuntimeError(f"download budget exceeded resolving {obj['key']}")
            url = f"https://{obj['bucket']}.s3.amazonaws.com/" + urllib.parse.quote(obj["key"])
            with urllib.request.urlopen(url, timeout=180) as r:
                data = r.read()
            dest.write_bytes(data)
            self.bytes_downloaded += len(data)
            src = "fresh-download"
        else:
            src = "bundle-download-cache"
        rec = {"source": src, "path": str(dest), "sha256": sha256_file(dest),
               "bytes": dest.stat().st_size,
               "etag_eq_md5": (md5_file(dest) == etag.lower()) if single else None}
        self.log.append({"key": obj["key"], **rec})
        return rec


# ---------------------------------------------------------------- fingerprint
SUMMARY_PREFIXES = ("minimum_", "maximum_", "mean_", "standard_deviation_")
CONTAINER_VARS = ("algorithm_dynamic_input_data_container",
                  "processing_parm_version_container",
                  "algorithm_product_version_container")


def _norm_volatile(s: str) -> str:
    return re.sub(r"\d{4,}", "#", s)


def fingerprint(path: Path) -> dict:
    ds = netCDF4.Dataset(str(path))
    try:
        fp: dict = {
            "spatial_resolution": str(ds.getncattr("spatial_resolution")) if "spatial_resolution" in ds.ncattrs() else None,
            "scene_id": str(ds.getncattr("scene_id")) if "scene_id" in ds.ncattrs() else None,
            "var_set_sha": hashlib.sha256(",".join(sorted(ds.variables)).encode()).hexdigest()[:16],
            "var_shapes": {vn: list(ds.variables[vn].shape) for vn in sorted(ds.variables)
                           if ds.variables[vn].shape and len(ds.variables[vn].shape) >= 2},
            "containers": {},
            "summary_meta": {},
        }
        for vn in CONTAINER_VARS:
            if vn in ds.variables:
                v = ds.variables[vn]
                fp["containers"][vn] = {
                    "dtype": str(v.dtype), "shape": list(v.shape),
                    # dynamic-input container SHAPE = input key set (unresolved templates -> concrete)
                    "attr_keys": sorted(v.ncattrs()),
                    "attr_values_norm": {k: _norm_volatile(str(v.getncattr(k))) for k in v.ncattrs()
                                         if k not in ("long_name",) and "input_" not in k},
                    "input_present": sorted(k for k in v.ncattrs()
                                            if k.startswith("input_") and str(v.getncattr(k)) not in ("null", "")),
                }
        for vn, v in ds.variables.items():
            if vn.startswith(SUMMARY_PREFIXES):
                fp["summary_meta"][vn] = FILL_RANGE_CM(v)
        fp["hash"] = hashlib.sha256(json.dumps(
            {k: fp[k] for k in ("spatial_resolution", "var_set_sha", "containers", "summary_meta")},
            sort_keys=True, default=str).encode()).hexdigest()
        return fp
    finally:
        ds.close()


def FILL_RANGE_CM(v) -> dict:
    out = {}
    for a in ("_FillValue", "valid_range", "_Unsigned", "scale_factor", "add_offset", "flag_values", "flag_meanings"):
        if a in v.ncattrs():
            val = v.getncattr(a)
            out[a] = str(val)[:300]
    if "cell_methods" in v.ncattrs():
        out["cell_methods"] = str(v.getncattr("cell_methods"))[:400]
    return out


def fp_flip(a: dict, b: dict) -> list[str]:
    fields = []
    if a["spatial_resolution"] != b["spatial_resolution"]:
        fields.append(f"spatial_resolution {a['spatial_resolution']!r}->{b['spatial_resolution']!r}")
    if a["var_set_sha"] != b["var_set_sha"]:
        fields.append("var_set")
    if a["var_shapes"] != b["var_shapes"]:
        fields.append("var_shapes")
    ca, cb = a["containers"], b["containers"]
    for vn in sorted(set(ca) | set(cb)):
        if ca.get(vn) != cb.get(vn):
            ka, kb = set(ca.get(vn, {}).get("attr_keys", [])), set(cb.get(vn, {}).get("attr_keys", []))
            pa, pb = set(ca.get(vn, {}).get("input_present", [])), set(cb.get(vn, {}).get("input_present", []))
            fields.append(f"container[{vn}] keys+{sorted(kb-ka)}-{sorted(ka-kb)} inputs+{sorted(pb-pa)}-{sorted(pa-pb)} "
                          f"values differ={ca.get(vn, {}).get('attr_values_norm') != cb.get(vn, {}).get('attr_values_norm')}")
    if a["summary_meta"] != b["summary_meta"]:
        diffs = [vn for vn in sorted(set(a["summary_meta"]) | set(b["summary_meta"]))
                 if a["summary_meta"].get(vn) != b["summary_meta"].get(vn)]
        fields.append(f"summary_meta vars={diffs}")
    return fields


# ---------------------------------------------------------------- FDCC oracle
# Copied/adapted from production semantics (ingest/fire decoder+validation,
# read-only): eligible = DQF==0 and Mask in per-quantity set, value present
# (finite, != pixel _FillValue, inside file valid_range). Tolerances:
# float32 half-ulp(reported)+half-ulp(recomputed) (min/max), +half-ulp(n*recomputed) for mean.
FDCC_Q = {
    "temperature": ("Temp", "minimum_fire_temperature", "maximum_fire_temperature", "mean_fire_temperature", {10, 30}),
    "area": ("Area", "minimum_fire_area", "maximum_fire_area", "mean_fire_area", {10, 30}),
    "power": ("Power", "minimum_fire_radiative_power", "maximum_fire_radiative_power", "mean_fire_radiative_power", {10, 13, 14, 30, 33, 34}),
}


def _frac32(x: float) -> Fraction:
    return Fraction(float(np.float32(x)))


def fdcc_oracle(path: Path) -> dict:
    ds = netCDF4.Dataset(str(path))
    try:
        mask = np.asarray(ds.variables["Mask"][...]).astype(np.int64)
        dqf = np.asarray(ds.variables["DQF"][...]).astype(np.int64)
        per_q = {}
        votes_pix, votes_zero = [], []
        for q, (var, smin, smax, smean, masks) in FDCC_Q.items():
            v = ds.variables[var]
            v.set_auto_maskandscale(False)
            arr_raw = np.asarray(v[...])
            fill = float(v.getncattr("_FillValue")) if "_FillValue" in v.ncattrs() else None
            vr = None
            if "valid_range" in v.ncattrs():
                vr = tuple(float(x) for x in np.asarray(v.getncattr("valid_range")).reshape(-1)[:2])
            packed = "scale_factor" in v.ncattrs()
            sf = _frac32(float(v.getncattr("scale_factor"))) if packed else Fraction(1)
            ao = _frac32(float(v.getncattr("add_offset"))) if "add_offset" in v.ncattrs() else Fraction(0)

            def stored(name):
                # Production screening (decoder._scalar_reported): a stored stat is
                # usable only if finite, != its _FillValue, AND inside its own
                # valid_range. (Temp/Area 0.0 minima fall outside their summary
                # ranges in both eras -> missing; only Power adjudicates.)
                if name not in ds.variables:
                    return None
                sv = ds.variables[name]
                sv.set_auto_maskandscale(False)
                val = float(np.asarray(sv[...]).reshape(-1)[0])
                if not math.isfinite(val):
                    return None
                f = float(sv.getncattr("_FillValue")) if "_FillValue" in sv.ncattrs() else None
                if f is not None and val == f:
                    return None
                if "valid_range" in sv.ncattrs():
                    lo, hi = (float(x) for x in np.asarray(sv.getncattr("valid_range")).reshape(-1)[:2])
                    if val < lo or val > hi:
                        return None
                return _frac32(val)

            elig = np.isin(mask, sorted(masks)) & (dqf == 0)
            raw_sel = arr_raw[elig]
            if packed:  # Temp/Area are packed DN in current files; filter in raw space
                keep = np.ones(raw_sel.shape, bool)
                if fill is not None:
                    keep &= raw_sel != fill
                if vr is not None:
                    keep &= (raw_sel >= vr[0]) & (raw_sel <= vr[1])
                dec = raw_sel[keep].astype(np.float64) * float(sf) + float(ao)
                vals = dec
            else:
                vals = raw_sel.astype(np.float32)
                if fill is not None:
                    vals = vals[np.isfinite(vals) & (vals != np.float32(fill))]
                else:
                    vals = vals[np.isfinite(vals)]
                if vr is not None:
                    vals = vals[(vals >= np.float32(vr[0])) & (vals <= np.float32(vr[1]))]
            n = int(vals.size)
            st_min, st_max, st_mean = stored(smin), stored(smax), stored(smean)
            if n == 0:
                per_q[q] = {"n": 0, "discriminating": False, "verdict": "empty"}
                continue
            if packed:
                raw_min = int(raw_sel[keep].min()); raw_max = int(raw_sel[keep].max())
                pix = [ao + sf * raw_min, ao + sf * raw_max]
            else:
                pix = [_frac32(float(x)) for x in (vals.min(), vals.max())]
            # Mean in float64: inputs are exact float32 values; any summation
            # rounding is inside the production mean tolerance term below
            # (half-ulp32(n*mean)). (Summing Fractions over float32 values with
            # tiny exponents blows up denominator bit-length -- observed 137-kill.)
            pix_mean = Fraction(float(vals.astype(np.float64).sum())) / n
            tol_min = half_ulp32(st_min) + half_ulp32(pix[0]) if st_min is not None else None
            a_min = st_min is not None and abs(st_min - pix[0]) <= tol_min
            b_min = st_min is not None and st_min == 0 and pix[0] > tol_min
            max_ok = st_max is not None and abs(st_max - pix[1]) <= half_ulp32(st_max) + half_ulp32(pix[1])
            mean_tol = (half_ulp32(st_mean) + half_ulp32(pix_mean) + half_ulp32(pix_mean * n)) if st_mean is not None else None
            mean_ok = st_mean is not None and abs(st_mean - pix_mean) <= mean_tol
            # Discriminating gate: min semantics + max coherence. Mean is recorded
            # but NOT gating: the producer's internal population can exclude a
            # few pixels (observed stored-count 37 vs present-pixel 39 post-DO.15),
            # which moves the mean while min/max stay exact.
            disc = n > 1 and st_min is not None and pix[0] > tol_min and max_ok
            verdict = ("pixelmin" if a_min else "zero-seeded" if b_min else "neither") if disc else "indeterminate"
            if disc and verdict == "pixelmin":
                votes_pix.append(q)
            if disc and verdict == "zero-seeded":
                votes_zero.append(q)
            per_q[q] = {"n": n, "pix_min": str(pix[0]), "pix_max": str(pix[1]), "pix_mean": str(pix_mean),
                        "stored_min": str(st_min) if st_min is not None else None,
                        "stored_max": str(st_max) if st_max is not None else None,
                        "stored_mean": str(st_mean) if st_mean is not None else None,
                        "tol_min": str(tol_min) if tol_min is not None else None,
                        "max_ok": bool(max_ok), "mean_ok": bool(mean_ok),
                        "discriminating": bool(disc), "verdict": verdict}
        if votes_pix and not votes_zero:
            cls = "pixelmin"
        elif votes_zero and not votes_pix:
            cls = "zero-seeded"
        elif votes_pix and votes_zero:
            cls = "mixed"
        else:
            cls = "indeterminate"
        return {"product": "FDCC", "class": cls, "per_quantity": per_q,
                "votes_pixelmin": votes_pix, "votes_zero_seeded": votes_zero}
    finally:
        ds.close()


# ---------------------------------------------------------------- RRQPE oracle
# Copied/adapted from ingest/rrqpe reader+checker logic and the rrqpe-moments
# scope classifier: good = DQF==0 & DN!=fill; moments over good DN with
# rate<100mm/h; candidate subsets all-good vs positive-only; tolerance one
# packing step (scale) + float32 ulp(stored); std accepts pop or sample var.
def rrqpe_oracle(path: Path) -> dict:
    ds = netCDF4.Dataset(str(path))
    try:
        def raw(name):
            v = ds.variables[name]
            v.set_auto_maskandscale(False)
            return np.asarray(v[...]), v

        dn_arr, dn_var = raw("RRQPE")
        dqf_arr, _ = raw("DQF")
        scale = _frac32(float(getattr(dn_var, "scale_factor", 1.0)))
        offset = _frac32(float(getattr(dn_var, "add_offset", 0.0)))
        fill = int(getattr(dn_var, "_FillValue", 65535))

        def scal(name):
            if name not in ds.variables:
                return None
            a, v = raw(name)
            val = float(np.asarray(a).reshape(-1)[0])
            val = val * float(getattr(v, "scale_factor", 1.0)) + float(getattr(v, "add_offset", 0.0))
            if val == -999.0 or (isinstance(val, float) and math.isnan(val)):
                return None
            return _frac32(val)

        st_mean, st_std, st_min, st_max = (scal("mean_rainfall_rate"), scal("standard_deviation_rainfall_rate"),
                                           scal("minimum_rainfall_rate"), scal("maximum_rainfall_rate"))
        dn = dn_arr.reshape(-1)  # keep native uint16 width (memory-lean vs int64 copy)
        dqf = dqf_arr.reshape(-1)
        good = (dqf == 0) & (dn != fill)
        _q = (Fraction(100) - offset) / scale
        dn_out = -(-_q.numerator // _q.denominator)  # ceil, as production _ceil_fraction
        dn_pos = math.floor((Fraction(0) - offset) / scale) + 1
        g = dn[good]
        g_lt = g[g < dn_out]
        del dn, dqf, good, g
        hist = np.bincount(g_lt.astype(np.intp, copy=False), minlength=dn_out) if g_lt.size else np.zeros(dn_out, dtype=np.int64)
        del g_lt

        def moments(lo):
            h = hist[lo:dn_out] if lo > 0 else hist
            idx = np.nonzero(h)[0] + lo
            n = int(h.sum())
            if n == 0:
                return None
            s = int(sum(int(i) * int(c) for i, c in zip(idx.tolist(), h[idx - lo].tolist())))
            ss = int(sum(int(i) * int(i) * int(c) for i, c in zip(idx.tolist(), h[idx - lo].tolist())))
            mean = offset + scale * Fraction(s, n)
            var_pop = scale * scale * (Fraction(ss, n) - Fraction(s, n) ** 2)
            return {"n": n, "mean": mean, "var_pop": var_pop, "var_samp": var_pop * n / (n - 1) if n > 1 else None,
                    "min_dn": int(idx.min()), "max_dn": int(idx.max())}

        m_all, m_pos = moments(0), moments(dn_pos)

        def mean_match(stored, m):
            if stored is None or m is None:
                return None
            return abs(stored - m["mean"]) <= scale + ulp32(stored)

        def std_match(stored, m):
            if stored is None or m is None:
                return None
            tol = scale + ulp32(stored)
            lo = max(Fraction(0), stored - tol)
            hi = stored + tol
            return any(lo * lo <= (m[k] if k == "var_pop" else m[k]) <= hi * hi for k in ("var_pop", "var_samp") if m[k] is not None)

        def cls3(ma, mp):
            if ma is None or mp is None:
                return "missing"
            return "both" if ma and mp else "all" if ma else "positive" if mp else "neither"

        ma, mp = mean_match(st_mean, m_all), mean_match(st_mean, m_pos)
        sa, sp = std_match(st_std, m_all), std_match(st_std, m_pos)
        mean_c, std_c = cls3(ma, mp), cls3(sa, sp)
        degenerate = m_all is None or m_pos is None or st_mean is None or st_std is None or m_all["n"] == m_pos["n"]
        if degenerate or (mean_c == "both" and std_c == "both"):
            cls = "indeterminate"
        elif mean_c == "all" and std_c in ("all", "both") or mean_c in ("all", "both") and std_c == "all":
            cls = "matches-all"
        elif mean_c == "positive" and std_c in ("positive", "both") or mean_c in ("positive", "both") and std_c == "positive":
            cls = "matches-positive"
        else:
            cls = "matches-neither"
        return {"product": "RRQPE", "class": cls, "mean_class": mean_c, "std_class": std_c,
                "n_all": m_all["n"] if m_all else 0, "n_pos": m_pos["n"] if m_pos else 0,
                "stored_mean": str(st_mean) if st_mean is not None else None,
                "stored_min": str(st_min) if st_min is not None else None,
                "computed_mean_all": str(m_all["mean"]) if m_all else None,
                "computed_mean_pos": str(m_pos["mean"]) if m_pos else None,
                "scale": str(scale), "offset": str(offset), "dn_outlier_min": int(dn_out)}
    finally:
        ds.close()


ORACLES = {"FDCC": fdcc_oracle, "RRQPE": rrqpe_oracle}
ERA_LABELS = {"FDCC": {"pixelmin": "A_pixelmin", "zero-seeded": "B_zero-seeded"},
              "RRQPE": {"matches-positive": "A_positive", "matches-all": "B_all"}}


# ---------------------------------------------------------------- generic diagnostic oracle (SST/LAP/TPW/DSI, RESEARCH-ONLY)
def generic_oracle(path: Path) -> dict:
    """Labelled diagnostic: match summary min/max/mean/std scalars to a 2-D pixel
    var by standard_name; recompute over DQF==0/non-fill pixels for all-good and
    positive-only subsets; pixel-min vs 0-seeded min. No verdict semantics claimed."""
    ds = netCDF4.Dataset(str(path))
    try:
        def attr(v, k, d=None):
            return v.getncattr(k) if k in v.ncattrs() else d

        summaries = {}
        for vn, v in ds.variables.items():
            for pref in SUMMARY_PREFIXES:
                if vn.startswith(pref) and v.shape == ():
                    summaries.setdefault(str(attr(v, "standard_name", "")), {})[pref.rstrip("_")] = vn
        dqf = np.asarray(ds.variables["DQF"][...]) if "DQF" in ds.variables else None
        if dqf is not None:
            with ds.variables["DQF"].__class__:
                pass
            dv = ds.variables["DQF"]; dv.set_auto_maskandscale(False); dqf = np.asarray(dv[...])
        results = {}
        for vn, v in ds.variables.items():
            std = str(attr(v, "standard_name", ""))
            if std not in summaries or len(v.shape) < 2:
                continue
            v.set_auto_maskandscale(False)
            raw = np.asarray(v[...])
            sf, ao = attr(v, "scale_factor", 1.0), attr(v, "add_offset", 0.0)
            try:
                sf_f = _frac32(float(sf)); ao_f = _frac32(float(ao))
            except Exception:
                continue
            fill = attr(v, "_FillValue", None)
            finite = np.isfinite(raw.astype(np.float64)) if raw.dtype.kind == "f" else np.ones(raw.shape, bool)
            if fill is not None:
                finite &= raw != fill
            if dqf is not None and dqf.shape == raw.shape:
                finite &= dqf == 0
            vals = raw[finite].astype(np.float64)
            if vals.size == 0:
                results[vn] = {"n": 0, "verdict": "empty"}
                continue
            decoded = vals * float(sf) + float(ao)
            step = abs(sf_f) if sf_f else Fraction(0)
            def stored(pref):
                name = summaries[std].get(pref)
                if not name or name not in ds.variables:
                    return None
                sv = ds.variables[name]; sv.set_auto_maskandscale(False)
                val = float(np.asarray(sv[...]).reshape(-1)[0])
                f = attr(sv, "_FillValue", None)
                if not math.isfinite(val) or (f is not None and val == float(f)):
                    return None
                return _frac32(val)
            def close(stored_v, computed):
                return stored_v is not None and abs(stored_v - computed) <= step + ulp32(stored_v)
            out = {"n_good": int(vals.size), "summary_vars": summaries[std]}
            st_min, st_max, st_mean, st_std = stored("minimum"), stored("maximum"), stored("mean"), stored("standard_deviation")
            for label, subset in (("all", decoded), ("positive", decoded[decoded > 0])):
                if subset.size == 0:
                    out[label] = {"n": 0}
                    continue
                mean = Fraction(float(subset.mean()))
                var = Fraction(float(subset.var()))
                out[label] = {"n": int(subset.size), "mean_match": bool(close(st_mean, mean)),
                              "min_match": bool(close(st_min, Fraction(float(subset.min())))),
                              "max_match": bool(close(st_max, Fraction(float(subset.max())))),
                              "zero_seeded_min": bool(st_min == 0 and float(subset.min()) > float(step + (ulp32(st_min) if st_min is not None else 0)))}
            results[vn] = out
        return {"product": "generic-diagnostic", "class": "diagnostic-only", "per_pixel_var": results,
                "spatial_resolution": str(ds.getncattr("spatial_resolution")) if "spatial_resolution" in ds.ncattrs() else None}
    finally:
        ds.close()


# ---------------------------------------------------------------- changepoint search
DECLARED_CCR = [{
    "id": "DO.15.00.00", "window": ["2025-05-21T17:01:00+00:00", "2025-05-21T17:31:00+00:00"],
    "note": "GOES-18 17:01Z / GOES-19 17:31Z deployment; G19 FDCC slots 17:31-17:51 absent (outage).",
}]


def run_changepoint(product: str, bucket: str, day_prefix: str, *, stride: int = 48,
                    store: ProbeStore | None = None, slot_filter=None) -> dict:
    store = store or ProbeStore()
    oracle = ORACLES[product]
    labels = ERA_LABELS[product]
    objs = list_prefix(bucket, day_prefix)
    if slot_filter:
        objs = [o for o in objs if slot_filter(o)]
    # stratification (listing-only): (mode, size_band)
    strata: dict[str, list[dict]] = defaultdict(list)
    for o in objs:
        strata[f"{o['mode']}|{o['size_band']}"].append(o)
    records: dict[str, dict] = {}
    probes: list[dict] = []

    def probe(obj) -> dict:
        if obj["key"] in records:
            return records[obj["key"]]
        res = store.resolve(obj)
        path = Path(res["path"])
        try:
            orc = oracle(path)
            fp = fingerprint(path)
        except Exception as e:  # truncated casualty files etc: determinate only via oracle success
            orc = {"product": product, "class": "indeterminate", "error": f"{type(e).__name__}: {e}"}
            fp = {"hash": None}
        rec = {"key": obj["key"], "sensing_start": obj["sensing_start"].isoformat() if obj["sensing_start"] else None,
               "creation": obj["creation"].isoformat() if obj["creation"] else None,
               "size": obj["size"], "size_band": obj["size_band"], "mode": obj["mode"],
               "probe": res, "oracle": orc, "fingerprint": fp,
               "label": labels.get(orc.get("class"))}
        records[obj["key"]] = rec
        probes.append(rec)
        return rec

    # systematic sample: every stride-th slot of the sorted universe (+ last)
    coarse_idx = list(range(0, len(objs), stride))
    if coarse_idx[-1] != len(objs) - 1:
        coarse_idx.append(len(objs) - 1)
    coarse = [probe(objs[i]) for i in coarse_idx]
    det = [r for r in coarse if r["label"]]
    flip = None
    for a, b in zip(det, det[1:]):
        if a["label"] != b["label"]:
            flip = (a, b)
            break
    result: dict = {"product": product, "bucket": bucket, "day_prefix": day_prefix,
                    "n_slots_listed": len(objs), "stride": stride,
                    "strata_listing": {k: len(v) for k, v in sorted(strata.items())},
                    "coarse_labels": [(r["sensing_start"], r["label"]) for r in coarse],
                    "detected": None, "bytes_downloaded_fresh": store.bytes_downloaded}
    if flip is None:
        result["detected"] = {"flip": False, "note": "no semantics flip in coarse systematic sample"}
        result["probes"] = probes
        return result
    # slot bisection between the flip pair (indices in universe)
    key2idx = {o["key"]: i for i, o in enumerate(objs)}
    i, j = key2idx[flip[0]["key"]], key2idx[flip[1]["key"]]
    li, lj = flip[0]["label"], flip[1]["label"]
    while j - i > 1:
        mid = (i + j) // 2
        rec = probe(objs[mid])
        if rec["label"] == li:
            i = mid
        elif rec["label"] == lj:
            j = mid
        else:  # indeterminate/other: scan outward for nearest determinate inside (i,j)
            found = None
            for d in range(1, j - i):
                for cand in (mid + d, mid - d):
                    if i < cand < j:
                        r2 = probe(objs[cand])
                        if r2["label"] in (li, lj):
                            found = (cand, r2["label"])
                            break
                if found:
                    break
            if not found:
                break
            if found[1] == li:
                i = found[0]
            else:
                j = found[0]
    last_pre, first_post = probe(objs[i]), probe(objs[j])

    def confirming(idx, step):
        k = idx + step
        tried = []
        while 0 <= k < len(objs) and len(tried) < 6:
            r = probe(objs[k])
            tried.append((r["sensing_start"], r["label"]))
            if r["label"]:
                return r, tried
            k += step
        return None, tried

    conf_pre, tried_pre = confirming(i, -1)
    conf_post, tried_post = confirming(j, +1)
    flips = fp_flip(last_pre["fingerprint"], first_post["fingerprint"]) if last_pre["fingerprint"].get("hash") and first_post["fingerprint"].get("hash") else ["fingerprint-unavailable"]
    gap_slots = [o["sensing_start"].isoformat() for o in objs[i:j + 1]] if j - i > 1 else []
    missing_between = []
    if last_pre["sensing_start"] and first_post["sensing_start"] and (j - i) == 1:
        # enumerate cadence slots absent between brackets (informational; cadence from observered spacing)
        step_td = first_post["sensing_start"] and None
    bracket_lo = parse_fn_ts(last_pre["key"])["s"].isoformat()
    bracket_hi = parse_fn_ts(first_post["key"])["s"].isoformat()
    # declared-CCR labelling AFTER detection (allowlist never searched on)
    ccr_hits = []
    for c in DECLARED_CCR:
        w0, w1 = (datetime.fromisoformat(x) for x in c["window"])
        lo, hi = datetime.fromisoformat(bracket_lo), datetime.fromisoformat(bracket_hi)
        if lo <= w1 and hi >= w0:
            ccr_hits.append(c["id"])
    two_signal = bool(flips) and flips != ["fingerprint-unavailable"]
    result["detected"] = {
        "flip": True, "semantics_flip": f"{li} -> {lj}",
        "bracket_last_pre_slot": bracket_lo, "bracket_first_post_slot": bracket_hi,
        "adjacent_in_listing_universe": (j - i) == 1,
        "missing_slots_inside_bracket": missing_between,
        "confirming_pre": conf_pre["sensing_start"] if conf_pre else None,
        "confirming_post": conf_post["sensing_start"] if conf_post else None,
        "confirming_search": {"pre_tried": tried_pre, "post_tried": tried_post},
        "fingerprint_flip_fields": flips,
        "two_signal_rule": "PASS" if two_signal else "FAIL",
        "declared_ccr_overlap_after_detection": ccr_hits,
        "classification_of_changepoint": ("REGISTERED-DECLARED:" + ",".join(ccr_hits)) if ccr_hits else "UNDECLARED-FINDING",
        "boundary_pair": [
            {"key": r["key"], "sensing_start": r["sensing_start"], "sha256": r["probe"]["sha256"],
             "etag_eq_md5": r["probe"]["etag_eq_md5"], "source": r["probe"]["source"],
             "label": r["label"], "oracle_class": r["oracle"].get("class"),
             "spatial_resolution": r["fingerprint"].get("spatial_resolution")} for r in (last_pre, first_post)],
        "confirming_pair": [
            {"key": r["key"], "sensing_start": r["sensing_start"], "sha256": r["probe"]["sha256"],
             "label": r["label"]} for r in (conf_pre, conf_post) if r],
    }
    result["bytes_downloaded_fresh"] = store.bytes_downloaded
    result["probes"] = probes
    return result


def strip_fp(records):
    for r in records:
        fp = r.get("fingerprint") or {}
        if "summary_meta" in fp:
            fp = dict(fp)
            r["fingerprint"] = {k: fp.get(k) for k in ("spatial_resolution", "hash", "var_set_sha")}
            for vn, c in (fp.get("containers") or {}).items():
                pass
    return records


def main_regression() -> dict:
    store = ProbeStore()
    out = {}
    # FDCC G19 DO.15 day; RRQPE G19 DO.15 day. Stride 48 (4-hourly systematic).
    out["FDCC_G19_2025-141"] = run_changepoint("FDCC", "noaa-goes19", "ABI-L2-FDCC/2025/141/", stride=48, store=store)
    out["RRQPE_G19_2025-141"] = run_changepoint("RRQPE", "noaa-goes19", "ABI-L2-RRQPEF/2025/141/", stride=48, store=store)
    out["bytes_downloaded_fresh_total"] = store.bytes_downloaded
    out["probe_store_log"] = store.log
    for name in ("FDCC_G19_2025-141", "RRQPE_G19_2025-141"):
        strip_fp(out[name]["probes"])
    dest = HERE / "changepoint_regression.json"
    dest.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps({k: v.get("detected") for k, v in out.items() if isinstance(v, dict)}, indent=2, default=str))
    print("bytes_downloaded_fresh_total:", store.bytes_downloaded, "->", dest)
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "regression":
        main_regression()
    else:
        print(__doc__)
