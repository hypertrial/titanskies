"""List NOAA GOES S3 buckets (public, no credentials) for chosen prefixes. urllib only.
Usage: s3_list.py OUT.json bucket=prefix bucket2=prefix2 ...  (prefix URL-encoded)
Prints key sizes."""
import json, sys, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from pathlib import Path

NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

def list_prefix(bucket, prefix):
    base = f"https://{bucket}.s3.amazonaws.com/"
    out, token = [], None
    while True:
        params = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if token: params["continuation-token"] = token
        url = base + "?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(url, timeout=60) as r:
            root = ET.fromstring(r.read())
        for c in root.findall("s3:Contents", NS):
            out.append({"key": c.findtext("s3:Key", namespaces=NS),
                        "size": int(c.findtext("s3:Size", namespaces=NS) or 0),
                        "last_modified": c.findtext("s3:LastModified", namespaces=NS),
                        "etag": c.findtext("s3:ETag", namespaces=NS)})
        trunc = root.findtext("s3:IsTruncated", namespaces=NS)
        token = root.findtext("s3:NextContinuationToken", namespaces=NS)
        if trunc != "true" or not token: break
    return out

def main():
    out_path = Path(sys.argv[1]); specs = sys.argv[2:]
    result = {}
    for spec in specs:
        bucket, prefix = spec.split("=", 1)
        items = list_prefix(bucket, prefix)
        result[spec] = items
        print(f"== {bucket} {prefix} n={len(items)} totalMB={sum(i['size'] for i in items)/1e6:.2f}")
        for i in items:
            print(f"  {i['size']:>10}  {i['key']}")
    out_path.write_text(json.dumps(result, indent=1))
    print("wrote", out_path, out_path.stat().st_size)

if __name__ == "__main__":
    main()
