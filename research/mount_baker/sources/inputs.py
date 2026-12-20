"""Download and verify the fixed public inputs used by the component replay."""

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen

INPUTS = [
    (
        "baker-followup/history/raw/land18.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250106/analysis_assim/nwm.t18z.analysis_assim.land.tm00.conus.nc",
        "847f7cfcfd65b4cda999e0478638f16c80271a5ab2cd995bee324a1d94df7ed4",
        "other",
    ),
    (
        "baker-followup/baker_nwm/raw/land-00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250107/analysis_assim/nwm.t00z.analysis_assim.land.tm00.conus.nc",
        "0a14d6af62703f38b4fd0c4dded7f582512ea1dc673bddf6f86865c7b7e11d6f",
        "other",
    ),
    (
        "baker-followup/baker_nwm/raw/20250106-19.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250106/forcing_analysis_assim/nwm.t19z.analysis_assim.forcing.tm00.conus.nc",
        "e13dfffb4df204df58b6a89fbe0213c942e75aff1a246233fb6f87aa54940e9e",
        "grid",
    ),
    (
        "baker-followup/baker_nwm/raw/20250106-20.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250106/forcing_analysis_assim/nwm.t20z.analysis_assim.forcing.tm00.conus.nc",
        "7b90e092c4e33739ec90f8f2943f19a9792fcb41be5eb6a564d6287b3494f387",
        "grid",
    ),
    (
        "baker-followup/baker_nwm/raw/20250106-21.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250106/forcing_analysis_assim/nwm.t21z.analysis_assim.forcing.tm00.conus.nc",
        "ad0810e4cbede26742731fedca771fcde1b0cc63018f1860ebcfb1bad7ef2673",
        "grid",
    ),
    (
        "baker-followup/baker_nwm/raw/20250106-22.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250106/forcing_analysis_assim/nwm.t22z.analysis_assim.forcing.tm00.conus.nc",
        "10bb300e5f2cc1d5c48ebf7da2f1310f5b5278a64a521ab4573cd0646e5b82af",
        "grid",
    ),
    (
        "baker-followup/baker_nwm/raw/20250106-23.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250106/forcing_analysis_assim/nwm.t23z.analysis_assim.forcing.tm00.conus.nc",
        "d425a2697fd84214900950cdce7206fcc6d7f098c302d8b919eb4a1f4ca25c40",
        "grid",
    ),
    (
        "baker-followup/baker_nwm/raw/20250107-00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250107/forcing_analysis_assim/nwm.t00z.analysis_assim.forcing.tm00.conus.nc",
        "528d1f5735e526893b12b7b7d9992dc9bd258aeac164e20e1fa80bcf0de95935",
        "grid",
    ),
    (
        "baker-rerun/forcingstudy/raw/20230126-analysis.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20230126/forcing_analysis_assim/nwm.t00z.analysis_assim.forcing.tm00.conus.nc",
        "846eca1aa74dc638de48e394e2cbdc5795b620c9610af021c56884cb7d80000c",
        "other",
    ),
    (
        "baker-rerun/forcingstudy/raw/20231026-analysis.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20231026/forcing_analysis_assim/nwm.t00z.analysis_assim.forcing.tm00.conus.nc",
        "050596c3c5d74ea1e1387194015ec5a9521cc5d659f0ef3eafe95a60cbf32dca",
        "other",
    ),
    (
        "baker-rerun/forcingstudy/raw/20250126-analysis.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250126/forcing_analysis_assim/nwm.t00z.analysis_assim.forcing.tm00.conus.nc",
        "1c029c10be576229014fa89276061ac80706e2338a7c23eadd71f397ba5f347c",
        "other",
    ),
    (
        "baker-rerun/forcingstudy/raw/20250426-analysis.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250426/forcing_analysis_assim/nwm.t00z.analysis_assim.forcing.tm00.conus.nc",
        "85ee957169cb01d7af36cab11f16e5a0f8fe0e63d4bc978a25412173c4527446",
        "other",
    ),
    (
        "baker-rerun/forcingstudy/raw/20250723-analysis.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250723/forcing_analysis_assim/nwm.t00z.analysis_assim.forcing.tm00.conus.nc",
        "d18044436d8d2199391a6942d83df622f3cbaf52dc2c0af9c22f4c538739da44",
        "other",
    ),
    (
        "baker-rerun/forcingstudy/raw/20251029-analysis.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20251029/forcing_analysis_assim/nwm.t00z.analysis_assim.forcing.tm00.conus.nc",
        "d43ace02479fb42a0d1d30686bc50e9e020a426aa957c456f90887e9b7ae6d96",
        "other",
    ),
    (
        "snow-audit/national/raw/conus/2025031423_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250314/analysis_assim/nwm.t23z.analysis_assim.land.tm00.conus.nc",
        "47f3798e3d14b401773e777ca5f96ae5309b21ed51ce73118dce6f298200062f",
        "other",
    ),
    (
        "snow-audit/national/raw/conus/2025031423_channel_rt_f001.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250314/short_range/nwm.t23z.short_range.channel_rt.f001.conus.nc",
        "31a1013ce4d8f6bcfa3194cd39fc4b16c4c50980d80d2f29263b1308b238d87b",
        "other",
    ),
    (
        "snow-audit/national/raw/conus/2025031500_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250315/analysis_assim/nwm.t00z.analysis_assim.land.tm00.conus.nc",
        "7d86f488f4c3c4b641e42c3b3ace89c1a080b2ae20309391bd4278003c525427",
        "other",
    ),
    (
        "snow-audit/national/raw/conus/2025031500_forcing_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250315/forcing_analysis_assim/nwm.t00z.analysis_assim.forcing.tm00.conus.nc",
        "57898386eff6bfcb072f74d54fa98ed08afaf28cc1d28ccee52bee539756592f",
        "other",
    ),
    (
        "snow-audit/national/raw/conus/2025031500_channel_rt_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250315/analysis_assim/nwm.t00z.analysis_assim.channel_rt.tm00.conus.nc",
        "8c0931a908972c36921c2604e47ac73fab4aef06c68f1af2f900c83549247961",
        "other",
    ),
    (
        "snow-audit/national/states.json",
        "https://raw.githubusercontent.com/plotly/datasets/master/geojson-counties-fips.json",
        "e540149b7525e71ee6b6cab6dea2a95205f11e0c3e7374d27a7c9c47ea96e8c0",
        "other",
    ),
    (
        "snow-audit/national/raw/conus/2025011018_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250110/analysis_assim/nwm.t18z.analysis_assim.land.tm00.conus.nc",
        "44bf3f2cfc680bfb6bf608a002e0dd02602bbc14c7657d6c52cafa19ac207bd2",
        "snapshot",
    ),
    (
        "snow-audit/national/raw/conus/2025011500_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250115/analysis_assim/nwm.t00z.analysis_assim.land.tm00.conus.nc",
        "297af16fd6d0677bbdaf2437bb3a234af8845ea89581da99fe974aaa0c9f394c",
        "snapshot",
    ),
    (
        "snow-audit/national/raw/conus/2025042412_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250424/analysis_assim/nwm.t12z.analysis_assim.land.tm00.conus.nc",
        "80b865f0b0aabacd63dc52eb6e4179c5f2eba7a950e10a80eafdfd43dc3a04ce",
        "snapshot",
    ),
    (
        "snow-audit/national/raw/conus/2025051500_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250515/analysis_assim/nwm.t00z.analysis_assim.land.tm00.conus.nc",
        "eef8d46e8624b30da97346876d6c6d53cc2cd92fce597a10c3aa7d36e090041d",
        "snapshot",
    ),
    (
        "snow-audit/national/raw/conus/2025051618_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250516/analysis_assim/nwm.t18z.analysis_assim.land.tm00.conus.nc",
        "c79f427b568b9aa9aeb0dddc52262b4ecd22c75e8851a19b7c948335a0dbc649",
        "snapshot",
    ),
    (
        "snow-audit/national/raw/conus/2025061406_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250614/analysis_assim/nwm.t06z.analysis_assim.land.tm00.conus.nc",
        "836ecfdc841d7d59d6990a970b286c464b3a7c68259b52c703cf6edf5459a135",
        "snapshot",
    ),
    (
        "snow-audit/national/raw/conus/2025070200_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20250702/analysis_assim/nwm.t00z.analysis_assim.land.tm00.conus.nc",
        "9337829e417b98cbcc873d9793b1969e87a155f72212eec442724c904d97ec80",
        "snapshot",
    ),
    (
        "snow-audit/national/raw/conus/2025111500_land_tm00.nc",
        "https://storage.googleapis.com/national-water-model/nwm.20251115/analysis_assim/nwm.t00z.analysis_assim.land.tm00.conus.nc",
        "76a266cf02f0d57c1abe901bd212777500981dd4c827c79e734c16e71a330efc",
        "snapshot",
    ),
]
ROOT = Path(__file__).resolve().parent


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(path, url, expected):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or digest(path) != expected:
            raise ValueError(f"Existing input differs from sealed evidence: {path}")
        print(f"verified {path}", flush=True)
        return
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".download-", delete=False) as out:
            name = Path(out.name)
            with urlopen(url, timeout=120) as response:
                while block := response.read(1024 * 1024):
                    out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if digest(name) != expected:
            raise ValueError(f"Downloaded input differs from sealed evidence: {url}")
        # Do not silently overwrite a file created concurrently.
        os.link(name, path)
        print(f"downloaded and verified {path}", flush=True)
    finally:
        if name is not None:
            name.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid-only", action="store_true", help="only six forcing files and cells.csv")
    args = parser.parse_args()
    if any((p / ".git").exists() for p in (ROOT, *ROOT.parents)):
        parser.error("Run this script from an initialized external workspace, not a Git checkout")
    try:
        for relative, url, expected, group in INPUTS:
            if args.grid_only and group != "grid":
                continue
            path = ROOT / relative
            if not path.resolve().is_relative_to(ROOT):
                raise ValueError(f"Input path escapes workspace: {relative}")
            fetch(path, url, expected)
        subprocess.run([sys.executable, str(ROOT / "baker-rerun/forcingstudy/reproduce.py")], check=True)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Input bootstrap failed: {exc}\n")


if __name__ == "__main__":
    main()
