"""
Download New York's licensed emergency departments, with coordinates, from the
state's open data portal.

Two official tables are joined on `fac_id`:
  - Health Facility Certification Information (2g9y-7kqm): which facilities are
    certified for the service "Emergency Department"
  - Health Facility General Information (vn5v-hh5r): name, address, coordinates

Output: data/raw/ny_emergency_departments_<date>.csv
"""

import csv
import sys
from datetime import date
from pathlib import Path

import requests

BASE = "https://health.data.ny.gov/resource/"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
FIELDS = ["fac_id", "facility_name", "description", "address1", "city", "fac_zip",
          "county", "latitude", "longitude", "coordinate_note"]
GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"

# Two hospitals have no coordinates in the state file and an address the Census
# geocoder cannot resolve. Points are OpenStreetMap hospital buildings.
FROM_OSM = {
    "Stony Brook University Hospital": (40.9082694, -73.1151875, "way 561120861"),
    "Mount Sinai South Nassau": (40.6518227, -73.6306909, "way 364529078"),
}


def soql(dataset: str, **params) -> list[dict]:
    r = requests.get(BASE + dataset + ".json",
                     params={f"${k}": v for k, v in params.items()}, timeout=60)
    r.raise_for_status()
    return r.json()


def geocode(row: dict) -> bool:
    """Fill in coordinates from the street address when the state left them out."""
    if row["facility_name"] in FROM_OSM:
        row["latitude"], row["longitude"], ref = FROM_OSM[row["facility_name"]]
        row["coordinate_note"] = f"OpenStreetMap {ref} (state file has none)"
        return True
    r = requests.get(GEOCODER, timeout=60, params={
        "address": f"{row['address1']}, {row['city']}, NY {row['fac_zip'][:5]}",
        "benchmark": "Public_AR_Current", "format": "json"})
    r.raise_for_status()
    hits = r.json()["result"]["addressMatches"]
    if hits:
        row["longitude"] = hits[0]["coordinates"]["x"]
        row["latitude"] = hits[0]["coordinates"]["y"]
        row["coordinate_note"] = "geocoded from address (state file has none)"
    return bool(hits)


def main() -> None:
    certified = {r["fac_id"] for r in soql(
        "2g9y-7kqm", select="fac_id", limit=5000,
        where="attribute_type='Service' and attribute_value='Emergency Department'")}
    rows = {r["fac_id"]: r for r in soql("vn5v-hh5r", limit=50000) if r["fac_id"] in certified}
    missing = certified - set(rows)
    no_point = [f"{r['facility_name']}, {r['address1']}, {r['city']}"
                for r in rows.values() if not r.get("latitude") and not geocode(r)]
    if missing or no_point:
        print(f"warning: {len(missing)} certified ids not in the facility table; "
              f"{len(no_point)} could not be placed and are left out: {no_point}",
              file=sys.stderr)
    out = RAW / f"ny_emergency_departments_{date.today().isoformat()}.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted((r for r in rows.values() if r.get("latitude")),
                           key=lambda r: int(r["fac_id"])))
    print(f"{len(rows) - len(no_point)} emergency departments -> {out}")


if __name__ == "__main__":
    main()
