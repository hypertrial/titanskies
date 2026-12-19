"""Focused probe of FDCC count-mismatch files + M4 fires+1 file + DQF255 discriminator.
Lists eligible fire pixels raw features to find subset of size k distinguishing
internal population. Output fdcc_probe.json + printed summary."""
import json, glob
from collections import Counter
from pathlib import Path
import netCDF4, numpy as np
OUT=Path(__file__).with_name("fdcc_probe.json")
FILES=[
 ".cache/fire/fresh/may-a/files/OR_ABI-L2-FDCC-M4_G19_s20261452250222_e20261452255023_c20261452255089.nc",
 "artifacts/goes19-power-minimum-investigation/evidence/onset-hourly/G19/OR_ABI-L2-FDCC-M6_G19_s20251411901173_e20251411903546_c20251411904114.nc",
 "artifacts/goes19-power-minimum-investigation/evidence/onset/G19/OR_ABI-L2-FDCC-M6_G19_s20253372031179_e20253372033552_c20253372034165.nc",
]
# add discriminator + a +1 area-sentinel file
disc=glob.glob("artifacts/**/OR_ABI-L2-FDCC-M6_G19_s20251512001170*.nc",recursive=True)
FILES+=disc
sent=glob.glob(".cache/fire/fresh/week-06/files/OR_ABI-L2-FDCC-M6_G19_s20262862356171*.nc")
FILES+=sent
print(FILES)
def scalar(ds,n):
    v=ds.variables[n]; v.set_auto_maskandscale(False); return float(np.asarray(v[...]).reshape(-1)[0])
rows=[]
for p in FILES:
    with netCDF4.Dataset(p) as ds:
        for v in ds.variables.values(): v.set_auto_maskandscale(False)
        mask=np.asarray(ds.variables["Mask"][...]).astype(int); dqf=np.asarray(ds.variables["DQF"][...]).astype(int)
        temp=np.asarray(ds.variables["Temp"][...]); area=np.asarray(ds.variables["Area"][...]); power=np.asarray(ds.variables["Power"][...])
        H,W=mask.shape
        fire=np.isin(mask,list(range(10,16))+list(range(30,36)))
        pix=[]
        for r,c in np.argwhere(fire):
            pix.append({"row":int(r),"col":int(c),"mask":int(mask[r,c]),"dqf":int(dqf[r,c]),
                        "temp_dn":int(temp[r,c]),"area_dn":int(area[r,c]),"power":float(power[r,c]),
                        "edge": bool(r==0 or c==0 or r==H-1 or c==W-1)})
        row={"file":Path(p).name,"shape":[H,W],"stored_fires":int(scalar(ds,"total_number_of_pixels_with_fires_detected")),
             "stored_counts":{q:int(scalar(ds,n)) for q,n in [("temp","total_number_of_pixels_with_fire_temperature"),("area","total_number_of_pixels_with_fire_area"),("power","total_number_of_pixels_with_fire_radiative_power")]},
             "n_fire":len(pix),"pixels":pix}
        rows.append(row)
        # feature counts among temp-eligible present (mask10/30 dqf0 temp present)
        elig=[x for x in pix if x["mask"] in (10,30) and x["dqf"]==0]
        print("\n",row["file"][:80],"fires stored",row["stored_fires"],"filepixels",len(pix),"elig10/30dq0",len(elig),"storedcounts",row["stored_counts"],"shape",row["shape"])
        def cnt(pred,label): print(f"   {label}: {sum(1 for x in elig if pred(x))}")
        cnt(lambda x: x["temp_dn"]<=65530 and x["temp_dn"]!=65535,"temp present")
        cnt(lambda x: x["area_dn"]<=65530,"area present")
        cnt(lambda x: (x["power"]!=-9.0) and 0<=x["power"]<=200000,"power present")
        cnt(lambda x: x["power"]==-9.0,"power==-9 sentinel")
        cnt(lambda x: x["temp_dn"]==65535,"temp missing")
        cnt(lambda x: x["area_dn"]==65535,"area missing")
        cnt(lambda x: x["temp_dn"]==0,"temp DN0")
        cnt(lambda x: x["area_dn"]==0,"area DN0")
        cnt(lambda x: x["mask"]==30,"mask30")
        cnt(lambda x: x["edge"],"edge")
        cnt(lambda x: x["temp_dn"]>65530 and x["temp_dn"]!=65535,"temp invalid DN")
        cnt(lambda x: x["area_dn"]>65530 and x["area_dn"]!=65535,"area invalid DN")
        # all fire pixels anomalies
        print("   fire pixels all-three-missing:", sum(1 for x in pix if x["temp_dn"]==65535 and x["area_dn"]==65535 and x["power"]==-9.0))
        print("   fire dqf>0:", sum(1 for x in pix if x["dqf"]>0), Counter(x['dqf'] for x in pix if x['dqf']>0))
OUT.write_text(json.dumps(rows,indent=1))
print("wrote",OUT)
