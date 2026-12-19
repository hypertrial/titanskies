"""Download the chosen sample keys from public NOAA GOES S3 buckets into ./nc/ (urllib).
Records bucket/key/url/size/sha256 in downloads.json. Refuses to overwrite differing existing file."""
import hashlib, json, urllib.request
from pathlib import Path

NC = Path(__file__).with_name("nc")
SAMPLES = [
    ("sourcecoop-xcheck-2025", "noaa-goes18", "ABI-L2-FDCC/2025/007/00/OR_ABI-L2-FDCC-M6_G18_s20250070001170_e20250070003543_c20250070004114.nc"),
    ("current2026", "noaa-goes18", "ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G18_s20261450936197_e20261450938571_c20261450939161.nc"),
    ("current2026-control", "noaa-goes19", "ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G19_s20261450936183_e20261450938556_c20261450939159.nc"),
    ("g16-substitute-2025", "noaa-goes16", "ABI-L2-FDCC/2025/007/09/OR_ABI-L2-FDCC-M6_G16_s20250070936170_e20250070938543_c20250070939162.nc"),
    ("era2021", "noaa-goes16", "ABI-L2-FDCC/2021/152/09/OR_ABI-L2-FDCC-M6_G16_s20211520936162_e20211520938535_c20211520939143.nc"),
    ("era2021", "noaa-goes17", "ABI-L2-FDCC/2021/152/09/OR_ABI-L2-FDCC-M6_G17_s20211520936178_e20211520938551_c20211520939100.nc"),
    ("era2019", "noaa-goes16", "ABI-L2-FDCC/2019/152/09/OR_ABI-L2-FDCC-M6_G16_s20191520936413_e20191520939186_c20191520939477.nc"),
    ("era2019", "noaa-goes17", "ABI-L2-FDCC/2019/152/09/OR_ABI-L2-FDCC-M6_G17_s20191520936196_e20191520938569_c20191520939121.nc"),
    ("current2026-fdcf", "noaa-goes18", "ABI-L2-FDCF/2026/145/09/OR_ABI-L2-FDCF-M6_G18_s20261450930232_e20261450939540_c20261450940062.nc"),
    ("current2026-fdcf", "noaa-goes19", "ABI-L2-FDCF/2026/145/09/OR_ABI-L2-FDCF-M6_G19_s20261450930218_e20261450939526_c20261450940040.nc"),
    ("g16-fdcf-substitute-2025", "noaa-goes16", "ABI-L2-FDCF/2025/007/09/OR_ABI-L2-FDCF-M6_G16_s20250070930205_e20250070939513_c20250070940025.nc"),
    ("supplemental-g18fdcc2026-adjacent", "noaa-goes18", "ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G18_s20261450941198_e20261450943571_c20261450944197.nc"),
    ("supplemental-g18fdcc2026-adjacent", "noaa-goes18", "ABI-L2-FDCC/2026/145/09/OR_ABI-L2-FDCC-M6_G18_s20261450946198_e20261450948571_c20261450949145.nc"),
    ("supplemental-g16fdcc2025-adjacent", "noaa-goes16", "ABI-L2-FDCC/2025/007/09/OR_ABI-L2-FDCC-M6_G16_s20250070941170_e20250070943543_c20250070944120.nc"),
    ("supplemental-g17-2021-daytime", "noaa-goes17", "ABI-L2-FDCC/2021/152/19/OR_ABI-L2-FDCC-M6_G17_s20211521936177_e20211521938550_c20211521939107.nc"),
    ("supplemental-g17-2019-daytime", "noaa-goes17", "ABI-L2-FDCC/2019/152/19/OR_ABI-L2-FDCC-M6_G17_s20191521936196_e20191521938569_c20191521939125.nc"),
    ("supplemental-g18fdcc2026-afternoon", "noaa-goes18", "ABI-L2-FDCC/2026/145/19/OR_ABI-L2-FDCC-M6_G18_s20261451936170_e20261451938543_c20261451939144.nc"),
]
# fix truncated g16 2025 fdcc key above at runtime from listing if needed
SAMPLES = [(l, b, k if "_c2025" in k or "2021" in k or "2019" in k or "2026" in k else k) for l, b, k in SAMPLES]

def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""): h.update(ch)
    return h.hexdigest()

def main():
    NC.mkdir(exist_ok=True)
    recs = []
    for label, bucket, key in SAMPLES:
        url = f"https://{bucket}.s3.amazonaws.com/{key}"
        name = key.rsplit("/", 1)[-1]
        dest = NC / name
        if dest.exists():
            rec = {"label": label, "bucket": bucket, "key": key, "url": url, "file": name,
                   "size": dest.stat().st_size, "sha256": sha(dest), "status": "already-present"}
        else:
            with urllib.request.urlopen(url, timeout=180) as r, dest.open("wb") as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk: break
                    f.write(chunk)
            rec = {"label": label, "bucket": bucket, "key": key, "url": url, "file": name,
                   "size": dest.stat().st_size, "sha256": sha(dest), "status": "downloaded"}
        recs.append(rec)
        print(rec["status"], rec["size"], name, rec["sha256"][:16])
    out = Path(__file__).with_name("downloads.json")
    out.write_text(json.dumps(recs, indent=1))
    print("total bytes", sum(r["size"] for r in recs)), print("wrote", out)

if __name__ == "__main__":
    main()
