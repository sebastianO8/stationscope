"""
Why did the headline number change? One step at a time, at 25 minutes.

  1. first version as published
  2. same stations, new road data and router
  3. minus its First Responder agencies, which were never ambulances (64 of the
     76 in the registry had a location)
  4. today's station table

Needs the routing server (scripts/setup_osrm.sh). Output:
data/audit/change_from_first_version.csv
"""

import csv

import numpy as np
import pandas as pd

from build_drive_times import PROCESSED, ROOT, cut_off_islands, fill, grid_chunks
from build_ambulance_deserts import load_centroids


def main() -> None:
    old = pd.read_csv(PROCESSED / "ny_ems_agencies_located.csv", dtype=str, keep_default_na=False)
    registry = pd.read_csv(PROCESSED / "registry.csv", dtype=str, keep_default_na=False)
    keys = ["county", "agency_name", "street"]
    kind = registry[registry.list == "ambulance_als"].drop_duplicates(keys)[keys + ["service_type"]]
    old = old[(old.agency_type == "ambulance_als") & (old.latitude != "")].merge(kind, on=keys, how="left")
    places = load_centroids()
    people = np.array([p["population"] for p in places])
    points = [{"lat": float(a), "lon": float(b)} for a, b in zip(old.latitude, old.longitude)]
    seconds = fill(points, places, grid_chunks(places))
    cut_off_islands(seconds, points, places)

    def beyond(rows) -> int:
        return int(people[seconds[np.flatnonzero(rows)].min(axis=0) > 25 * 60].sum())

    first = pd.read_csv(PROCESSED / "ambulance_deserts_by_block_group.csv")
    own = (old.coordinate_source == "census_street").to_numpy()
    real = (old.service_type != "First Responder").to_numpy()
    new = np.load(PROCESSED / "drive_times.npz")["seconds"]
    st = pd.read_csv(PROCESSED / "stations.csv", dtype=str, keep_default_na=False)
    today = lambda levels: int(people[new[np.flatnonzero(
        (st.role == "transport") & st.evidence.isin(levels))].min(axis=0) > 25 * 60].sum())
    rows = [
        ("First version as published", first.population[first.desert_strict].sum(),
         first.population[first.desert_full].sum()),
        ("Same stations, new roads and router", beyond(own), beyond(own | True)),
        ("Without the First Responder agencies", beyond(own & real), beyond(real)),
        ("Today's station table", today(["A", "B"]), today(["A", "B", "C"])),
    ]
    with open(ROOT / "data" / "audit" / "change_from_first_version.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["step", "stronger_locations_only", "all_locations"])
        w.writerows(rows)
    for r in rows:
        print(f"{r[0]:40} {int(r[1]):>9,} {int(r[2]):>9,}")


if __name__ == "__main__":
    main()
