import os
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
import requests, datetime as dt
from pathlib import Path

trip = ",".join(f"{k}:WA:SNTL" for k in [910, 999, 1011, 909])
metadata = requests.get("https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/stations", params={"stationTriplets": trip}, timeout=90)
metadata.raise_for_status()
Path("sites.json").write_text(metadata.text)
for year in [2023, 2024, 2025]:
    for month in [12] if year == 2023 else range(1, 13):
        t = dt.date(year, month, 1)
        end = (t + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
        p = Path(t.isoformat() + ".json")
        if p.exists():
            continue
        r = requests.get(
            "https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data",
            params=dict(
                stationTriplets=trip,
                elements="PREC,WTEQ,SNWD",
                duration="HOURLY",
                beginDate=str(t),
                endDate=str(end),
                returnFlags="true",
                returnOriginalValues="false",
            ),
            timeout=90,
        )
        print(r.status_code, r.url, len(r.content), r.text[:90], flush=True)
        r.raise_for_status()
        if len(r.json()) == 0:
            break
        p.write_bytes(r.content)
