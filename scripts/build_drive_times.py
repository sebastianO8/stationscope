"""
The drive-time table: minutes from every station to every populated place.

One row per station, one column per census block group. Every question the app
answers is arithmetic on this table:
  - who is more than N minutes from an ambulance?   smallest value in each column
  - what if this station closed?                    delete its row, take the smallest again
  - what if this proposed location is real?         add its row
  - which agency would help most with an ambulance? add each row in turn, compare

Inputs
  - data/processed/stations.csv                     (scripts/build_stations.py)
  - data/raw/census_cenpop2020_bg_centroids_NY.txt  2020 Census population points
  - data/raw/ny_emergency_departments_<date>.csv
  - an OSRM routing server on 127.0.0.1:5001        (scripts/setup_osrm.sh)
Outputs
  - data/processed/places.csv        one row per block group, with nearest hospital
  - data/processed/drive_times.npz   seconds, stations x places, as 16-bit integers

Two islands need care. Fire Island and Fishers Island have no road to the rest of
New York, and their own roads are so few that OSRM drops them and moves the point
across the water. Pairs that would cross the water are set to FAR, and pairs on
the same island get a plain distance estimate. (Shelter Island is big enough that
OSRM handles it.)

FAR marks "more than MAX_MIN minutes, or no road connects them". Both mean the
same thing to a 15-45 minute cutoff, and it keeps the file small enough for git.
"""

import csv
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from build_ambulance_deserts import haversine_km, load_centroids, load_county_names

ROOT = Path(__file__).resolve().parent.parent
RAW, PROCESSED = ROOT / "data" / "raw", ROOT / "data" / "processed"
OSRM_URL = "http://127.0.0.1:5001"

MAX_MIN = 60
FAR = 65535
# Nothing further than this in a straight line can be driven in MAX_MIN minutes
# (it would need an average of 68 mph in a dead-straight line).
SEARCH_KM = 110
PLACES_PER_CALL = 100
POINTS_PER_CALL = 300
WORKERS = 4


