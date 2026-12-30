"""
Ambulance and fire stations drawn on OpenStreetMap in New York.

Input:  a newline-delimited GeoJSON file cut from the Geofabrik New York extract
        (scripts/setup_osrm.sh makes it)
Output: data/raw/osm_ny_ems_<date>.csv     kind, name, latitude, longitude
Licence: (c) OpenStreetMap contributors, ODbL.

    python scripts/extract_osm_stations.py ems.geojsonseq 2026-12-24
"""

import csv
import json
import sys
from pathlib import Path

from shapely.geometry import shape

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


def main(path: str, date: str) -> None:
    rows = set()  # a building comes out twice (line and area); the set drops the repeat
    with open(path) as f:
        for line in f:
            item = json.loads(line.lstrip("\x1e"))
            tags, c = item["properties"], shape(item["geometry"]).envelope.centroid
            kind = "ambulance" if tags.get("emergency") == "ambulance_station" else "fire"
            rows.add((kind, tags.get("name", ""), round(c.y, 5), round(c.x, 5)))
    out = RAW / f"osm_ny_ems_{date}.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kind", "name", "latitude", "longitude"])
        w.writerows(sorted(rows))
    print(f"{len(rows)} stations -> {out.name}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
