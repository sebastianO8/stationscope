"""
Small background map: county shapes, main roads, town names, and which town each
place is in.

Shipping our own background keeps the app free of map-tile accounts and keys,
and it works offline. Roads and names (c) OpenStreetMap contributors, ODbL.

Inputs
  - two newline-delimited GeoJSON files cut from the Geofabrik New York extract
    (commands in scripts/setup_osrm.sh); paths are given on the command line
  - data/raw/census_ny_towns_<year>/    Census town and city boundaries
  - data/processed/places.csv
Outputs
  - data/processed/basemap.json         counties, roads by class, settlements
  - data/processed/places.csv           gains a `town` column

    python scripts/build_basemap.py ROADS.geojsonseq SETTLEMENTS.geojsonseq
"""

import json
import sys
from pathlib import Path

import duckdb
import pandas as pd
from shapely import STRtree, from_wkb, set_precision
from shapely.geometry import LineString, MultiLineString, Point, mapping, shape
from shapely.ops import linemerge, unary_union

ROOT = Path(__file__).resolve().parent.parent
RAW, PROCESSED = ROOT / "data" / "raw", ROOT / "data" / "processed"
CLASSES = {"motorway": 1, "trunk": 1, "primary": 2, "secondary": 3}
SIMPLIFY = {1: 0.002, 2: 0.002, 3: 0.003}     # degrees, about 200-300 m
MIN_LENGTH = {1: 0.01, 2: 0.015, 3: 0.03}     # drop fragments shorter than this


def lines(path: str):
    with open(path) as f:
        for raw in f:
            yield json.loads(raw.lstrip("\x1e"))


def main(roads_path: str, settlements_path: str) -> None:
    shp = next(RAW.glob("census_ny_towns_*/*.shp"))
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    towns = con.execute(f"SELECT NAMELSADCO, NAMELSAD, ST_AsWKB(geom) FROM ST_Read('{shp}')").fetchall()
    shapes = [from_wkb(bytes(t[2])) for t in towns]
    # Counties are their towns joined together. The town file is cut at the
    # shoreline; the usual county file runs to the middle of Lake Ontario.
    counties = []
    for name in sorted({t[0] for t in towns}):
        joined = unary_union([g.buffer(0) for t, g in zip(towns, shapes) if t[0] == name])
        counties.append({"type": "Feature", "properties": {"county": name.removesuffix(" County")},
                         "geometry": mapping(set_precision(joined.simplify(0.0025), 0.0001))})
    assert len(counties) == 62
    state = unary_union([shape(c["geometry"]).buffer(0.001) for c in counties]).buffer(0.01)

    by_class: dict[int, list] = {1: [], 2: [], 3: []}
    for f in lines(roads_path):
        c = CLASSES.get(f["properties"].get("highway"))
        if c:
            by_class[c].append(LineString(f["geometry"]["coordinates"]).simplify(0.0003))
    roads = []
    for c, parts in by_class.items():
        merged = linemerge(MultiLineString(parts)).intersection(state)
        for g in getattr(merged, "geoms", [merged]):
            g = g.simplify(SIMPLIFY[c])
            if g.geom_type == "LineString" and g.length >= MIN_LENGTH[c]:
                roads.append([c, [[round(x, 4), round(y, 4)] for x, y in g.coords]])

    labels = []
    for f in lines(settlements_path):
        p, (x, y) = f["properties"], f["geometry"]["coordinates"][:2]
        if p.get("name") and state.contains(Point(x, y)):
            pop = int("".join(ch for ch in p.get("population", "") if ch.isdigit()) or 0)
            labels.append([p["name"], p["place"], pop, round(x, 4), round(y, 4)])
    labels.sort(key=lambda r: -r[2])
    out = PROCESSED / "basemap.json"
    out.write_text(json.dumps({"counties": {"type": "FeatureCollection", "features": counties},
                               "roads": roads, "labels": labels}, separators=(",", ":")))
    print(f"{len(roads)} road lines, {len(labels)} names, {out.stat().st_size / 1e6:.1f} MB")

    tree = STRtree(shapes)
    places = pd.read_csv(PROCESSED / "places.csv", dtype={"geoid": str})
    points = [Point(x, y) for x, y in zip(places.longitude, places.latitude)]
    # Nearest, not "within": a population point on a shoreline can fall just
    # outside a simplified boundary.
    places["town"] = [towns[i][1] for i in tree.nearest(points)]
    places.to_csv(PROCESSED / "places.csv", index=False)
    print(f"{places.town.nunique()} towns and cities assigned")


if __name__ == "__main__":
    main(*sys.argv[1:3])
