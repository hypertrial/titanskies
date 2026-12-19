"""Aggregate evidence/external-sats/{downloads.json,dump-*.json,prepass.jsonl,sample-*.json}
into per-file-table.json. Also computes supplementary rawP0 pixel minima (eligible mask + DQF0 +
not-fill, IGNORING pixel valid_range) with h5py, to separate the 2019 valid_range-75 effect.
Read-only vs .nc inputs."""
import json, hashlib
from pathlib import Path
from fractions import Fraction
import h5py, numpy as np

BASE = Path(__file__).parent
NC = BASE / "nc"
QUANT = {"temperature": ("Temp", "temperature", [10, 30]),
         "area": ("Area", "area", [10, 30]),
         "power": ("Power", "radiative_power", [10, 13, 14, 30, 33, 34])}

def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
    return h.hexdigest()

def raw_p0(path):
    out = {}
    with h5py.File(path, "r") as f:
        mask = np.asarray(f["Mask"][()]); dqf = np.asarray(f["DQF"][()])
        for qname, (var, suffix, elig) in QUANT.items():
            ds = f[var]; raw = np.asarray(ds[()])
            attrs = {k: ds.attrs[k] for k in ds.attrs}
            scale = attrs.get("scale_factor"); offset = attrs.get("add_offset", 0)
            fill = attrs.get("_FillValue")
            def _f(x): return float(np.asarray(x).reshape(-1)[0])
            if scale is not None: scale = _f(scale)
            offset = _f(offset)
            if fill is not None: fill = _f(fill)
            if scale is not None:
                decoded = raw.astype(np.float64) * float(scale) + float(offset)
                present = np.ones(raw.shape, bool)
                if fill is not None: present &= raw.astype(np.int64) != int(fill)
            else:
                decoded = raw.astype(np.float64)
                present = np.isfinite(decoded)
                if fill is not None: present &= decoded != float(fill)
            sel = np.isin(mask, elig) & (dqf == 0) & present
            n = int(sel.sum())
            out[qname] = {"n": n, "minimum_float": float(decoded[sel].min()) if n else None,
                          "mean_float": float(decoded[sel].mean()) if n else None,
                          "maximum_float": float(decoded[sel].max()) if n else None,
                          "pixel_var": {"dtype": str(ds.dtype),
                                        "scale_factor": float(scale) if scale is not None else None,
                                        "add_offset": float(offset) if np.ndim(offset) == 0 else offset,
                                        "_FillValue": float(fill) if fill is not None and np.ndim(fill) == 0 else fill,
                                        "valid_range": [float(x) for x in np.asarray(attrs.get("valid_range", [])).reshape(-1)] if "valid_range" in attrs else None}}
    return out