def island(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    """0 = reachable by road, 1 = Fire Island, 2 = Fishers Island."""
    fire = (lon > -73.31) & (lon < -72.80) & (lat < 40.66 + (lon + 73.30) * 0.2)
    fishers = (lon > -72.04) & (lon < -71.90) & (lat > 41.24) & (lat < 41.30)
    return np.where(fire, 1, np.where(fishers, 2, 0))


def cut_off_islands(seconds: np.ndarray, points: list[dict], places: list[dict]) -> None:
    """Replace every pair that touches an island. Changes the table in place."""
    plat, plon = (np.array([p[k] for p in points]) for k in ("lat", "lon"))
    qlat, qlon = (np.array([p[k] for p in places]) for k in ("lat", "lon"))
    a, b = island(plat, plon)[:, None], island(qlat, qlon)[None, :]
    seconds[a != b] = FAR
    for i, j in zip(*np.nonzero((a == b) & (a > 0))):
        km = haversine_km(plat[i], plon[i], qlat[j], qlon[j]) * 1.4   # paths bend
        seconds[i, j] = min(FAR - 1, round(km / 32 * 3600)) if km / 32 * 60 <= MAX_MIN else FAR


def grid_chunks(places: list[dict], cell_deg: float = 0.25) -> list[list[int]]:
    """Indices of nearby places, grouped by grid cell and never across cells.

    Cutting one long sorted list instead once paired Chautauqua with stations
    250 km away (see CLAUDE.md, 2026-08-09), so each cell is split on its own.
    """
    cells: dict[tuple, list[int]] = defaultdict(list)
    for i, p in enumerate(places):
        cells[(round(p["lat"] / cell_deg), round(p["lon"] / cell_deg))].append(i)
    return [cell[k:k + PLACES_PER_CALL] for _, cell in sorted(cells.items())
            for k in range(0, len(cell), PLACES_PER_CALL)]


def osrm_seconds(origins: list[dict], destinations: list[dict], session: requests.Session) -> np.ndarray:
    """Seconds from each origin to each destination; NaN where no road connects."""
    coords = ";".join(f"{p['lon']:.6f},{p['lat']:.6f}" for p in origins + destinations)
    n = len(origins)
    url = (f"{OSRM_URL}/table/v1/driving/{coords}?annotations=duration"
           f"&sources={';'.join(map(str, range(n)))}"
           f"&destinations={';'.join(map(str, range(n, n + len(destinations))))}")
    for attempt in range(3):
        try:
            body = session.get(url, timeout=120).json()
            if body.get("code") != "Ok":
                raise requests.RequestException(body)
            return np.array(body["durations"], dtype=float)
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(2)
    raise AssertionError("unreachable")


def fill(points: list[dict], places: list[dict], chunks: list[list[int]],
         toward_points: bool = False) -> np.ndarray:
    """The points x places table. `toward_points` reverses the direction driven."""
    out = np.full((len(points), len(places)), FAR, dtype=np.uint16)
    plat = np.array([p["lat"] for p in points])
    plon = np.array([p["lon"] for p in points])

    def work(chunk: list[int]) -> None:
        group = [places[i] for i in chunk]
        lat = sum(p["lat"] for p in group) / len(group)
        lon = sum(p["lon"] for p in group) / len(group)
        spread = max(haversine_km(lat, lon, p["lat"], p["lon"]) for p in group)
        assert spread <= 45, f"chunk spans {spread:.0f} km: grouping bug"
        d = np.hypot((plat - lat) * 111.2, (plon - lon) * 111.2 * np.cos(np.radians(lat)))
        idx = np.flatnonzero(d <= SEARCH_KM + spread)
        with requests.Session() as session:
            for k in range(0, len(idx), POINTS_PER_CALL):
                part = idx[k:k + POINTS_PER_CALL]
                some = [points[i] for i in part]
                sec = (osrm_seconds(group, some, session).T if toward_points
                       else osrm_seconds(some, group, session))
                ok = ~np.isnan(sec) & (sec <= MAX_MIN * 60)
                out[np.ix_(part, chunk)] = np.where(ok, np.nan_to_num(sec), FAR).round().astype(np.uint16)

    t0 = time.time()
    with ThreadPoolExecutor(WORKERS) as pool:
        for n, _ in enumerate(pool.map(work, chunks), 1):
            if n % 60 == 0 or n == len(chunks):
                print(f"  {n}/{len(chunks)} chunks, {time.time() - t0:.0f}s", flush=True)
    return out


def reuse(points: list[dict], places: list[dict]) -> tuple:
    """Rows already computed for the same coordinates; -1 where there is none.

    Lets one corrected address be rebuilt in seconds. Delete drive_times.npz
    first to force a full rebuild, which is needed after changing the road data.
    """
    path = PROCESSED / "drive_times.npz"
    if path.exists():
        with np.load(path) as z:
            if "points" in z and list(z["geoid"]) == [p["geoid"] for p in places]:
                known = {tuple(p): i for i, p in enumerate(z["points"].tolist())}
                rows = np.array([known.get((p["lat"], p["lon"]), -1) for p in points])
                return rows, z["seconds"]
    return np.full(len(points), -1), None


def main() -> None:
    stations = pd.read_csv(PROCESSED / "stations.csv", dtype=str, keep_default_na=False)
    points = [{"lat": float(a), "lon": float(b)}
              for a, b in zip(stations.latitude, stations.longitude)]
    places, names = load_centroids(), load_county_names()
    with open(sorted(RAW.glob("ny_emergency_departments_*.csv"))[-1], newline="") as f:
        hospitals = [dict(r, lat=float(r["latitude"]), lon=float(r["longitude"]))
                     for r in csv.DictReader(f)]
    chunks = grid_chunks(places)
    old_rows, old = reuse(points, places)
    new = np.flatnonzero(old_rows < 0)
    print(f"{len(points)} stations x {len(places)} places; {len(new)} stations to compute", flush=True)
    seconds = np.empty((len(points), len(places)), dtype=np.uint16)
    if old is not None:
        seconds[old_rows >= 0] = old[old_rows[old_rows >= 0]]
    if len(new):
        seconds[new] = fill([points[i] for i in new], places, chunks)
    cut_off_islands(seconds, points, places)
    np.savez_compressed(PROCESSED / "drive_times.npz", seconds=seconds,
                        station_id=stations.station_id.to_numpy(dtype="U16"),
                        points=np.array([[p["lat"], p["lon"]] for p in points]),
                        geoid=np.array([p["geoid"] for p in places]))
    print(f"drive_times.npz: {(PROCESSED / 'drive_times.npz').stat().st_size / 1e6:.1f} MB")

    if (PROCESSED / "places.csv").exists():
        print("places.csv kept (delete it to recompute hospital times, then rerun build_basemap.py)")
        return
    print(f"{len(places)} places x {len(hospitals)} hospitals", flush=True)
    to_ed = fill(hospitals, places, chunks, toward_points=True)
    cut_off_islands(to_ed, hospitals, places)
    nearest = to_ed.argmin(axis=0)
    best = to_ed.min(axis=0)
    pd.DataFrame({
        "geoid": [p["geoid"] for p in places],
        "county": [names[p["county_fips"]] for p in places],
        "population": [p["population"] for p in places],
        "latitude": [p["lat"] for p in places],
        "longitude": [p["lon"] for p in places],
        "hospital": [hospitals[i]["facility_name"] if b < FAR else "" for i, b in zip(nearest, best)],
        "hospital_min": [round(b / 60, 1) if b < FAR else "" for b in best],
    }).to_csv(PROCESSED / "places.csv", index=False)


if __name__ == "__main__":
    main()
