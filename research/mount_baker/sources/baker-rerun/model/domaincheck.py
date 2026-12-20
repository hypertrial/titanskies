from pathlib import Path
import requests

url = "https://storage.googleapis.com/storage/v1/b/national-water-model/o"
for date in ["20250106", "20250107", "20251211"]:
    params = dict(prefix="nwm." + date + "/", fields="items(name),nextPageToken", maxResults=1000)
    files = []
    while True:
        reply = requests.get(url, params=params, timeout=45)
        reply.raise_for_status()
        x = reply.json()
        files.extend(i["name"] for i in x.get("items", []))
        if "nextPageToken" not in x:
            break
        params["pageToken"] = x["nextPageToken"]
    Path("objects" + date + ".txt").write_text("\n".join(files))
    print(date, len(files), [f for f in files if "restart" in f.lower()][:2], flush=True)
