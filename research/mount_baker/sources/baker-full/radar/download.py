import json, pathlib, requests, hashlib, concurrent.futures

p = pathlib.Path(__file__).parent
rows = json.loads((p / "inventory.json").read_text())
raw = p / "raw"
raw.mkdir(exist_ok=True)


def get(r):
    f = raw / r["key"].split("/")[-1]
    if not f.exists():
        x = requests.get("https://unidata-nexrad-level2.s3.amazonaws.com/" + r["key"], timeout=120)
        x.raise_for_status()
        f.write_bytes(x.content)
    b = f.read_bytes()
    assert len(b) == r["size"] and hashlib.md5(b).hexdigest() == r["etag"].strip('"'), f
    return f.name, hashlib.sha256(b).hexdigest()


with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
    result = list(pool.map(get, rows))
(p / "raw-sha256.txt").write_text("".join(f"{h}  raw/{name}\n" for name, h in result))
print("verified", len(result))
