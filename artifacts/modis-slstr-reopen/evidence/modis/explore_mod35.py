#!/usr/bin/env python3
import json, pathlib, re, itertools
import numpy as np
from fractions import Fraction
from pyhdf.SD import SD
EVID=pathlib.Path(__file__).parent; DATA=EVID/"data"
def pvl_additional(core):
    out={}
    for m in re.finditer(r'ADDITIONALATTRIBUTENAME.*?VALUE\s*=\s*"([^"]+)"(?:(?!\n\s*OBJECT\s+=\s+ADDITIONALATTRIBUTENAME).*?)PARAMETERVALUE.*?VALUE\s*=\s*"?([^"\n]+)"?', str(core), re.S):
        out[m.group(1).strip()]=m.group(2).strip()
    return out
def dec(v): return v.decode("utf-8","replace") if isinstance(v,bytes) else v

for p in [x for x in sorted(DATA.glob("*.hdf")) if x.name.startswith(("MOD35","MYD35"))]:
    sd=SD(str(p)); ga={k:dec(v) for k,v in sd.attributes().items()}
    add=pvl_additional(ga.get("CoreMetadata.0",""))
    cm=sd.select("Cloud_Mask").get().astype(np.uint8)
    b0=cm[0]; det=(b0&1)==1; day=((b0>>3)&1)==1; glintN=((b0>>4)&1)==1; snowN=((b0>>5)&1)==1; path=(b0>>6)&3
    qual=(b0>>1)&3; N=b0.size
    print("\n==",p.name)
    print(" stored Day/Night/Sunglint/Snow/Land/Water:", [add.get(k) for k in ("DayProcessedPct","NightProcessedPct","SunglintProcessedPct","Snow_IceSurfaceProcessedPct","LandProcessedPct","WaterProcessedPct")])
    for label,mask in [("det",det),("all",np.ones_like(det))]:
        n=int(mask.sum())
        print(f"  denom {label} n={n}: day={100*day[mask].mean():.4f} glintYes(bit4=0)={100*(~glintN[mask]).mean():.4f} snowYes(bit5=0)={100*(~snowN[mask]).mean():.4f} pathdist:", {int(k):round(100*float((path[mask]==k).mean()),4) for k in range(4)})
    # solar zenith
    try:
        sz=sd.select("Solar_Zenith").get().astype(float)
        print(f"  SZA min={sz.min():.2f} max={sz.max():.2f} frac<90={100*(sz<90).mean():.4f} frac<90 among det={100*(sz[det]<90).mean() if det.any() else 0:.4f}")
    except Exception as e: print("  SZA err",e)
    # cross-tab subpixels: parent qual x bit x day (det only)
    bits=np.stack([((cm[i]>>b)&1)==1 for i in (4,5) for b in range(8)])
    print("  cross-tab det subpixels (qual, bit1?, daybit) -> count:")
    cells={}
    for q in range(4):
        for dval in (0,1):
            pmask=det&(qual==q)&(day==bool(dval))
            if not pmask.any(): continue
            sub=bits[:,pmask]
            cells[(q,0,dval)]=int((~sub).sum()); cells[(q,1,dval)]=int(sub.sum())
    for k in sorted(cells): print("   ",k,cells[k])
    stored_clear=Fraction(add["ClearPct250m"]); stored_cloud=Fraction(add["CloudCoverPct250m"])
    dens={"det_sub":int(det.sum()*16),"detday_sub":int((det&day).sum()*16),"all_sub":int(N*16),"day_sub":int(day.sum()*16)}
    print("  stored Clear/Cloud:",add["ClearPct250m"],add["CloudCoverPct250m"],"dens",dens)
    # subset search over cells present: clear set
    keys=sorted(cells)
    sols=[]
    for r in range(len(keys)+1):
        for combo in itertools.combinations(keys,r):
            s=sum(cells[k] for k in combo)
            for dn,dv in dens.items():
                if dv==0: continue
                pct=Fraction(100*s,dv)
                if abs(pct-stored_clear) <= Fraction(1,200):  # +-0.005
                    sols.append((dn,combo,s))
        if len(sols)>20: break
    print(f"  exact(+-0.005) clear subsets found (cap): {len(sols)}")
    for s in sols[:10]: print("    ",s)
    # 1km qual clear rule residuals for each denom
    for dn,dv in dens.items():
        if dv==0: continue
        num=int(((qual>=2)&det).sum()*16)
        print(f"   rule qual>=2&det / {dn}: {float(Fraction(100*num,dv)):.4f} (stored {float(stored_clear)})")
    sd.end()
