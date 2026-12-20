#!/usr/bin/env python3
import pathlib, json, re, hashlib, sys
OUT=pathlib.Path("/Volumes/Mac SSD/hypertrial/titanskies/artifacts/modis-slstr-reopen/evidence/slstr")
sys.path.insert(0,str(OUT/"pylibs"))
import h5py, numpy as np, xml.etree.ElementTree as ET
def local(tag): return tag.rsplit("}",1)[-1]
base=OUT/"products"
out={}
for prod in sorted(base.iterdir()):
    sen3=next(prod.iterdir()); rec={}
    # FRP flags attrs exact
    with h5py.File(sen3/"FRP_in.nc","r") as f:
        ds=f["flags"]
        rec["flags_attrs"]={k:(v.tolist() if hasattr(v,"tolist") else v.decode() if isinstance(v,bytes) else v) for k,v in ds.attrs.items() if k in ("flag_masks","flag_values","flag_meanings","long_name")}
        rec["flags_shape"]=list(ds.shape)
        rec["frp_vars_shapes"]={k:list(f[k].shape) for k in f.keys() if hasattr(f[k],"shape")}
        rec["global_attrs"]={k:(v.tolist() if hasattr(v,"tolist") else v.decode() if isinstance(v,bytes) else v) for k,v in f.attrs.items()}
        arr=ds[()]
        # per-bit counts for each mask bit position (unique powers)
        bits={}
        masks=rec["flags_attrs"]["flag_masks"]; meanings=rec["flags_attrs"]["flag_meanings"].split()
        for i,(m,mean) in enumerate(zip(masks,meanings)):
            bits[f"bit{i}_{m}_{mean}"]=int(((arr & np.uint32(m))!=0).sum()) if m else None
        rec["per_bit_counts"]=bits
        rec["unique_flag_values"]={str(int(k)):int(v) for k,v in zip(*np.unique(arr,return_counts=True))}
    # xfdumanifest summaries subtree
    root=ET.parse(sen3/"xfdumanifest.xml").getroot()
    # find slstrProductInformation
    summaries={}
    for el in root.iter():
        if local(el.tag) in ("classificationSummary","pixelQualitySummary","temperatureSummary","slstrProductInformation"):
            d={}
            for ch in el.iter():
                if ch is el: continue
                d[local(ch.tag)]={"attrib":ch.attrib,"text":(ch.text or "").strip()}
            summaries[local(el.tag)]=d
    rec["xfdumanifest_summaries"]=summaries
    # dataObject checksums mapping href -> md5
    objs=[]
    for el in root.iter():
        if local(el.tag)=="dataObject":
            href=None; md5=None; size=None
            for ch in el.iter():
                if local(ch.tag)=="fileLocation": href=ch.attrib.get("href")
                if local(ch.tag)=="checksum": md5=(ch.text or "").strip()
                if local(ch.tag)=="byteStream": size=ch.attrib.get("size")
            if href: objs.append({"href":href,"md5_manifest":md5,"size_attr":size})
    rec["manifest_dataobjects"]=objs
    # verify manifest md5 vs downloaded for our 4 files
    ver=[]
    for o in objs:
        fn=pathlib.Path(o["href"]).name
        p=sen3/fn
        if p.exists():
            m=hashlib.md5(p.read_bytes()).hexdigest()
            ver.append({"file":fn,"manifest_md5":o["md5_manifest"],"downloaded_md5":m,"match":m==o["md5_manifest"],"bytes":p.stat().st_size})
    rec["manifest_md5_verification"]=ver
    out[prod.name]=rec
    print("==",prod.name)
    print(" flags_attrs masks/values/meanings:")
    print("  masks",rec["flags_attrs"].get("flag_masks"))
    print("  values",rec["flags_attrs"].get("flag_values"))
    print("  meanings",rec["flags_attrs"].get("flag_meanings"))
    print(" per_bit",json.dumps(rec["per_bit_counts"],indent=1))
    print(" frp_shapes",rec["frp_vars_shapes"])
    print(" summaries:")
    for sec,d in summaries.items():
        print("  ",sec)
        for k,v in d.items(): print("    ",k,v)
    print(" manifest_md5_verification",ver)
(OUT/"summaries_extracted.json").write_text(json.dumps(out,indent=2,default=str))
print("wrote summaries_extracted.json")
