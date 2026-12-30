"""
Would a different routing program give the same answer?

Our drive times come from OSRM. Most back roads have no speed limit in
OpenStreetMap, so any router has to guess, and those guesses decide who is just
inside or just outside 25 minutes. This asks Valhalla, a separate program with
its own guesses, about every place we put 20 minutes or more from an ambulance.
For each one it times our five quickest stations and keeps the best.

Uses the public Valhalla server run by FOSSGIS, one request a second, as its
usage policy asks. Takes about ten minutes. Only map coordinates are sent.
Output: data/audit/second_router_<date>.csv
"""

import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
from engine import Model  # noqa: E402

URL = "https://valhalla1.openstreetmap.de/sources_to_targets"
FROM_MIN, STATIONS_EACH = 20, 5


def main() -> None:
    m = Model()
    rows = m.counted()
    ours = m.nearest(rows).seconds / 60
    out = []
    for j in np.flatnonzero((ours >= FROM_MIN) & (m.population > 0)):
        best = rows[np.argsort(m.seconds[rows, j], kind="stable")[:STATIONS_EACH]]
        ask = {"sources": [{"lat": a, "lon": b} for a, b in
                           zip(m.stations.latitude.iloc[best], m.stations.longitude.iloc[best])],
               "targets": [{"lat": m.places.latitude[j], "lon": m.places.longitude[j]}],
               "costing": "auto"}
        theirs = None
        for attempt in range(3):
            try:
                reply = requests.post(URL, json=ask, timeout=30,
                                      headers={"User-Agent": "drive-time-comparison"})
                reply.raise_for_status()
                times = [r[0]["time"] for r in reply.json()["sources_to_targets"] if r[0]["time"]]
                theirs = min(times) / 60 if times else None
                break
            except (requests.RequestException, KeyError, ValueError):
                time.sleep(5 * (attempt + 1))
        out.append({"geoid": m.places.geoid[j], "county": m.places.county[j], "town": m.places.town[j],
                    "population": int(m.population[j]), "osrm_min": round(float(ours[j]), 1),
                    "valhalla_min": round(theirs, 1) if theirs else ""})
        time.sleep(1)
    path = ROOT / "data" / "audit" / f"second_router_{date.today()}.csv"
    pd.DataFrame(out).to_csv(path, index=False)
    print(f"{len(out)} places -> {path.name}")


if __name__ == "__main__":
    main()
