#!/usr/bin/env bash
# Build the local routing server behind scripts/build_drive_times.py, and cut
# the two small files scripts/build_basemap.py needs.
#
#   brew install osrm-backend osmium-tool      (macOS; no Docker needed)
#   bash scripts/setup_osrm.sh ~/osm-work      (about 15 minutes, 3 GB of disk)
#
# Six states are downloaded, not one: a station in Pennsylvania may be the
# nearest to a New York town, and some New York roads are only reachable by
# crossing the line. Everything is clipped to New York plus about 45 km.
#
# Only roads a car would normally use are kept (no driveways, tracks or
# footpaths). That keeps memory under 2 GB, so it runs on an 8 GB laptop.

set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${1:?usage: setup_osrm.sh WORK_FOLDER}"
mkdir -p "$WORK" && cd "$WORK"

STATES="new-york pennsylvania new-jersey connecticut massachusetts vermont"
CLIP="$REPO/scripts/ny_plus_45km.geojson"
ROADS=motorway,motorway_link,trunk,trunk_link,primary,primary_link,secondary,secondary_link,tertiary,tertiary_link,unclassified,residential,living_street,road

for s in $STATES; do
  [ -f "$s.osm.pbf" ] || curl -fL -o "$s.osm.pbf" "https://download.geofabrik.de/north-america/us/$s-latest.osm.pbf"
  osmium tags-filter "$s.osm.pbf" w/highway r/type=restriction -o "$s-hw.osm.pbf" --overwrite
done

echo "==> Merge, clip, keep drivable roads"
osmium merge $(for s in $STATES; do echo "$s-hw.osm.pbf"; done) -o merged.osm.pbf --overwrite
osmium extract -p "$CLIP" merged.osm.pbf -o region.osm.pbf --overwrite
osmium tags-filter region.osm.pbf "w/highway=$ROADS" r/type=restriction -o drive.osm.pbf --overwrite

echo "==> Road names and settlements for the background map"
osmium tags-filter new-york-hw.osm.pbf w/highway=motorway,trunk,primary,secondary -o main.osm.pbf --overwrite
osmium export main.osm.pbf -f geojsonseq --geometry-types=linestring -o main.geojsonseq --overwrite
osmium tags-filter new-york.osm.pbf n/place=city,town,village,hamlet -o places.osm.pbf --overwrite
osmium export places.osm.pbf -f geojsonseq --geometry-types=point -o places.geojsonseq --overwrite

echo "==> Mapped ambulance and fire stations (scripts/extract_osm_stations.py)"
osmium tags-filter new-york.osm.pbf nwr/emergency=ambulance_station nwr/amenity=fire_station -o ems.osm.pbf --overwrite
osmium export ems.osm.pbf -f geojsonseq -o ems.geojsonseq --overwrite

echo "==> Routing files"
osrm-extract -t 4 -p "$(brew --prefix osrm-backend)/share/osrm/profiles/car.lua" drive.osm.pbf
osrm-partition -t 4 drive.osrm
osrm-customize -t 4 drive.osrm

cat <<EOF
==> Done. In one terminal, start the router:
      osrm-routed --algorithm mld --max-table-size 20000 -i 127.0.0.1 -p 5001 "$WORK/drive.osrm"
    In another:
      python scripts/build_drive_times.py
      python scripts/build_basemap.py "$WORK/main.geojsonseq" "$WORK/places.geojsonseq"
EOF
