from screen import dt, h5py, hashlib, local, requests, struct, tempfile


def subset(t, rows, src=None):
    if not hasattr(local, "session"):
        local.session = requests.Session()
    url = f"https://storage.googleapis.com/national-water-model/nwm.{t[:8]}/forcing_analysis_assim/nwm.t{t[8:]}z.analysis_assim.forcing.tm00.conus.nc"
    etag = None
    parts = []

    def read(a, b):
        nonlocal etag
        if src:
            with open(src, "rb") as g:
                g.seek(a)
                return g.read(b - a)
        r = local.session.get(url, headers={"Range": f"bytes={a}-{b - 1}", **({"If-Match": etag} if etag else {})}, timeout=(12, 55))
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
        tmp.truncate(struct.unpack_from("<Q", head, 40)[0])
        tmp.flush()
        with h5py.File(tmp, "r") as f:
            assert f.attrs["model_output_valid_time"].decode() == dt.datetime.strptime(t, "%Y%m%d%H").strftime("%Y-%m-%d_%H:00:00")
            v = f["RAINRATE"]
            o = h5py.h5g.get_objinfo(f.id, b"RAINRATE").objno[0]
            ptr = struct.unpack_from("<Q", head, head.index(b"\x03\x02\x04", o, o + 512) + 3)[0]
            tmp.seek(ptr)
            tmp.write(read(ptr, ptr + 4096))
            tmp.flush()
            assert v.shape == (1, 3840, 4608) and v.dtype.kind == "f"
            for j, i in sorted({(r["y"] // v.chunks[1], r["x"] // v.chunks[2]) for r in rows}):
                c = v.id.get_chunk_info_by_coord((0, j * v.chunks[1], i * v.chunks[2]))
                a = c.byte_offset
                tmp.seek(a)
                tmp.write(read(a, a + c.size))
                tmp.flush()
            for r in rows:
                rate = float(v[0, r["y"], r["x"]]) * 3600
                r["forcing"] = rate if 0 <= rate < 2000 else None
    return [url, etag, parts]
