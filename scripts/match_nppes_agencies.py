"""
Match every ambulance (ALS-registry) agency to its entry in the federal
provider registry (NPPES) and geocode the practice address found there.

Inputs:
  - data/processed/ny_ems_agencies_located.csv      (state registry + earlier passes)
  - data/raw/nppes_ny_ambulance_<date>.csv          (scripts/fetch_nppes_ambulance.py)
Output:
  - data/processed/nppes_matches.csv   one row per ambulance agency, matched or not

Every ambulance agency is matched, not only the unplaced ones. For the
unplaced ones the result is a new location. For the ones already placed it is
an independent second opinion, which is what lets us measure how often our
first location was wrong instead of assuming it was right.

RULE FOR ACCEPTING A MATCH
  1. Same place: the registry city or ZIP equals the NPPES practice or mailing
     city or ZIP.
  2. Same organisation: after dropping legal suffixes, the names contain the
     same words (`exact`), or are at least 90% similar AND agree on every
     distinctive word except spelling (`near`).
  Anything weaker is written as `candidate` for a person to judge, never used
  automatically. Two different organisations in one town often differ by one
  word ("Fire Department" / "Ambulance"), so a loose score is not evidence.
"""

import csv
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from geocode_agencies import CHUNK_SIZE, CITY_STATE_ZIP_RE, geocode_chunk
from match_hifld_agencies import core_similarity, digits, token_sort_ratio, tokens

ROOT = Path(__file__).resolve().parent.parent
RAW, PROCESSED = ROOT / "data" / "raw", ROOT / "data" / "processed"
LOCATED_CSV = PROCESSED / "ny_ems_agencies_located.csv"
OUTPUT_CSV = PROCESSED / "nppes_matches.csv"

LEGAL = {"inc", "incorporated", "llc", "ltd", "corp", "corporation", "the", "of", "and"}
CANDIDATE_FLOOR = 60
NEAR_FLOOR = 90
BOX_RE = re.compile(r"\bP\.?\s*O\.?\s*(BOX|DRAWER|BIX)\b|^BOX\b", re.IGNORECASE)

FIELDS = [
    "agency_key", "county", "agency_name", "city", "match_level", "name_score",
    "npi", "nppes_name", "nppes_last_updated", "street", "nppes_city", "zip",
    "geocode_status", "matched_address", "latitude", "longitude",
]


def latest_nppes() -> Path:
    files = sorted(RAW.glob("nppes_ny_ambulance_*.csv"))
    if not files:
        sys.exit("No NPPES file: run scripts/fetch_nppes_ambulance.py first.")
    return files[-1]


def agency_key(row: dict) -> str:
    """Stable id for a registry row: the registry has no public id we store."""
    slug = re.sub(r"[^a-z0-9]+", "-", f"{row['agency_name']} {row['city']}".lower())
    return f"{row['county_fips'] or '00000'}-{slug.strip('-')}"


def core_words(name: str) -> tuple[str, ...]:
    return tuple(sorted(t for t in tokens(name) if t not in LEGAL))


def compare(agency_name: str, entry_name: str) -> tuple[str, float]:
    """(level, score) where level is exact / near / candidate / ''."""
    score = token_sort_ratio(agency_name, entry_name)
    if core_words(agency_name) == core_words(entry_name):
        return "exact", 100.0
    if digits(agency_name) != digits(entry_name) and digits(agency_name) and digits(entry_name):
        return "", score
    if score >= NEAR_FLOOR and core_similarity(agency_name, entry_name) >= 85:
        return "near", score
    if score >= CANDIDATE_FLOOR:
        return "candidate", score
    return "", score


LEVELS = {"exact": 3, "near": 2, "candidate": 1, "": 0}


def best_match(agency: dict, entries: list[dict]) -> dict | None:
    m = CITY_STATE_ZIP_RE.match(agency["city"])
    city, zip5 = (m.group(1).upper(), m.group(3)) if m else (agency["city"].upper(), "")
    ranked = []
    for e in entries:
        same_place = zip5 in (e["loc_zip"], e["mail_zip"]) or city in (
            e["loc_city"].upper(), e["mail_city"].upper())
        if not same_place or not e["loc_street"] or BOX_RE.search(e["loc_street"]):
            continue
        if e["loc_state"] != "NY":
            continue
        for name in [e["name"], *filter(None, e["other_names"].split(" | "))]:
            level, score = compare(agency["agency_name"], name)
            if level:
                ranked.append((LEVELS[level], score, e["last_updated"], level, name, e))
    if not ranked:
        return None
    # Best evidence first; among equals the most recently updated entry wins.
    _, score, _, level, name, e = max(ranked, key=lambda r: r[:3] + (r[5]["npi"],))
    return {
        "match_level": level, "name_score": f"{score:.0f}", "npi": e["npi"],
        "nppes_name": name, "nppes_last_updated": e["last_updated"],
        "street": e["loc_street"], "nppes_city": e["loc_city"], "zip": e["loc_zip"],
    }


def main() -> None:
    entries = list(csv.DictReader(open(latest_nppes(), newline="")))
    agencies = [r for r in csv.DictReader(open(LOCATED_CSV, newline=""))
                if r["agency_type"] == "ambulance_als"]
    out = []
    for a in agencies:
        row = dict.fromkeys(FIELDS, "")
        row.update(agency_key=agency_key(a), county=a["county"],
                   agency_name=a["agency_name"], city=a["city"])
        row.update(best_match(a, entries) or {})
        out.append(row)

    todo = [r for r in out if r["npi"]]
    for i, r in enumerate(todo, 1):
        r["_id"], r["_city_name"], r["_state"], r["_zip"] = str(i), r["nppes_city"], "NY", r["zip"]
    with requests.Session() as s:
        for i in range(0, len(todo), CHUNK_SIZE):
            chunk = todo[i:i + CHUNK_SIZE]
            results = geocode_chunk(chunk, s)
            for r in chunk:
                g = results.get(r["_id"], {})
                r["geocode_status"] = g.get("match_status", "No_Match")
                r["matched_address"] = g.get("matched_address", "")
                r["latitude"], r["longitude"] = g.get("latitude", ""), g.get("longitude", "")

    with open(OUTPUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)

    unplaced = {agency_key(a) for a in agencies if not a["latitude"]}
    for label, keys in (("unplaced", unplaced),
                        ("already placed", {agency_key(a) for a in agencies} - unplaced)):
        rows = [r for r in out if r["agency_key"] in keys]
        print(f"{label}: {len(rows)} agencies")
        for level in ("exact", "near", "candidate", ""):
            sub = [r for r in rows if r["match_level"] == level]
            print(f"  {level or 'no match':10} {len(sub):4}   geocoded "
                  f"{sum(r['geocode_status'] == 'Match' for r in sub)}")


if __name__ == "__main__":
    main()
