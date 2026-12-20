import pathlib

root = pathlib.Path(__file__).resolve().parent / "../radar"
from metpy.io.nexrad import Level2File
from pyproj import Geod

geod = Geod(ellps="WGS84")
rows = []
points = {
    "baker": (48.775, -121.825),
    "north": (48.975, -121.825),
    "south": (48.575, -121.825),
    "east": (48.775, -121.625),
    "west": (48.775, -122.025),
}
for path in sorted((root / "raw").glob("*_V06")):
    f = Level2File(str(path))
    v = next(r for sweep in f.sweeps for r in sweep if r.vol_consts).vol_consts
    print(v)
    break
