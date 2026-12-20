# Radar, Terrain, Satellite, and Station Replay

These scripts reproduce the supplementary evidence for the Mount Baker investigation. Run them on the separate working copy created by the main replay instructions, never on the sealed original archive. Paths below assume the working directory is that copy's `baker-full`. Network access is required. Install `metpy`, `pyproj`, `numpy`, `pandas`, `requests`, `Pillow`, `netCDF4`, and `matplotlib` in the same Python environment. MetPy's full dependencies must be installed; the original local decoder directory is not needed.

```sh
python radar/inventory.py
python radar/download.py
python radar/extract.py
python geometry/station.py
python geometry/terrain.py
python sky/sky.py
python gauges/fetch.py
python gauges/gap.py
python gauges/compare.py
python gauges/long.py
```

The radar inventory queries four KATX hour prefixes in the public Unidata NEXRAD Level II archive. Download checks size and archive ETag and writes SHA-256 values; compare those with the sealed original manifest to establish identical inputs. The archive is mutable, so a later inventory need not match. Extraction records the closest ray and gate at Baker and four offsets, including gate time and beam-center height; volume start is not gate time. The geometry script downloads public Terrarium elevation tiles, records their URLs and hashes, and screens the sampled terrain against a four-thirds Earth-radius beam model. It is not a fractional blockage estimate.

The GOES-18 ABI L2 cloud-mask script selects 24 near-half-hour scans, downloads them, and samples four assumed heights to expose parallax sensitivity. Cloud classifications are not precipitation measurements. The AWDB scripts retrieve hourly PREC, WTEQ and SNWD for four Washington SNOTEL stations, plus station metadata and month-boundary records. Comparison additionally requires `national/cells.csv`; the long-run figure also requires `national/hours/*.json` from the national replay. Accumulations use a fixed station-reported UTC−8 offset, inches converted to millimeters, and flags as specified in the code. Nearby stations are lower than the summit, so their readings cannot directly quantify summit precipitation.

These retrospective samples and post-selected offsets do not establish which radar contributed, the amount of false precipitation, or warning impact. Native Canadian volumes, independent precipitation bounds, and a controlled exclusion replay remain unavailable. Missing gate values must not be interpreted as zero. Public data and revised observations can change; exact reproduction requires the original archived inputs and their recorded hashes.
