from pathlib import Path
import requests, io
from functools import lru_cache
import os


class Remote(io.RawIOBase):
    def __init__(self):
        self.pos = 0
        self.size = 269363564
        self.local = open("geometry.nc", "rb") if Path("geometry.nc").exists() else None

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = [0, self.pos, self.size][whence] + offset
        return self.pos

    @lru_cache(maxsize=60)
    def chunk(self, index):
        start = index * 131072
        end = min(start + 131072, self.size)
        key = Path(f"chunks/{index}")
        if key.exists():
            return key.read_bytes()
        if self.local is not None and end <= os.stat("geometry.nc").st_size:
            self.local.seek(start)
            data = self.local.read(end - start)
        else:
            r = requests.get(
                "https://zenodo.org/records/23520462/files/RouteLink_CONUS_S01.nc?download=1",
                headers={"Range": f"bytes={start}-{end - 1}"},
                timeout=60,
            )
            assert r.status_code == 206 and r.headers["Content-Range"].startswith(f"bytes {start}-"), r.status_code
            data = r.content
        assert len(data) == end - start
        key.write_bytes(data)
        return data

    def readinto(self, b):
        start = self.pos
        end = min(self.size, start + len(b))
        data = b"".join(self.chunk(i) for i in range(start // 131072, (end + 131071) // 131072))
        b[: end - start] = data[start % 131072 : start % 131072 + end - start]
        self.pos = end
        return end - start


Path("chunks").mkdir(exist_ok=True)
