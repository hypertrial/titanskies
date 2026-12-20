"""Save Canadian CASAG historical radar pages and embedded GIF frames."""

import argparse
import base64
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import urlopen


def run(root):
    root.mkdir(parents=True, exist_ok=True)
    for day, hour in ((6, 20), (6, 22), (7, 0)):
        params = dict(site="CASAG", year=2025, month=1, day=day, hour=hour, minute="00", duration=2, image_type="DPQPE_RAIN_WEATHEROFFICE")
        url = "https://climate.weather.gc.ca/radar/index_e.html?" + urlencode(params)
        with urlopen(url, timeout=60) as response:
            page = response.read()
        frames = re.findall(rb"data:image/gif;base64,([A-Za-z0-9+/=]+)", page)
        if not frames:
            raise ValueError(f"No embedded GIF frames returned for {url}")
        stem = f"202501{day:02}-{hour:02}"
        (root / f"{stem}.html").write_bytes(page)
        (root / f"{stem}.url").write_text(url + "\n")
        for i, frame in enumerate(frames):
            (root / f"{stem}-{i}.gif").write_bytes(base64.b64decode(frame, validate=True))
        print(stem, len(frames))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    run(parser.parse_args().raw)
