"""Collect national observations in bounded weekly requests, preserving API replies."""

import datetime as dt
import json
import subprocess
from pathlib import Path
from urllib.parse import urlencode

A = Path("../titanskies-data/station-audit")
URL = "https://data.gov.lv/dati/api/3/action/datastore_search_sql?"


def collect(start, end):
    query = (
        """SELECT * FROM "339f73e4-20cf-4cea-be65-dcfd4b3b742c" WHERE "ABBREVIATION" IN ('PRSS','TDRY','WNS10') """
        f"""AND "DATETIME" >= '{start}' AND "DATETIME" < '{end}' ORDER BY "DATETIME","STATION_ID","ABBREVIATION" LIMIT 60000"""
    )
    dest = A / f"lv-{start}.json"
    raw = (
        dest.read_bytes()
        if dest.exists()
        else subprocess.check_output(["curl", "-fsSL", "--retry", "2", "--max-time", "60", URL + urlencode({"sql": query})])
    )
    reply = json.loads(raw)
    if not reply["success"] or reply["result"]["sql"] != query or len(reply["result"]["records"]) >= 60000:
        raise ValueError(start)
    if not dest.exists():
        dest.with_suffix(".tmp").write_bytes(raw)
        dest.with_suffix(".tmp").replace(dest)
    print(start, len(reply["result"]["records"]), flush=True)


if __name__ == "__main__":
    day = dt.date(2026, 3, 29)
    while day < dt.date(2026, 12, 22):
        end = min(day + dt.timedelta(days=7), dt.date(2026, 12, 22))
        collect(day, end)
        day = end
