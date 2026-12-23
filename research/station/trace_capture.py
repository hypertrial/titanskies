"""One bounded public WIS2 capture. Keep complete and failed requests in separate dated directories."""

import hashlib
import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from trace_pilot import T, main

URL = "https://wis2node.meteo.be/oapi/collections/messages/items"


def capture():
    now = datetime.now(UTC)
    hour = now.replace(minute=0, second=0, microsecond=0)
    start = hour - timedelta(hours=24)
    end = hour - timedelta(seconds=1)
    if shutil.disk_usage(T).free < 512 * 2**20:
        raise RuntimeError("low space")
    path = T / "capture" / now.strftime("%Y%m%dT%H%M%S.%fZ")
    path.mkdir(parents=True, exist_ok=False)
    query = urlencode(
        {
            "metadata_id": "urn:wmo:md:be-rmib:hourly-synop",
            "limit": 1000,
            "datetime": start.strftime("%Y-%m-%dT%H:%M:%SZ") + "/" + end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "f": "json",
        }
    )
    url = URL + "?" + query
    (path / "request.txt").write_text(url + "\n")
    body = path / "notices.json"
    subprocess.run(
        [
            "curl",
            "-q",
            "--fail",
            "--silent",
            "--show-error",
            "--proto",
            "=https",
            "--max-filesize",
            "16777216",
            "--max-time",
            "60",
            "--dump-header",
            path / "headers",
            "--output",
            body,
            url,
        ],
        check=True,
    )
    data = body.read_bytes()
    page = json.loads(data)
    if not 0 < len(page["features"]) == page["numberMatched"] == page["numberReturned"] <= 1000:
        raise ValueError("incomplete or empty capture")
    ids = set()
    for item in page["features"]:
        a = item["properties"]
        stamp = datetime.fromisoformat(a["datetime"])
        if not start <= stamp <= end or a["id"] in ids:
            raise ValueError("time or duplicate")
        ids.add(a["id"])
    (path / "receipt.json").write_text(
        json.dumps(
            {
                "sha256": hashlib.sha256(data).hexdigest(),
                "retrieved": datetime.now(UTC).isoformat(),
                "status": "local pilot",
                "notices": len(ids),
            },
            sort_keys=True,
        )
    )
    hours = [(start + timedelta(hours=i)).strftime("%Y%m%d%H%M") for i in range(24)]
    main([body], expected_hours=hours)


if __name__ == "__main__":
    capture()
