import json, urllib.request, xml.etree.ElementTree as ET, pathlib

out = pathlib.Path(__file__).parent
periods = [
    "2023/06/12/KATX/KATX20230612_15",
    "2023/11/28/KATX/KATX20231128_14",
    "2025/01/07/KATX/KATX20250107_00",
    "2025/03/14/KATX/KATX20250314_23",
]
ns = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
rows = []
for prefix in periods:
    url = "https://unidata-nexrad-level2.s3.amazonaws.com/?list-type=2&prefix=" + prefix
    try:
        data = urllib.request.urlopen(url, timeout=30).read()
        root = ET.fromstring(data)
        for item in root.findall("s:Contents", ns):
            key = item.findtext("s:Key", namespaces=ns)
            if not key.endswith("_MDM"):
                rows.append(
                    {"key": key, "size": int(item.findtext("s:Size", namespaces=ns)), "etag": item.findtext("s:ETag", namespaces=ns)}
                )
        print(prefix, len(root.findall("s:Contents", ns)), "truncated", root.findtext("s:IsTruncated", namespaces=ns))
        if root.findtext("s:IsTruncated", namespaces=ns) == "true":
            raise RuntimeError(f"truncated listing: {prefix}")
    except Exception as e:
        raise RuntimeError(f"listing failed: {prefix}") from e
(out / "inventory.json").write_text(json.dumps(rows, indent=2) + "\n")
