#!/usr/bin/env python3
"""Exploratory candidate evaluation (prints; claim_tests.py is the frozen version)."""
import json, pathlib, re
from fractions import Fraction
import numpy as np
from pyhdf.SD import SD

EVID=pathlib.Path(__file__).parent; DATA=EVID/"data"
DL=json.loads((EVID/"download_records.json").read_text())["records"]
CMR={r["file"]:r for r in DL}

def pvl_additional(core):
    out={}
    for m in re.finditer(r'ADDITIONALATTRIBUTENAME.*?VALUE\s*=\s*"([^"]+)"(?:(?!\n\s*OBJECT\s+=\s+ADDITIONALATTRIBUTENAME).*?)PARAMETERVALUE.*?VALUE\s*=\s*"?([^"\n]+)"?', str(core), re.S):
        out[m.group(1).strip()]=m.group(2).strip()
    return out

def pvl_objects(text):
    out={}
    for m in re.finditer(r'OBJECT\s+=\s+([A-Z][A-Z0-9_]*)\s+NUM_VAL\s+=\s+1\s+(?:CLASS\s+=\s+"[^"]*"\s+)?VALUE\s+=\s*"?([^"\n]+)"?', str(text)):
        out[m.group(1)]=m.group(2).strip()
    return out

def attrs(sd): return {k:(v.decode("utf-8","replace") if isinstance(v,bytes) else v) for k,v in sd.attributes().items()}

for p in sorted(DATA.glob("*.hdf")):
    sd=SD(str(p)); ga=attrs(sd)
    core=ga.get("CoreMetadata.0",""); arch=ga.get("ArchiveMetadata.0","")
    add=pvl_additional(core)
    print("\n==",p.name)
    print(" CMR attrs:", CMR[p.name]["cmr_attrs"])
    print(" in-file additional:", add)
    if "14" in p.name[:5]:
        fm=sd.select("fire mask").get()
        counts={int(k):int(v) for k,v in zip(*np.unique(fm,return_counts=True))}
        print(" firemask shape",fm.shape,"counts",counts, "total", int(fm.size))
        print(" in-file counts attrs:", {k:ga.get(k) for k in ("FirePix","LandFirePix","WaterFirePix","MissingPix","LandPix","WaterPix","CoastPix","UnknownLandPix","UnknownWaterPix","LandCloudPix","WaterCloudPix","DayPix","NightPix")})
        ao=pvl_objects(arch)
        print(" archive PVL subset:", {k:ao.get(k) for k in ("CLOUDPIXELS","NOFIREPIXELS","FIREPIXELS","PERCENTLAND","MISSINGPIXELS","UNKNOWNPIXELS","WATERPIXELS","LANDPIXELS") if k in ao})
        fpt=None
        try: fpt=len(sd.select("FP_line").get())
        except Exception as e: fpt=f"err {e}"
        print(" FP_line len:", fpt)
        # algorithm QA bit5 potential fire counts by mask class
        qa=sd.select("algorithm QA").get()
        print(" QA bit5=1 count", int(((qa>>5)&1).sum()), "landwater bits dist", {int(k):int(v) for k,v in zip(*np.unique(qa&3,return_counts=True))})
    else:
        cm=sd.select("Cloud_Mask").get()  # (6, lines, cols) uint8
        print(" Cloud_Mask shape",cm.shape,cm.dtype)
        b0=cm[0]; N=b0.size
        det=(b0&1)==1; day=((b0>>3)&1)==1; qual=(b0>>1)&3
        print(f" N1={N} determined={int(det.sum())} ({100*det.mean():.4f}%) day={int(day.sum())} det&day={int((det&day).sum())}")
        print(" qual dist all:", {int(k):int(v) for k,v in zip(*np.unique(qual,return_counts=True))}, " among det:", {int(k):int(v) for k,v in zip(*np.unique(qual[det],return_counts=True))})
        # 250m bits
        bits=[]
        for byte_idx in (4,5):
            b=cm[byte_idx]
            for bit in range(8): bits.append(((b>>bit)&1)==1)
        bits=np.stack(bits)  # 16 x lines x cols bool bit==1
        for label, mask1km in [("all", np.ones_like(det)), ("det",det), ("det&day",det&day), ("day",day)]:
            sub=bits[:,mask1km]  # 16 x n
            print(f"  250m pop {label}: subpixels={sub.size} bit1={int(sub.sum())} pct_bit1={100*sub.mean():.4f} bit0_pct={100*(~sub).mean():.4f}")
        print(" QA sds attrs keys:", list(attrs(sd.select('Quality_Assurance')).keys())[:10] if True else "")
    sd.end()
