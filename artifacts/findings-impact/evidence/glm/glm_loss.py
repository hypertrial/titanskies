"""GLM event_time_offset [0,20]-filter loss quantification (unsigned packed decode).

Reads local files only. Per-file scale_factor/add_offset/_Unsigned from attrs.
Decoded t = raw_uint16 * scale + offset. Negative <=> t < 0 (equivalently
raw < -offset/scale). Event-level loss = drop events with t<0.
Flash-level loss = flash lost iff ALL its constituent events have t<0
(survives if >=1 event in [0,20]). Group-level analogous.
Energy loss uses decoded event_energy (flash_energy for flash-level).
"""
from __future__ import annotations
import collections, datetime, glob, json
from pathlib import Path
import h5py, numpy as np

ROOT = Path(__file__).resolve().parents[4]  # titanskies/
OUT = Path(__file__).resolve().parent

def u16(d):
    raw = np.asarray(d[...])
    return raw.view(np.uint16) if raw.dtype.kind == "i" else raw.astype(np.uint16)

def f32(d, name, default):
    v = d.attrs.get(name, default)
    return float(np.float32(np.asarray(v).reshape(-1)[0]))

def main():
    pools = {}
    for p in sorted((ROOT/".cache/glm-audit/files").glob("*.nc")): pools[p.name] = ("glm-audit-2026", p)
    for p in sorted((ROOT/"artifacts/next-frontiers-investigation/evidence/crossfile/downloads").glob("*GLM*.nc")):
        pools.setdefault(p.name, ("crossfile-2025", p))
    for p in sorted((ROOT/".cache/glm-preflight").glob("*.nc")):
        pools.setdefault(p.name, ("glm-preflight", p))
    files = [v[1] for v in pools.values()]; srcs = [v[0] for v in pools.values()]

    agg = collections.Counter()
    by_month = collections.defaultdict(collections.Counter)
    by_hour = collections.defaultdict(collections.Counter)
    by_src = collections.defaultdict(collections.Counter)
    hist = collections.Counter()
    scales = collections.Counter()
    all_neg_e, all_e = [], []          # for energy-quartile pass
    files_meta = []
    mono_files_with_decrease = 0; mono_decreases = 0; mono_files = 0
    neg_is_flash_min = neg_total = 0
    flash_first_neg = flash_total_t = 0
    group_t_neg = group_t_total = 0

    for path, src in zip(files, srcs):
        name = path.name
        # filename: OR_GLM-L2-LCFA_G19_sYYYYDDDHHMMSSs_...
        s = name.split("_s")[1]
        year = int(s[:4]); doy = int(s[4:7]); hour = int(s[7:9])
        month = (datetime.date(year,1,1) + datetime.timedelta(days=doy-1)).month
        with h5py.File(path) as h:
            d = h["event_time_offset"]; sc = f32(d,"scale_factor",1.0); off = f32(d,"add_offset",0.0)
            scales[(repr(sc), repr(off), str(d.attrs.get("_Unsigned")))] += 1
            raw = u16(d); t = raw.astype(np.float64)*sc + off
            n = len(t)
            de = h["event_energy"]; esc = f32(de,"scale_factor",1.0); eoff = f32(de,"add_offset",0.0)
            eraw = u16(de); e = eraw.astype(np.float64)*esc + eoff
            evalid = eraw != 65535
            dg = h["group_time_offset"]; gsc = f32(dg,"scale_factor",sc); goff = f32(dg,"add_offset",off)
            gt_raw = u16(dg); gt = gt_raw.astype(np.float64)*gsc + goff
            group_t_neg += int((gt<0).sum()); group_t_total += len(gt)
            parents = np.asarray(h["event_parent_group_id"][...]).astype(np.int64)
            gids = np.asarray(h["group_id"][...]).astype(np.int64)
            gpar = np.asarray(h["group_parent_flash_id"][...]).astype(np.int64)
            fids = np.asarray(h["flash_id"][...]).astype(np.int64)
            df = h["flash_time_offset_of_first_event"]; fsc = f32(df,"scale_factor",sc); foff = f32(df,"add_offset",off)
            ft = u16(df).astype(np.float64)*fsc + foff
            flash_first_neg += int((ft<0).sum()); flash_total_t += len(ft)
            dfe = h["flash_energy"]; fesc = f32(dfe,"scale_factor",1.0); feoff = f32(dfe,"add_offset",0.0)
            fe_raw = u16(dfe); fe = fe_raw.astype(np.float64)*fesc + feoff
            fe_valid = fe_raw != 65535
            units = d.attrs.get("units")
        neg = t < 0
        # monotonicity in array order
        mono_files += 1
        dec = int((np.diff(t) < 0).sum()) if n > 1 else 0
        mono_decreases += dec; mono_files_with_decrease += int(dec > 0)
        # hierarchy indices
        gidx = {g:i for i,g in enumerate(gids.tolist())}
        ev_g = np.array([gidx.get(g,-1) for g in parents.tolist()], dtype=np.int64)
        fidx = {f:i for i,f in enumerate(fids.tolist())}
        ev_f = np.array([fidx.get(gpar[g],-1) if 0 <= g < len(gpar) else -1 for g in ev_g], dtype=np.int64)
        ok = (ev_g >= 0) & (ev_f >= 0)
        # per-group / per-flash neg counts
        g_tot = np.bincount(ev_g[ok], minlength=len(gids)); g_neg = np.bincount(ev_g[ok], weights=neg[ok].astype(float), minlength=len(gids))
        f_tot = np.bincount(ev_f[ok], minlength=len(fids)); f_neg = np.bincount(ev_f[ok], weights=neg[ok].astype(float), minlength=len(fids))
        groups_all_neg = int(((g_tot>0)&(g_neg==g_tot)).sum()); groups_any_neg = int((g_neg>0).sum())
        flashes_all_neg = int(((f_tot>0)&(f_neg==f_tot)).sum()); flashes_any_neg = int((f_neg>0).sum())
        # flash-min attainment for neg events
        if n and len(fids):
            fmin = np.full(len(fids), np.inf); np.minimum.at(fmin, ev_f[ok], t[ok])
            att = ok & neg & (t == fmin[np.maximum(ev_f,0)])
            neg_is_flash_min += int(att.sum()); neg_total += int(neg.sum())
        fenergy_allneg = float(fe[(f_tot>0)&(f_neg==f_tot)&fe_valid].sum()) if len(fids) else 0.0
        fenergy_tot = float(fe[fe_valid].sum())
        eneg = float(e[neg & evalid].sum()); etot = float(e[evalid].sum())
        c = dict_src = collections.Counter(dict(
            files=1, events=int(n), neg=int(neg.sum()), over20=int((t>20).sum()),
            raw_min=int(raw.min()) if n else None, raw_max=int(raw.max()) if n else None,
            t_min=float(t.min()) if n else None, t_max=float(t.max()) if n else None,
            e_fill=int((~evalid).sum()), groups=int(len(gids)), flashes=int(len(fids)),
            groups_all_neg=groups_all_neg, groups_any_neg=groups_any_neg,
            flashes_all_neg=flashes_all_neg, flashes_any_neg=flashes_any_neg,
            energy_neg=eneg, energy_tot=etot, flash_energy_allneg=fenergy_allneg, flash_energy_tot=fenergy_tot,
            decreases=dec))
        for tgt in (agg, by_month[month], by_hour[hour], by_src[src]):
            for k,v in c.items():
                if v is None: continue
                if k in ("raw_min","t_min"): tgt[k]= v if k not in tgt else min(tgt[k],v)
                elif k in ("raw_max","t_max"): tgt[k]= v if k not in tgt else max(tgt[k],v)
                else: tgt[k]+=v
        for lo,hi,lab in [(-5,-2,"[-5,-2)"),(-2,-1,"[-2,-1)"),(-1,-0.5,"[-1,-0.5)"),(-0.5,0,"[-0.5,0)")]:
            hist[lab]+=int(((t>=lo)&(t<hi)).sum())
        hist["[0,20]"]+=int(((t>=0)&(t<=20)).sum()); hist[">20"]+=int((t>20).sum())
        all_neg_e.append(neg.copy()); all_e.append(e.copy())
        files_meta.append(dict(file=name, source=src, month=month, hour=hour, **{k:(float(v) if isinstance(v,float) else v) for k,v in c.items()}))

    # energy class: pooled quartiles of decoded event_energy (valid only)
    E = np.concatenate(all_e); N = np.concatenate(all_neg_e)
    qs = np.quantile(E, [0,.25,.5,.75,1.0])
    eq = []
    for i in range(4):
        m = (E>=qs[i]) & (E<=qs[i+1] if i==3 else E<qs[i+1])
        eq.append(dict(quartile="Q%d"%(i+1), lo=float(qs[i]), hi=float(qs[i+1]), n=int(m.sum()), neg=int(N[m].sum()), frac_neg=float(N[m].mean()) if m.sum() else None))

    def pct(a,b): return 100.0*a/b if b else None
    def summarise(c):
        return dict(files=c["files"], events=c["events"], frac_neg_events=pct(c["neg"],c["events"]),
            groups=c["groups"], frac_groups_all_neg=pct(c["groups_all_neg"],c["groups"]), frac_groups_any_neg=pct(c["groups_any_neg"],c["groups"]),
            flashes=c["flashes"], frac_flashes_all_neg=pct(c["flashes_all_neg"],c["flashes"]), frac_flashes_any_neg=pct(c["flashes_any_neg"],c["flashes"]),
            energy_loss_event_level_pct=pct(c["energy_neg"],c["energy_tot"]),
            energy_loss_flash_level_pct=pct(c["flash_energy_allneg"],c["flash_energy_tot"]),
            t_min=c.get("t_min"), t_max=c.get("t_max"), raw_min=c.get("raw_min"), raw_max=c.get("raw_max"),
            over20=c["over20"], event_energy_fill=c["e_fill"], decreases=c["decreases"])
    out = dict(
        n_files=len(files), sources=dict(collections.Counter(srcs)),
        scales={str(k):v for k,v in scales.items()},
        packing_bound=[0*0.0003814756-5.0, 65535*0.0003814756-5.0],
        pooled=summarise(agg),
        by_month={str(k):summarise(v) for k,v in sorted(by_month.items())},
        by_hour={str(k):summarise(v) for k,v in sorted(by_hour.items())},
        by_source={k:summarise(v) for k,v in sorted(by_src.items())},
        by_energy_quartile=eq,
        neg_hist=hist,
        neg_is_flash_earliest_event=dict(neg=neg_total, attaining_flash_min=neg_is_flash_min,
            frac=pct(neg_is_flash_min,neg_total)),
        flash_time_offset_of_first_event_neg=dict(n=flash_total_t, neg=flash_first_neg, frac=pct(flash_first_neg,flash_total_t)),
        group_time_offset_neg=dict(n=group_t_total, neg=group_t_neg, frac=pct(group_t_neg,group_t_total)),
        monotonicity=dict(files=mono_files, files_with_decrease=mono_files_with_decrease, total_decreases=mono_decreases),
        per_file=files_meta)
    (OUT/"glm_loss.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k:out[k] for k in out if k!="per_file"}, indent=1))

if __name__=="__main__": main()
