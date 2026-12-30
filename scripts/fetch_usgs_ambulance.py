"""
Download ambulance stations for New York and its five land neighbours from the
U.S. Geological Survey's National Map (structures layer 50, "Ambulance Services").

Two uses:
  - New York points are a second, independent witness for a station location;
  - points across the border stop border towns being called deserts just because
    our registry ends at the state line. They are always shown as a separate
    assumption, because a neighbour's ambulance only comes under mutual aid.

LOADDATE is when USGS loaded the record, not when anyone checked the building.

Output: data/raw/usgs_ambulance_stations_<date>.csv     (public domain)
"""

import csv
from datetime import date, datetime, timezone
from pathlib import Path

import requests

URL = "https://carto.nationalmap.gov/arcgis/rest/services/structures/MapServer/50/query"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
STATES = ["NY", "PA", "NJ", "CT", "MA", "VT"]
PAGE = 1000


def fetch(state: str) -> list[dict]:
    rows = []
    while True:
        r = requests.get(URL, timeout=90, params={
            "where": f"STATE='{state}'", "outFields": "*", "f": "geojson", "outSR": 4326,
            "resultOffset": len(rows), "resultRecordCount": PAGE, "orderByFields": "OBJECTID"})
        r.raise_for_status()
        got = r.json()["features"]
        rows += got
        if len(got) < PAGE:
            return rows


def main() -> None:
    out = RAW / f"usgs_ambulance_stations_{date.today().isoformat()}.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["state", "name", "address", "city", "zip", "loaded", "latitude", "longitude"])
        for state in STATES:
            rows = fetch(state)
            for x in rows:
                p = {k.lower(): v for k, v in x["properties"].items()}
                lon, lat = x["geometry"]["coordinates"][:2]
                loaded = p.get("loaddate")
                if isinstance(loaded, (int, float)):
                    loaded = datetime.fromtimestamp(loaded / 1000, timezone.utc).date().isoformat()
                w.writerow([state, p.get("name", ""), p.get("address", ""), p.get("city", ""),
                            p.get("zipcode", ""), loaded or "", f"{lat:.6f}", f"{lon:.6f}"])
            print(state, len(rows))
    print("->", out)


if __name__ == "__main__":
    main()
