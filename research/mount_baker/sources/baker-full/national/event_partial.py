from screen import Path, cf, h5py, hashlib, json, np, requests, struct, times


def fetch(t):
    key = "land" if t == "2023123123" else "forcing"
    url = (
        f"https://storage.googleapis.com/national-water-model/nwm.{t[:8]}/"
        + ("forcing_" if key == "forcing" else "")
        + f"analysis_assim/nwm.t{t[8:]}z.analysis_assim.{key}.tm00.conus.nc"
    )
    path = Path("event") / (t + ".nc")
    if path.exists():
        return
    for i in range(3):
        try:
            with requests.Session() as session:
                logs = []

                def read(a, b):
                    r = session.get(url, headers={"Range": f"bytes={a}-{b - 1}"}, timeout=90)
                    assert r.status_code == 206 and len(r.content) == b - a
                    logs.append([r.headers["ETag"], a, b, hashlib.sha256(r.content).hexdigest()])
                    return r.content

                head = read(0, 131072)
                p = path.with_suffix(".partial")
                with p.open("w+b") as tmp:
                    tmp.write(head)
                    tmp.truncate(struct.unpack_from("<Q", head, 40)[0])
                    tmp.flush()
                    with h5py.File(tmp, "r") as f:
                        for k in ["SNEQV", "SNOWH", "SNLIQ", "SNOWT_AVG"] if key == "land" else ["RAINRATE", "T2D"]:
                            v = f[k]
                            o = h5py.h5g.get_objinfo(f.id, k.encode()).objno[0]
                            ptr = struct.unpack_from("<Q", head, head.index(bytes([3, 2, v.ndim + 1]), o, o + 2048) + 3)[0]
                            tmp.seek(ptr)
                            tmp.write(read(ptr, ptr + 4096))
                            tmp.flush()
                            for j in range(v.id.get_num_chunks()):
                                c = v.id.get_chunk_info(j)
                                if (
                                    c.chunk_offset[1] <= 3133 < c.chunk_offset[1] + v.chunks[1]
                                    and c.chunk_offset[-1] <= 573 < c.chunk_offset[-1] + v.chunks[-1]
                                ):
                                    a = c.byte_offset
                                    tmp.seek(a)
                                    tmp.write(read(a, a + c.size))
                                    tmp.flush()
                            assert np.isfinite(v[0, 3133, ..., 573]).all()
                assert len(set(r[0] for r in logs)) == 1
                path.with_suffix(".ranges").write_text(json.dumps([url, logs]))
                p.rename(path)
                print(t, "ok", flush=True)
                return
        except Exception as e:
            print(t, repr(e), flush=True)


Path("event").mkdir(exist_ok=True)
with cf.ThreadPoolExecutor(4) as pool:
    list(pool.map(fetch, times()[:25]))

if any(not Path("event", t + ".nc").exists() for t in times()[:25]):
    raise SystemExit("Incomplete event inputs")
