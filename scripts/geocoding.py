"""
Address -> point, using New York State's own geocoder, with an on-disk cache.

The state geocoder places most addresses on the actual building ("PointAddress"),
where the Census geocoder estimates a position along the street. Results are
cached in data/raw/geocode_cache.csv so a rebuild gives the same points and does
not send the same address twice.
"""

import csv
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import requests

URL = ("https://pubgis.health.ny.gov/arcgis/rest/services/NYS/GeocodeServer/"
       "geocodeAddresses")
CACHE = Path(__file__).resolve().parent.parent / "data" / "raw" / "geocode_cache.csv"
FIELDS = ["query", "latitude", "longitude", "score", "kind", "matched", "retrieved"]
BATCH = 100
MIN_SCORE = 85
# Kinds that mean a specific building or a position on the right street. A ZIP
# or town centre is not a station location and is never accepted.
GOOD_KINDS = {"PointAddress", "Subaddress", "StreetAddress", "StreetAddressExt", "StreetInt"}


def _ask_batch(queries: list[str]) -> list[dict]:
    """One batch request; every query gets a row, blank if nothing matched."""
    records = {"records": [{"attributes": {"OBJECTID": i, "SingleLine": q}}
                           for i, q in enumerate(queries)]}
    for attempt in range(4):
        try:
            r = requests.post(URL, timeout=90, data={
                "addresses": json.dumps(records), "outSR": 4326, "f": "json"})
            r.raise_for_status()
            hits = r.json()["locations"]
            break
        except (requests.RequestException, KeyError):
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))
    today = date.today().isoformat()
    rows = [dict.fromkeys(FIELDS, "") | {"query": q, "retrieved": today} for q in queries]
    for h in hits:
        at, loc = h["attributes"], h.get("location") or {}
        if at.get("Status") == "U" or not isinstance(loc.get("x"), (int, float)):
            continue
        rows[at["ResultID"]] |= {
            "latitude": f"{loc['y']:.6f}", "longitude": f"{loc['x']:.6f}",
            "score": f"{h['score']:.0f}", "kind": at.get("Addr_type", ""),
            "matched": at.get("Match_addr", "")}
    return rows


def _wrong_town(row: dict) -> bool:
    """A weak match in another town: "35 Main Street, Highland Falls" -> Harriman.

    A different town alone is normal, because post offices and towns rarely share
    borders. All 63 such matches were read by hand on 2026-12-25; most wrong ones
    were low scores off the numbered routes. Three that scored 97 or more are
    fixed in data/raw/corrections_*.csv.
    """
    asked = re.search(r"([^,]+), NY (\d{5})$", row["query"])
    got = re.search(r"([^,]+), NY, (\d{5})$", row["matched"])
    return bool(asked and got and asked[2] != got[2]
                and asked[1].strip().lower() != got[1].strip().lower()
                and float(row["score"]) < 95 and not re.search(r"\b(route|rte|rt)\b", row["query"], re.I))


def _save(cache: dict[str, dict]) -> None:
    with open(CACHE, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(cache[k] for k in sorted(cache))


def geocode(queries: list[str]) -> dict[str, dict]:
    """{query: row} for every query that resolved to a street-level point."""
    cache = {}
    if CACHE.exists():
        with open(CACHE, newline="") as f:
            cache = {r["query"]: r for r in csv.DictReader(f)}
    todo = sorted({q for q in queries if q and q not in cache})
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    with ThreadPoolExecutor(3) as pool:
        for rows in pool.map(_ask_batch, batches):
            cache |= {r["query"]: r for r in rows}
            _save(cache)  # after every batch, so an interruption loses nothing
    return {q: cache[q] for q in queries if q in cache
            and cache[q]["score"] and float(cache[q]["score"]) >= MIN_SCORE
            and cache[q]["kind"] in GOOD_KINDS and not _wrong_town(cache[q])}
