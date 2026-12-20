import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import shutil
import struct
import tempfile
import threading
import time
from pathlib import Path

import h5py
import numpy as np
import requests

out = Path("hours")
local = threading.local()


def scan(t, src=None):
    if not hasattr(local, "session"):
        local.session = requests.Session()
    url = f"https://storage.googleapis.com/national-water-model/nwm.{t[:8]}/analysis_assim/nwm.t{t[8:]}z.analysis_assim.land.tm00.conus.nc"
    etag = None
    parts = []

    def read(a, b):
        nonlocal etag
        if src:
            with open(src, "rb") as g:
                g.seek(a)
                return g.read(b - a)
        r = local.session.get(url, headers={"Range": f"bytes={a}-{b - 1}", **({"If-Match": etag} if etag else {})}, timeout=(12, 45))
        if r.status_code != 206 or not r.headers["Content-Range"].startswith(f"bytes {a}-{b - 1}/") or len(r.content) != b - a:
            raise ValueError((r.status_code, r.headers.get("Content-Range")))
        if etag and r.headers["ETag"] != etag:
            raise ValueError("version")
        etag = r.headers["ETag"]
        parts.append([a, b, hashlib.sha256(r.content).hexdigest()])
        return r.content

    head = read(0, 131072)
    with tempfile.TemporaryFile(dir=".") as tmp:
        tmp.write(head)
        tmp.truncate(struct.unpack_from("<Q", head, 40 if head[8] == 0 else 28)[0])
        tmp.flush()
        with h5py.File(tmp, "r") as f:
            assert f.attrs["model_output_valid_time"].decode() == dt.datetime.strptime(t, "%Y%m%d%H").strftime("%Y-%m-%d_%H:00:00")
            ver = f.attrs["NWM_version_number"].decode()

            def get(k, coords=None):
                v = f[k]
                o = h5py.h5g.get_objinfo(f.id, k.encode()).objno[0]
                ptr = struct.unpack_from("<Q", head, head.index(b"\x03\x02\x04", o, o + 512) + 3)[0]
                tmp.seek(ptr)
                tmp.write(read(ptr, ptr + 4096))
                tmp.flush()
                assert v.id.get_num_chunks() == 25 and v.shape == (1, 3840, 4608)
                chunks = [v.id.get_chunk_info(i) for i in range(25)]
                if coords is not None:
                    keys = set(zip(coords[0] // 768, coords[1] // 922))
                    assert v.chunks == (1, 768, 922)
                    chunks = [c for c in chunks if (c.chunk_offset[1] // 768, c.chunk_offset[2] // 922) in keys]
                spans = []
                for c in sorted(chunks, key=lambda z: z.byte_offset):
                    a = c.byte_offset
                    b = a + c.size
                    if spans and a - spans[-1][1] < 50000:
                        spans[-1][1] = b
                    else:
                        spans.append([a, b])
                for a, b in spans:
                    tmp.seek(a)
                    tmp.write(read(a, b))
                tmp.flush()
                if coords is None:
                    assert abs(float(v.attrs["scale_factor"][0]) - 0.1) < 1e-6
                    return v[0]
                return [int(v[0, y, x]) for y, x in zip(*coords)]

            sw = get("SNEQV")
            y, x = np.where((sw >= 49000) & (sw != f["SNEQV"].fillvalue))
            assert len(x) < 10000 and abs(float(f["QSNOW"].attrs["scale_factor"][0]) - 1e-5) < 1e-10
            q = get("QSNOW", (y, x)) if len(y) else []
            return dict(
                time=t,
                version=ver,
                url=url,
                etag=etag,
                parts=parts,
                sw_hash=hashlib.sha256(sw).hexdigest(),
                cells=np.array([y, x, sw[y, x], q], dtype=int).T.tolist(),
            )


def run(t):
    p = out / (t + ".json")
    if p.exists():
        return
    for i in range(3):
        try:
            if shutil.disk_usage(".").free < 40 * 2**30:
                raise RuntimeError("space")
            data = scan(t)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(p)
            print(t, len(data["cells"]), sum(b - a for a, b, h in data["parts"]), flush=True)
            return
        except Exception as e:
            print(t, "ERROR", repr(e), flush=True)
            time.sleep(i + 1)


def times():
    return [(dt.datetime(2023, 12, 31, 23) + dt.timedelta(hours=i)).strftime("%Y%m%d%H") for i in range(17545)]


if __name__ == "__main__":
    out.mkdir(exist_ok=True)
    ts = times()
    with cf.ThreadPoolExecutor(10) as pool:
        list(pool.map(run, ts))
    missing = [t for t in ts if not (out / (t + ".json")).exists()]
    if missing:
        raise SystemExit(f"{len(missing)} missing hours. Rerun to resume.")