def main():
    downloads = {r["file"]: r for r in json.loads((BASE / "downloads.json").read_text())}
    prepass = {}
    for line in (BASE / "prepass.jsonl").read_text().splitlines():
        if line.strip():
            d = json.loads(line); prepass[d["name"]] = d
    rows = []
    for name in sorted(downloads):
        dl = downloads[name]
        dump = json.loads((BASE / f"dump-{Path(name).stem}.json").read_text())
        sample = json.loads((BASE / f"sample-{Path(name).stem}.json").read_text())
        ga = dump["global_attributes"]
        file_sha = sha(NC / name)
        rp0 = raw_p0(NC / name)
        per_q = {}
        for qname, (var, suffix, elig) in QUANT.items():
            pre = prepass[name][qname]
            smin_var = dump["variables"].get(f"minimum_fire_{suffix}", {})
            p0 = sample["populations"]["quantities"][qname]["populations"]["P0_ours"]
            rep_min = pre.get("minimum"); cnt = pre.get("count")
            p0_min = p0.get("minimum_float"); raw_min = rp0[qname]["minimum_float"]
            def eq(a, b): return None if (a is None or b is None) else bool(float(a) == float(b))
            def tracks(rep, pix):
                if rep is None or pix is None: return None
                if float(rep) == float(pix): return "exact"
                rel = abs(float(rep) - float(pix)) / max(abs(float(pix)), 1e-30)
                return "near_rel_lt_1pct" if rel < 0.01 else "far"
            if cnt == 0:
                verdict_q = f"EMPTY_reported_min={rep_min}"
            elif rep_min == 0.0:
                verdict_q = "ZERO_PLACEHOLDER_NONEMPTY" if (p0_min or raw_min) not in (None, 0.0) else "ZERO_other_check"
            elif rep_min == -999.0:
                verdict_q = "FILL_MINUS999_NONEMPTY_other"
            elif eq(rep_min, p0_min):
                verdict_q = "COUNTEREXAMPLE_nonzero_tracks_P0_exact"
            elif eq(rep_min, raw_min):
                verdict_q = "COUNTEREXAMPLE_nonzero_tracks_rawpixel_exact_not_P0validrange"
            elif tracks(rep_min, raw_min) == "near_rel_lt_1pct":
                verdict_q = "COUNTEREXAMPLE_nonzero_near_tracks_rawpixel_rel_lt_1pct_not_exact"
            else:
                verdict_q = "NONZERO_other_mismatch_far_from_pixel_min"
            per_q[qname] = {
                "reported_scalars_raw": {"minimum": pre.get("minimum"), "mean": pre.get("mean"),
                                         "maximum": pre.get("maximum"), "standard_deviation": pre.get("standard_deviation"),
                                         "count": pre.get("count")},
                "minimum_summary_var": {"dtype": smin_var.get("dtype"), "values": smin_var.get("values"),
                                        "float32_bits": smin_var.get("float32_bits"),
                                        "attributes": {k: smin_var.get("attributes", {}).get(k) for k in ("_FillValue", "valid_range", "units", "long_name")}},
                "pixel_P0_from_sample": p0,
                "pixel_rawP0_supplementary_validrange_ignored": rp0[qname],
                "pixel_var_meta_from_sample": sample["populations"]["quantities"][qname]["variable_meta"],
                "reported_min_eq_P0min_exact_float": eq(rep_min, p0_min),
                "reported_min_eq_rawP0min_exact_float": eq(rep_min, raw_min),
                "reported_min_minus_P0min": (float(rep_min) - float(p0_min)) if (rep_min is not None and p0_min is not None) else None,
                "reported_min_minus_rawP0min": (float(rep_min) - float(raw_min)) if (rep_min is not None and raw_min is not None) else None,
                "reported_min_float32_bits": int(np.float32(rep_min).view(np.int32)) if rep_min is not None else None,
                "tracks_P0": tracks(rep_min, p0_min), "tracks_rawP0": tracks(rep_min, raw_min),
                "prod_verification": sample["prod"]["quantities"][qname].get("verification"),
                "prod_reported": sample["prod"]["quantities"][qname].get("reported"),
                "prod_recomputed": sample["prod"]["quantities"][qname].get("recomputed"),
                "verdict": verdict_q,
            }
        verdicts = [v["verdict"] for v in per_q.values()]
        if any(v.startswith("COUNTEREXAMPLE") for v in verdicts): file_verdict = "COUNTEREXAMPLE"
        elif any(v.startswith("ZERO_PLACEHOLDER") for v in verdicts): file_verdict = "ZERO_PLACEHOLDER_NONEMPTY"
        elif all(v.startswith("EMPTY") for v in verdicts): file_verdict = "EMPTY_ALL"
        else: file_verdict = "OTHER"
        rows.append({
            "label_from_download": dl.get("label"), "bucket": dl.get("bucket"), "s3_key": dl.get("key"), "url": dl.get("url"),
            "file": name, "size_bytes": (NC / name).stat().st_size, "sha256_recomputed": file_sha,
            "sha256_download_record": dl.get("sha256"), "sha_matches_download_record": file_sha == dl.get("sha256"),
            "sha256_dump_header": dump.get("sha256"),
            "satellite_platform_ID": ga.get("platform_ID"), "instrument_ID": ga.get("instrument_ID"),
            "scene_id": ga.get("scene_id"), "mode_timeline_id": ga.get("timeline_id"),
            "dataset_name": ga.get("dataset_name"), "production_data_source": ga.get("production_data_source"),
            "date_created": ga.get("date_created"), "time_coverage_start": ga.get("time_coverage_start"),
            "product_from_filename": "FDCF_fulldisk" if "-FDCF-" in name else ("FDCC_CONUS" if "-FDCC-" in name else "unknown"),
            "quantities": per_q, "file_verdict": file_verdict,
            "sample_cmd_status": "exit 0 (see sample-<file>.json; prod decoder accepted)",
        })
    out = {"files_aggregated": len(rows), "rows": rows,
           "notes": ["reported_scalars_raw from forensics prepass (h5py raw float, no scaling on summary vars).",
                     "pixel_P0_from_sample = forensics sample populations.P0_ours (file valid_range applied).",
                     "pixel_rawP0_supplementary ignores pixel valid_range, keeps eligible-mask+DQF0+not-fill.",
                     "Production decoder accepted every sampled file (sample exit 0, no err) incl. 2019 and FDCF."]}
    (BASE / "per-file-table.json").write_text(json.dumps(out, indent=1))
    print(f"{'file':92} {'verdict':28} Tmin/cnt Amin/cnt Pmin/cnt  (P0Pmin rawP0Pmin)")
    for r in rows:
        q = r["quantities"]
        print(f"{r['file'][:92]:92} {r['file_verdict']:28} "
              f"{q['temperature']['reported_scalars_raw']['minimum']}/{q['temperature']['reported_scalars_raw']['count']} "
              f"{q['area']['reported_scalars_raw']['minimum']}/{q['area']['reported_scalars_raw']['count']} "
              f"{q['power']['reported_scalars_raw']['minimum']}/{q['power']['reported_scalars_raw']['count']}  "
              f"P0={q['power']['pixel_P0_from_sample'].get('minimum_float')} raw={q['power']['pixel_rawP0_supplementary_validrange_ignored']['minimum_float']}")
    print("wrote", BASE / "per-file-table.json", (BASE / "per-file-table.json").stat().st_size)

if __name__ == "__main__":
    main()
