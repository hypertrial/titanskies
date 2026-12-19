#!/usr/bin/env python
"""GOES-19 RRQPEF stored-moments bias quantification (read-only lane).

Question: early-era (Jan-May 2025) stored mean/std/min are over
positive-rate good pixels (0 < rate < 100 mm/h); from mid-2025 over all
good pixels < 100 mm/h (docs/RRQPE_VERIFICATION.md). How large is the
scientific bias if stored values are concatenated naively?

Method (exact where it matters):
  * reader: ingest/rrqpe/reader.py (unscaled DN/DQF, float32 scale_factor
    as exact Fraction, stored scalars as exact float32 Fractions).
  * checker definitions (ingest/rrqpe/checker.py): good = DQF==0 and
    DN != 65535 (fill); moments subset = good and DN < dn_outlier_min
    = ceil((100-offset)/scale); rain >1 mm/h  <=>  DN >= dn_rain_min
    = floor((1-offset)/scale)+1  (656 at scale~0.001526).
  * Positive subset = moments subset with DN > 0.
  * All DN sums/sumsq are exact Python ints via a DN histogram; means and
    variances are exact Fractions  rate = offset + scale*DN,
    mean = offset + scale*sum/n,  var_pop = scale^2*(sumsq/n-(sum/n)^2).
    Std / ratios are reported as floats derived from those exact values.
  * Stored-match tolerance = checker packing envelope:
    |stored-computed| <= step + float32_ulp(stored), step=scale_factor
    (half-step quantization + half-step provider slack + 1 ulp).
    Std match uses the checker's variance-interval form (population;
    sample-variance variant also recorded).
  * Monthly/pooled aggregates are count-weighted: pooled mean of a
    population = (sum over files of exact rate-sums) / (sum of counts),
    pooled variance from pooled exact sumsq. No pixel pooling is needed
    beyond these exact sufficient statistics (except the binned
    distribution quantiles, resolution 0.01 mm/h, for 4 sample months).

Inputs: local .cache/rrqpe-audit/files/*.nc only (no downloads).
Outputs (this directory): per_file.csv, monthly_summary.csv,
aggregate_months.csv, series_2025.csv, sample_month_distributions.csv,
summary.json, REPORT.md (generated).
Run from repo root:  scripts/run_python.sh artifacts/rrqpe-moments-impact/evidence/bias/bias_quantification.py
"""
from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))
from ingest.rrqpe.reader import read_rrqpe  # noqa: E402
from ingest.rrqpe.checker import float32_ulp  # noqa: E402

OUT = Path(__file__).resolve().parent
FILES = sorted((REPO / ".cache/rrqpe-audit/files").glob("*.nc"))
SAMPLE_MONTHS = {"2025-02", "2025-04", "2025-07", "2025-10"}
BIN_W = 0.01          # mm/h, for pooled-pixel distribution quantiles
NBINS = 10000         # 0..100 mm/h

NAME_RE = re.compile(r"_s(\d{4})(\d{3})")


def month_of(name: str) -> str:
    m = NAME_RE.search(name)
    y, doy = int(m.group(1)), int(m.group(2))
    d = date(y, 1, 1) + timedelta(days=doy - 1)
    return f"{d.year:04d}-{d.month:02d}"


def pct(vals, q):
    v = [x for x in vals if x is not None and math.isfinite(x)]
    if not v:
        return None
    return float(np.percentile(np.asarray(v, dtype=float), q))


def stats(vals):
    v = [x for x in vals if x is not None and math.isfinite(x)]
    if not v:
        return {"n": 0, "min": None, "p10": None, "median": None, "p90": None, "max": None}
    return {"n": len(v), "min": float(np.min(v)), "p10": pct(v, 10),
            "median": pct(v, 50), "p90": pct(v, 90), "max": float(np.max(v))}


def classify(match_all: bool, match_pos: bool, stored_present: bool) -> str:
    if not stored_present:
        return "missing_stored"
    if match_all and match_pos:
        return "both"
    if match_all:
        return "all_only"
    if match_pos:
        return "pos_only"
    return "neither"


def std_match(stored, var_exact: Fraction, n: int, step: Fraction, population_only=False):
    """Checker form: computed variance inside [max(0,s-tol)^2,(s+tol)^2]."""
    if stored is None or var_exact is None:
        return None
    tol = step + float32_ulp(stored)
    lo = max(Fraction(0), stored - tol)
    hi = stored + tol
    pop_ok = lo * lo <= var_exact <= hi * hi
    if population_only:
        return pop_ok
    samp_ok = n > 1 and lo * lo <= var_exact * n / (n - 1) <= hi * hi
    return pop_ok or samp_ok


