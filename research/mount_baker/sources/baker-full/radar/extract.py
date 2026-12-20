import pathlib, math, csv

root = pathlib.Path(__file__).parent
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
    for label, (lat, lon) in points.items():
        azi, _, distance = geod.inv(v.lon, v.lat, lon, lat)
        azi %= 360
        km = distance / 1000
        for sweep in f.sweeps:
            if not sweep:
                continue
            r = min(sweep, key=lambda r: abs((r.header.az_angle - azi + 180) % 360 - 180))
            elev = math.radians(r.header.el_angle)
            R = 6371000 * 4 / 3
            row = {
                "file": path.name,
                "point": label,
                "lat": lat,
                "lon": lon,
                "range_km": km,
                "target_az": azi,
                "ray_az": r.header.az_angle,
                "elevation": r.header.el_angle,
                "beam_m_msl": v.site_amsl + v.feedhorn_agl + math.sqrt(distance**2 + R**2 + 2 * distance * R * math.sin(elev)) - R,
                "ray_date": r.header.date,
                "ray_ms": r.header.time_ms,
            }
            for name, (h, data) in r.moments.items():
                i = round((km - h.first_gate) / h.gate_width)
                row[name] = float(data[i]) if 0 <= i < len(data) else float("nan")
            rows.append(row)
    print(path.name, flush=True)
fields = list(dict.fromkeys(k for row in rows for k in row))
with (root / "gates.csv").open("w", newline="") as fp:
    w = csv.DictWriter(fp, fields)
    w.writeheader()
    w.writerows(rows)