def q_from_binned(hist: np.ndarray, q: float):
    total = hist.sum()
    if total == 0:
        return None
    target = q * total
    cum = np.cumsum(hist)
    idx = int(np.searchsorted(cum, target))
    # Left edge of the containing 0.01 mm/h bin (no within-bin interpolation:
    # bin 0 is a point mass at DN=0, uniform interpolation would be wrong).
    return idx * BIN_W


def main():
    rows = []
    # pooled exact accumulators per month: counters -> [n, sum_rate, sumsq_rate]
    pooled = defaultdict(lambda: {"all": [0, Fraction(0), Fraction(0)],
                                  "pos": [0, Fraction(0), Fraction(0)],
                                  "rain1": [0, Fraction(0), Fraction(0)],
                                  "nfiles": 0})
    annual25 = {"all": [0, Fraction(0), Fraction(0)], "pos": [0, Fraction(0), Fraction(0)],
                "naive_decoded": [0, Fraction(0), Fraction(0)],
                "stored_lit": [0, Fraction(0)], "nfiles": 0, "n_pos_only_files": 0}
    sample_hist = {m: {"all": np.zeros(NBINS), "pos": np.zeros(NBINS)} for m in SAMPLE_MONTHS}
    scales_seen = set()

    for i, path in enumerate(FILES):
        if i % 100 == 0:
            print(f"{i}/{len(FILES)} {path.name}", flush=True)
        d = read_rrqpe(path)
        scale, offset = d.scale, d.offset
        scales_seen.add((scale.numerator, scale.denominator, offset.numerator, offset.denominator))
        dn_rain_min = math.floor((Fraction(1) - offset) / scale) + 1
        dn_outlier_min = -(-(Fraction(100) - offset) // scale)  # ceil for Fractions via //
        dn_outlier_min = int(dn_outlier_min) if not isinstance(dn_outlier_min, int) else dn_outlier_min
        # ceil((100-offset)/scale) exactly:
        dn_outlier_min = -((-(Fraction(100) - offset)) // scale)
        dn_outlier_min = int(dn_outlier_min)

        dn, dqf = d.dn, d.dqf
        good = (dqf == 0) & (dn != 65535)
        m_all = good & (dn < dn_outlier_min)
        sub = dn[m_all]
        n_all = int(sub.size)
        n_good_total = int(np.count_nonzero(good))
        if sub.size and int(sub.min()) < 0:
            raise RuntimeError(f"negative DN in moments subset: {path}")
        hist = np.bincount(sub, minlength=dn_outlier_min) if n_all else np.zeros(dn_outlier_min, dtype=np.int64)
        hl = hist.tolist()
        sum_dn = sum(idx * c for idx, c in enumerate(hl) if c)
        sumsq_dn = sum(idx * idx * c for idx, c in enumerate(hl) if c)
        n_zero = int(hl[0]) if hl else 0
        n_pos = n_all - n_zero
        nz = [idx for idx, c in enumerate(hl) if c]
        min_dn_all = nz[0] if nz else None
        max_dn_all = nz[-1] if nz else None
        pos_idx = [idx for idx in nz if idx > 0]
        min_dn_pos = pos_idx[0] if pos_idx else None
        # rain>=1 within <100 subset
        n_rain1_lt100 = int(sum(hl[dn_rain_min:])) if n_all else 0
        sum_dn_rain1 = sum(idx * c for idx, c in enumerate(hl) if c and idx >= dn_rain_min)
        sumsq_dn_rain1 = sum(idx * idx * c for idx, c in enumerate(hl) if c and idx >= dn_rain_min)
        n_rain1_good = int(np.count_nonzero(good & (dn >= dn_rain_min)))
        n_ge100_good = int(np.count_nonzero(good & (dn >= dn_outlier_min)))

        def rate_of(dnval):
            return None if dnval is None else offset + scale * dnval

        def mean_var(n, s_dn, ss_dn):
            if n == 0:
                return None, None
            mean = offset + scale * Fraction(s_dn, n)
            var = scale * scale * (Fraction(ss_dn, n) - Fraction(s_dn, n) ** 2)
            return mean, var

        mean_all, var_all = mean_var(n_all, sum_dn, sumsq_dn)
        mean_pos, var_pos = mean_var(n_pos, sum_dn, sumsq_dn)  # DN=0 adds 0 (offset=0 files)
        if offset != 0:  # general offset: pos sums exclude DN=0 terms (offset*s^2... redo)
            # sum over DN>0 equals all-sum minus n_zero*0 in DN space; mean formula with
            # offset uses DN sums only, so mean_pos above is already correct; var too.
            pass
        mean_rain1, var_rain1 = mean_var(n_rain1_lt100, sum_dn_rain1, sumsq_dn_rain1)
        std_all = math.sqrt(float(var_all)) if var_all is not None else None
        std_pos = math.sqrt(float(var_pos)) if var_pos is not None else None
        min_all_r, min_pos_r, max_all_r = rate_of(min_dn_all), rate_of(min_dn_pos), rate_of(max_dn_all)

        step = scale
        def within(stored, computed):
            if stored is None or computed is None:
                return None
            return abs(stored - computed) <= step + float32_ulp(stored)

        m_mean_all = within(d.stored_mean, mean_all)
        m_mean_pos = within(d.stored_mean, mean_pos)
        mean_class = classify(bool(m_mean_all), bool(m_mean_pos), d.stored_mean is not None)
        s_std_all_pop = std_match(d.stored_std, var_all, n_all, step, population_only=True)
        s_std_pos_pop = std_match(d.stored_std, var_pos, n_pos, step, population_only=True)
        s_std_all_any = std_match(d.stored_std, var_all, n_all, step)
        s_std_pos_any = std_match(d.stored_std, var_pos, n_pos, step)
        std_class_pop = classify(bool(s_std_all_pop), bool(s_std_pos_pop), d.stored_std is not None)
        std_class_any = classify(bool(s_std_all_any), bool(s_std_pos_any), d.stored_std is not None)
        m_min_all = within(d.stored_min, min_all_r)
        m_min_pos = within(d.stored_min, min_pos_r)
        min_class = classify(bool(m_min_all), bool(m_min_pos), d.stored_min is not None)

        f = (n_pos / n_all) if n_all else None
        ratio_mean = float(mean_pos / mean_all) if (mean_pos is not None and mean_all not in (None, Fraction(0))) else None
        ratio_std = (std_pos / std_all) if (std_pos is not None and std_all) else None
        ratio_mean_rain1 = float(mean_rain1 / mean_all) if (mean_rain1 is not None and mean_all not in (None, Fraction(0))) else None

        # --- DN=0 hidden-positive ambiguity quantities (rounding-to-nearest
        # packing model per checker: DN=0 <=> true float in [0, step/2)).
        stored_mean_f = float(d.stored_mean) if d.stored_mean is not None else None
        resid_pos_mm_h = (float(d.stored_mean - mean_pos) if (d.stored_mean is not None and mean_pos is not None) else None)
        resid_pos_steps = (resid_pos_mm_h / float(scale)) if resid_pos_mm_h is not None else None
        # implied hidden count if producer subset is float>0, hidden floats
        # averaging step/4 (midpoint of [0,step/2)), DN>=1 floats at decoded values:
        h_est = h_est_frac = h_max_env = None
        apriori_max_down_mm_h = apriori_hidden_sum_max = None
        if n_pos and n_all and d.stored_mean is not None and mean_pos is not None:
            sp_dec = float(mean_pos) * n_pos  # decoded DN>0 rate-sum (offset~0; exact when offset=0)
            denom = stored_mean_f - 0.25 * float(scale)
            if denom > 0:
                h_est = (sp_dec - stored_mean_f * n_pos) / denom
                h_est_frac = h_est / n_pos
            tol = float(step + float32_ulp(d.stored_mean))
            # Largest hidden count h still consistent with the stored mean
            # inside the checker envelope, worst case over quantization:
            # max achievable float>0 mean for given h is
            # (S_dec + step/2*npos + step/2*h)/(npos+h) (DN>=1 floats at most
            # step/2 above decoded, hidden floats at most step/2), decreasing
            # in h; require it >= stored-tol and solve for h.
            lo_mean = stored_mean_f - tol
            denom_h = lo_mean - 0.5 * float(scale)
            if denom_h > 0:
                h_max_env = (sp_dec + 0.5 * float(scale) * n_pos - lo_mean * n_pos) / denom_h
            apriori_max_down_mm_h = float(mean_pos) * (n_zero / n_all) if n_all else None
            apriori_hidden_sum_max = n_zero * 0.5 * float(scale)

        stored_min_f = float(d.stored_min) if d.stored_min is not None else None
        row = {
            "file": path.name, "month": month_of(path.name),
            "scale": float(scale), "offset": float(offset),
            "dn_rain_min": dn_rain_min, "dn_outlier_min": dn_outlier_min,
            "n_good_total": n_good_total, "n_all_lt100": n_all, "n_zero_lt100": n_zero,
            "n_pos_lt100": n_pos, "n_rain1_lt100": n_rain1_lt100, "n_rain1_good": n_rain1_good,
            "n_ge100_good": n_ge100_good,
            "f_pos": f,
            "f_rain1_of_all_lt100": (n_rain1_lt100 / n_all) if n_all else None,
            "mean_all": float(mean_all) if mean_all is not None else None,
            "mean_pos": float(mean_pos) if mean_pos is not None else None,
            "mean_rain1_lt100": float(mean_rain1) if mean_rain1 is not None else None,
            "ratio_mean_pos_over_all": ratio_mean,
            "ratio_mean_rain1_over_all": ratio_mean_rain1,
            "std_all_pop": std_all, "std_pos_pop": std_pos, "ratio_std_pos_over_all": ratio_std,
            "min_all_decoded": float(min_all_r) if min_all_r is not None else None,
            "min_pos_decoded": float(min_pos_r) if min_pos_r is not None else None,
            "min_pos_dn": min_dn_pos, "max_all_decoded": float(max_all_r) if max_all_r is not None else None,
            "stored_mean": stored_mean_f,
            "stored_std": float(d.stored_std) if d.stored_std is not None else None,
            "stored_min": stored_min_f,
            "stored_max": float(d.stored_max) if d.stored_max is not None else None,
            "resid_stored_minus_mean_all_mm_h": float(d.stored_mean - mean_all) if (d.stored_mean is not None and mean_all is not None) else None,
            "resid_stored_minus_mean_pos_mm_h": resid_pos_mm_h,
            "resid_stored_minus_mean_pos_steps": resid_pos_steps,
            "mean_class": mean_class, "std_class_pop": std_class_pop, "std_class_any": std_class_any,
            "min_class": min_class,
            "stored_min_over_scale": (stored_min_f / float(scale)) if stored_min_f is not None else None,
            "stored_min_lt_half_scale": (stored_min_f < 0.5 * float(scale)) if stored_min_f is not None else None,
            "stored_min_lt_scale": (stored_min_f < float(scale)) if stored_min_f is not None else None,
            "stored_min_eq_zero": (stored_min_f == 0.0) if stored_min_f is not None else None,
            "dn0_hidden_h_est": h_est, "dn0_hidden_h_est_frac_of_npos": h_est_frac,
            "dn0_h_max_consistent_envelope": h_max_env,
            "dn0_h_max_frac_of_npos": (h_max_env / n_pos) if (h_max_env is not None and n_pos) else None,
            "dn0_apriori_max_downward_mm_h": apriori_max_down_mm_h,
            "dn0_apriori_hidden_sum_max_mm_h_pix": apriori_hidden_sum_max,
            "sum_dn_all_lt100": sum_dn, "sumsq_dn_all_lt100": sumsq_dn,
        }
        rows.append(row)

        # pooled accumulators (exact rate sums)
        def acc(key_pool, pop, n, s_dn, ss_dn):
            if n == 0:
                return
            s_rate = n * offset + scale * s_dn
            ss_rate = n * offset * offset + 2 * offset * scale * s_dn + scale * scale * ss_dn
            a = key_pool[pop]
            a[0] += n; a[1] += s_rate; a[2] += ss_rate

        mo = row["month"]
        acc(pooled[mo], "all", n_all, sum_dn, sumsq_dn)
        acc(pooled[mo], "pos", n_pos, sum_dn, sumsq_dn)
        acc(pooled[mo], "rain1", n_rain1_lt100, sum_dn_rain1, sumsq_dn_rain1)
        pooled[mo]["nfiles"] += 1

        # naive populations: pos only where stored mean matches pos-only
        if mean_class == "pos_only":
            pop_n, pop_s, pop_ss = n_pos, sum_dn, sumsq_dn
        else:
            pop_n, pop_s, pop_ss = n_all, sum_dn, sumsq_dn

        if mo.startswith("2025"):
            acc(annual25, "all", n_all, sum_dn, sumsq_dn)
            acc(annual25, "pos", n_pos, sum_dn, sumsq_dn)
            acc(annual25, "naive_decoded", pop_n, pop_s, pop_ss)
            annual25["nfiles"] += 1
            annual25["n_pos_only_files"] += int(mean_class == "pos_only")
            if d.stored_mean is not None and pop_n:
                annual25["stored_lit"][0] += pop_n
                annual25["stored_lit"][1] += d.stored_mean * pop_n

        if mo in SAMPLE_MONTHS:
            mapping = np.floor(((float(offset) + float(scale) * np.arange(dn_outlier_min, dtype=float)) / BIN_W)).astype(np.int64)
            np.clip(mapping, 0, NBINS - 1, out=mapping)
            w_all = np.asarray(hl[:dn_outlier_min], dtype=float)
            sample_hist[mo]["all"] += np.bincount(mapping, weights=w_all, minlength=NBINS)
            if dn_outlier_min > 1:
                sample_hist[mo]["pos"] += np.bincount(mapping[1:], weights=w_all[1:], minlength=NBINS)

    # ---------- write per_file.csv ----------
    fields = list(rows[0].keys())
    with open(OUT / "per_file.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    by_month = defaultdict(list)
    for r in rows:
        by_month[r["month"]].append(r)

    def pooled_moments(a):
        n, s, ss = a
        if n == 0:
            return None, None, None
        mean = s / n
        var = ss / n - mean * mean
        return float(mean), math.sqrt(float(var)) if var > 0 else 0.0, n

    # ---------- monthly_summary.csv ----------
    month_rows = []
    for mo in sorted(by_month):
        rs = by_month[mo]
        from collections import Counter
        mc = Counter(r["mean_class"] for r in rs)
        # literal stored monthly (count-weighted by inferred stored population)
        num = Fraction(0); den = 0; num_dec = Fraction(0); den_dec = 0
        for r in rs:
            if r["mean_class"] == "pos_only":
                wgt, ssum = r["n_pos_lt100"], (r["mean_pos"] or 0) * r["n_pos_lt100"]
            else:
                wgt, ssum = r["n_all_lt100"], (r["mean_all"] or 0) * r["n_all_lt100"]
            den_dec += wgt; num_dec += Fraction(ssum).limit_denominator(10**12) if False else Fraction(0)
            if r["stored_mean"] is not None and wgt:
                den += wgt; num += Fraction(r["stored_mean"]) * wgt
        p_all = pooled[mo]["all"]; p_pos = pooled[mo]["pos"]
        mean_all_p, std_all_p, n_all_p = pooled_moments(p_all)
        mean_pos_p, std_pos_p, n_pos_p = pooled_moments(p_pos)
        month_rows.append({
            "month": mo, "n_files": len(rs),
            "n_mean_pos_only": mc.get("pos_only", 0), "n_mean_all_only": mc.get("all_only", 0),
            "n_mean_both": mc.get("both", 0), "n_mean_neither": mc.get("neither", 0),
            "n_mean_missing": mc.get("missing_stored", 0),
            "median_ratio_mean": pct([r["ratio_mean_pos_over_all"] for r in rs], 50),
            "p10_ratio_mean": pct([r["ratio_mean_pos_over_all"] for r in rs], 10),
            "p90_ratio_mean": pct([r["ratio_mean_pos_over_all"] for r in rs], 90),
            "median_ratio_std": pct([r["ratio_std_pos_over_all"] for r in rs], 50),
            "p10_ratio_std": pct([r["ratio_std_pos_over_all"] for r in rs], 10),
            "p90_ratio_std": pct([r["ratio_std_pos_over_all"] for r in rs], 90),
            "median_f_pos": pct([r["f_pos"] for r in rs], 50),
            "p10_f_pos": pct([r["f_pos"] for r in rs], 10),
            "p90_f_pos": pct([r["f_pos"] for r in rs], 90),
            "pooled_mean_all": mean_all_p, "pooled_mean_pos": mean_pos_p,
            "pooled_ratio_mean": (mean_pos_p / mean_all_p) if (mean_pos_p is not None and mean_all_p) else None,
            "pooled_std_all": std_all_p, "pooled_std_pos": std_pos_p,
            "pooled_ratio_std": (std_pos_p / std_all_p) if (std_pos_p is not None and std_all_p) else None,
            "pooled_f_pos": (n_pos_p / n_all_p) if n_all_p else None,
            "stored_literal_monthly_mean": float(num / den) if den else None,
            "naive_relative_error_vs_all_pct": ((float(num / den) / mean_all_p - 1) * 100) if (den and mean_all_p) else None,
            "max_ratio_mean": max([r["ratio_mean_pos_over_all"] for r in rs if r["ratio_mean_pos_over_all"] is not None], default=None),
            "min_ratio_mean": min([r["ratio_mean_pos_over_all"] for r in rs if r["ratio_mean_pos_over_all"] is not None], default=None),
        })
    with open(OUT / "monthly_summary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(month_rows[0].keys()))
        w.writeheader(); w.writerows(month_rows)

    # monthly literal/decoded naive series rebuilt exactly from per-file rows
    # (stored fraction weights; decoded uses float means of exact fractions)
    # NOTE monthly_summary stored_literal uses reader Fractions in-loop above.

    # ---------- aggregate_months.csv (sample months pooled) ----------
    agg_rows = []
    for mo in sorted(SAMPLE_MONTHS):
        mr = next(r for r in month_rows if r["month"] == mo)
        agg_rows.append({k: mr[k] for k in
                         ["month", "n_files", "pooled_mean_all", "pooled_mean_pos", "pooled_ratio_mean",
                          "pooled_std_all", "pooled_std_pos", "pooled_ratio_std", "pooled_f_pos",
                          "stored_literal_monthly_mean", "naive_relative_error_vs_all_pct"]})
    with open(OUT / "aggregate_months.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(agg_rows[0].keys()))
        w.writeheader(); w.writerows(agg_rows)

    # ---------- 2025 series (consistent all vs naive literal stored) ----------
    series = []
    for mr in month_rows:
        if mr["month"].startswith("2025"):
            series.append({"month": mr["month"],
                           "consistent_all_good_pooled_mean": mr["pooled_mean_all"],
                           "naive_stored_literal_mean": mr["stored_literal_monthly_mean"],
                           "naive_rel_error_pct": mr["naive_relative_error_vs_all_pct"],
                           "pooled_positive_only_mean_counterfactual": mr["pooled_mean_pos"],
                           "definition_effect_pos_minus_all_mm_h": (mr["pooled_mean_pos"] - mr["pooled_mean_all"]) if mr["pooled_mean_pos"] is not None else None,
                           "n_mean_pos_only_files": mr["n_mean_pos_only"],
                           "n_mean_all_only_files": mr["n_mean_all_only"],
                           "n_mean_both_files": mr["n_mean_both"]})
    with open(OUT / "series_2025.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(series[0].keys()))
        w.writeheader(); w.writerows(series)

    def slope(pts):  # pts list of (x, y|None)
        xs = np.array([p[0] for p in pts], float); ys = np.array([p[1] for p in pts], float)
        return float(np.polyfit(xs, ys, 1)[0])

    jan_jun = series[:6]
    idx = {s["month"]: i for i, s in enumerate(series)}
    may_all = next(s for s in series if s["month"] == "2025-05")["consistent_all_good_pooled_mean"]
    jun_all = next(s for s in series if s["month"] == "2025-06")["consistent_all_good_pooled_mean"]
    may_naive = next(s for s in series if s["month"] == "2025-05")["naive_stored_literal_mean"]
    jun_naive = next(s for s in series if s["month"] == "2025-06")["naive_stored_literal_mean"]
    may_eff = next(s for s in series if s["month"] == "2025-05")["definition_effect_pos_minus_all_mm_h"]
    jun_eff = next(s for s in series if s["month"] == "2025-06")["definition_effect_pos_minus_all_mm_h"]

    a_all_mean, a_all_std, a_all_n = pooled_moments(annual25["all"])
    a_pos_mean, a_pos_std, a_pos_n = pooled_moments(annual25["pos"])
    a_naive_dec_mean, _, a_naive_dec_n = pooled_moments(annual25["naive_decoded"])
    a_stored_lit = float(annual25["stored_lit"][1] / annual25["stored_lit"][0]) if annual25["stored_lit"][0] else None

    # ---------- eras ----------
    early_jan_may = [r for r in rows if "2025-01" <= r["month"] <= "2025-05"]
    early_pos = [r for r in early_jan_may if r["mean_class"] == "pos_only"]
    late = [r for r in rows if r["month"] >= "2025-07"]
    june = [r for r in rows if r["month"] == "2025-06"]

    def era_summary(rs):
        return {
            "n_files": len(rs),
            "ratio_mean": stats([r["ratio_mean_pos_over_all"] for r in rs]),
            "ratio_std": stats([r["ratio_std_pos_over_all"] for r in rs]),
            "f_pos": stats([r["f_pos"] for r in rs]),
            "mean_class_counts": dict(__import__("collections").Counter(r["mean_class"] for r in rs)),
            "std_class_pop_counts": dict(__import__("collections").Counter(r["std_class_pop"] for r in rs)),
            "std_class_any_counts": dict(__import__("collections").Counter(r["std_class_any"] for r in rs)),
            "min_class_counts": dict(__import__("collections").Counter(r["min_class"] for r in rs)),
        }

    def worst(rs, key, reverse=True):
        v = sorted([r for r in rs if r[key] is not None], key=lambda r: r[key], reverse=reverse)
        return [{"file": r["file"], "month": r["month"], key: r[key],
                 "mean_all": r["mean_all"], "mean_pos": r["mean_pos"],
                 "f_pos": r["f_pos"], "stored_mean": r["stored_mean"]} for r in v[:5]]

    # ---------- sample-month pixel distributions ----------
    dist_rows = []
    dist_json = {}
    for mo in sorted(SAMPLE_MONTHS):
        entry = {}
        for pop in ("all", "pos"):
            h = sample_hist[mo][pop]
            entry[pop] = {"n": float(h.sum()),
                          "quantiles_mm_h": {str(q): q_from_binned(h, q) for q in (0.5, 0.75, 0.9, 0.95, 0.99, 0.999)},
                          "frac_ge_1mm_h": float(h[100:].sum() / h.sum()) if h.sum() else None,
                          "frac_ge_10mm_h": float(h[1000:].sum() / h.sum()) if h.sum() else None}
            for q, val in entry[pop]["quantiles_mm_h"].items():
                dist_rows.append({"month": mo, "population": pop, "quantile": q, "rate_mm_h": val,
                                  "frac_ge_1": entry[pop]["frac_ge_1mm_h"], "frac_ge_10": entry[pop]["frac_ge_10mm_h"]})
        dist_json[mo] = entry
    with open(OUT / "sample_month_distributions.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["month", "population", "quantile", "rate_mm_h", "frac_ge_1", "frac_ge_10"])
        w.writeheader(); w.writerows(dist_rows)

    # ---------- docs worked example: file with stored mean closest to 8.44438 ----------
    ex = min(rows, key=lambda r: abs((r["stored_mean"] or 1e9) - 8.44438))
    # ---------- minimum field ----------
    def min_summary(rs, label):
        return {"label": label, "n_files": len(rs),
                "n_stored_min_eq_zero": sum(1 for r in rs if r["stored_min_eq_zero"]),
                "n_stored_min_lt_half_scale": sum(1 for r in rs if r["stored_min_lt_half_scale"]),
                "n_stored_min_lt_scale": sum(1 for r in rs if r["stored_min_lt_scale"]),
                "n_files_with_any_zero_pixel_min_all_eq_0": sum(1 for r in rs if r["n_zero_lt100"] > 0),
                "n_files_no_zero_pixel": sum(1 for r in rs if r["n_zero_lt100"] == 0),
                "stored_min_over_scale": stats([r["stored_min_over_scale"] for r in rs]),
                "min_class_counts": dict(__import__("collections").Counter(r["min_class"] for r in rs)),
                "stored_min_mm_h": stats([r["stored_min"] for r in rs])}

    summary = {
        "files_processed": len(rows),
        "distinct_scale_offset_combos": [{"scale": s[0] / s[1], "offset": s[2] / s[3]} for s in sorted(scales_seen)],
        "dn_rain_min_values": sorted({r["dn_rain_min"] for r in rows}),
        "dn_outlier_min_range": [min(r["dn_outlier_min"] for r in rows), max(r["dn_outlier_min"] for r in rows)],
        "mean_class_counts_all_files": dict(__import__("collections").Counter(r["mean_class"] for r in rows)),
        "early_jan_may_2025_all_files": era_summary(early_jan_may),
        "early_positive_era_pos_only_files": era_summary(early_pos),
        "june_2025_mixed_month": era_summary(june),
        "late_from_2025_07": era_summary(late),
        "worst_ratio_mean_early_pos": worst(early_pos, "ratio_mean_pos_over_all"),
        "best_ratio_mean_early_pos": worst(early_pos, "ratio_mean_pos_over_all", reverse=False),
        "worst_ratio_std_early_pos": worst(early_pos, "ratio_std_pos_over_all"),
        "smallest_f_early_pos": worst(early_pos, "f_pos", reverse=False),
        "offset_all_zero": all(r["offset"] == 0.0 for r in rows),
        "identity_check_ratio_mean_times_f": "with offset=0, mean_pos/mean_all == 1/f exactly (same DN-sum, DN=0 adds 0)",
        "aggregate_sample_months": agg_rows,
        "series_jan_jun_2025": jan_jun,
        "step_may_to_jun": {
            "consistent_all_may": may_all, "consistent_all_jun": jun_all,
            "consistent_step_jun_minus_may": jun_all - may_all,
            "naive_stored_may": may_naive, "naive_stored_jun": jun_naive,
            "naive_step_jun_minus_may": jun_naive - may_naive,
            "artificial_component_of_step": (jun_naive - may_naive) - (jun_all - may_all),
            "definition_effect_may_pos_minus_all": may_eff,
            "definition_effect_june_counterfactual_pos_minus_all": jun_eff,
            "naive_step_pct_of_consistent_may": ((jun_naive - may_naive) / may_all * 100) if may_all else None,
            "consistent_step_pct_of_consistent_may": ((jun_all - may_all) / may_all * 100) if may_all else None,
            "artificial_pct_of_consistent_may": (((jun_naive - may_naive) - (jun_all - may_all)) / may_all * 100) if may_all else None,
        },
        "trend_slopes_mm_h_per_month": {
            "jan_jun_2025_consistent_all": slope([(i, s["consistent_all_good_pooled_mean"]) for i, s in enumerate(jan_jun)]),
            "jan_jun_2025_naive_stored": slope([(i, s["naive_stored_literal_mean"]) for i, s in enumerate(jan_jun)]),
            "jan_dec_2025_consistent_all": slope([(i, s["consistent_all_good_pooled_mean"]) for i, s in enumerate(series)]),
            "jan_dec_2025_naive_stored": slope([(i, s["naive_stored_literal_mean"]) for i, s in enumerate(series)]),
        },
        "annual_2025_sampled_files_only": {
            "n_files": annual25["nfiles"], "n_pos_only_files": annual25["n_pos_only_files"],
            "pooled_all_good_mean": a_all_mean, "pooled_all_good_n": a_all_n,
            "pooled_positive_only_mean": a_pos_mean,
            "naive_decoded_definition_switch_mean": a_naive_dec_mean,
            "naive_stored_literal_mean": a_stored_lit,
            "naive_stored_bias_pct_vs_all": ((a_stored_lit / a_all_mean - 1) * 100) if a_stored_lit else None,
            "naive_decoded_bias_pct_vs_all": ((a_naive_dec_mean / a_all_mean - 1) * 100) if a_naive_dec_mean else None,
            "note": "672 local files are the 10th+15th-day audit frames, not a continuous archive; 'annual' = pooled over sampled 2025 files only.",
        },
        "monthly_max_jan_jun": {
            "consistent_argmax_month": max(jan_jun, key=lambda s: s["consistent_all_good_pooled_mean"])["month"],
            "naive_argmax_month": max(jan_jun, key=lambda s: s["naive_stored_literal_mean"])["month"],
        },
        "docs_worked_example_closest_file": {k: ex[k] for k in
            ["file", "month", "n_all_lt100", "n_pos_lt100", "n_zero_lt100", "f_pos", "scale",
             "mean_all", "mean_pos", "ratio_mean_pos_over_all", "stored_mean",
             "resid_stored_minus_mean_all_mm_h", "resid_stored_minus_mean_pos_mm_h",
             "resid_stored_minus_mean_pos_steps", "mean_class", "stored_min", "stored_min_over_scale",
             "min_pos_decoded", "min_class", "dn0_hidden_h_est", "dn0_hidden_h_est_frac_of_npos",
             "dn0_h_max_consistent_envelope", "dn0_h_max_frac_of_npos", "dn0_apriori_max_downward_mm_h"]},
        "dn0_ambiguity_early_pos_only": {
            "resid_stored_minus_mean_pos_steps": stats([r["resid_stored_minus_mean_pos_steps"] for r in early_pos]),
            "dn0_hidden_h_est_frac_of_npos": stats([r["dn0_hidden_h_est_frac_of_npos"] for r in early_pos]),
            "dn0_h_max_frac_of_npos_envelope_bound": stats([r["dn0_h_max_frac_of_npos"] for r in early_pos]),
            "dn0_apriori_worst_case_downward_mm_h": stats([r["dn0_apriori_max_downward_mm_h"] for r in early_pos]),
            "n_files_stored_min_lt_half_scale": sum(1 for r in early_pos if r["stored_min_lt_half_scale"]),
            "note": ("A-priori bound assumes every DN=0 pixel hides a positive float (worst case, counts only): "
                     "float>0 mean could collapse toward mean_pos*f. Realised bound: largest h whose maximum "
                     "achievable float>0 mean, (S_dec+step/2*npos+step/2*h)/(npos+h), still reaches stored-tol "
                     "(checker envelope = 1 step + 1 float32 ulp). stored_min < step/2 in a file proves at least "
                     "one DN=0 pixel had float in (0,step/2) under the rounding model, i.e. the producer's "
                     "positive population for the minimum included DN=0 floats."),
        },
        "minimum_field": {
            "early_pos_only": min_summary(early_pos, "early positive-era"),
            "june_2025": min_summary(june, "june 2025"),
            "late_from_2025_07": min_summary(late, "late all-good era"),
        },
        "sample_month_pixel_distributions": dist_json,
        "definitions": {
            "good": "DQF==0 and DN!=65535",
            "all_lt100": "good and DN<ceil(100/scale) (offset=0 in all files)",
            "pos_lt100": "all_lt100 and DN>0",
            "rain1": "DN>=floor(1/scale)+1 (=656)",
            "std": "population std unless labelled sample-variant envelope check",
            "pooled_monthly": "exact rate-sums / exact counts across files in month",
            "naive_stored_literal_monthly": "sum(stored_mean_i * n_pop_i)/sum(n_pop_i), n_pop = n_pos if file class pos_only else n_all",
            "sample_month_quantiles": "left edge of containing 0.01 mm/h bin from pooled DN histograms (no within-bin interpolation)",
            "june_2025_in_this_sample": "32/32 files all_only for mean/std; the May->June boundary in these audit frames is sharp (unsampled days between frames cannot be located from this set alone)",
        },
        "files_with_any_zero_pixel_and_min_all_decoded_zero": {
            "n_files": sum(1 for r in rows if r["n_zero_lt100"] > 0),
            "of": len(rows),
            "all_min_all_decoded_eq_zero": all(r["min_all_decoded"] == 0.0 for r in rows if r["n_zero_lt100"] > 0),
        },
    }
    with open(OUT / "summary.json", "w") as fh:
        json.dump(summary, fh, indent=2, default=str)
    print(json.dumps({k: summary[k] for k in ["files_processed", "mean_class_counts_all_files",
          "early_positive_era_pos_only_files", "step_may_to_jun", "annual_2025_sampled_files_only"]}, indent=2, default=str))


if __name__ == "__main__":
    main()
