"""
Score the blind check of station locations.

120 agencies were drawn at random, 40 from each evidence level. Separate AI
agents that could not see our answer looked for each agency's main station on their own, and
were told not to use the lists our answer came from. This measures how far apart
the two answers are.

Inputs:  data/audit/sample_<date>.csv, data/audit/blind_answers_<date>.json
Output:  data/audit/results.json
"""

import json
from pathlib import Path

import pandas as pd

from build_ambulance_deserts import haversine_km
from geocoding import geocode

ROOT = Path(__file__).resolve().parent.parent
AUDIT = ROOT / "data" / "audit"
DATE = "2026-12-25"
NOTE = ("The check stopped early: the web-search allowance ran out with 29 of the 120 answered, and "
        "2 of those answers could not be put on a map. The 27 compared are probably the easier ones "
        "to find, so read this as encouraging, not as an error rate for the whole map.")


def address(r: dict) -> str:
    return f"{r['street']}, {r.get('city', '')}, NY {r.get('zip') or ''}".strip()


def main() -> None:
    sample = pd.read_csv(AUDIT / f"sample_{DATE}.csv", dtype=str, keep_default_na=False)
    stations = pd.read_csv(ROOT / "data/processed/stations.csv", dtype=str, keep_default_na=False)
    answers = {r["code"]: r for r in json.loads((AUDIT / f"blind_answers_{DATE}.json").read_text())}
    points = geocode(sorted({address(r) for r in answers.values()}))
    levels = {k: {"checked": 0, "within_1km": 0, "within_5km": 0, "unplaceable": 0, "not_searched": 0} for k in "ABC"}
    for code, level in zip(sample.agency_code, sample.evidence):
        tally = levels[level]
        point = points.get(address(answers[code])) if code in answers else None
        ours = stations[(stations.agency_code == code) & (stations.evidence != "P")]
        if code not in answers:
            tally["not_searched"] += 1
            continue
        if not point or not point.get("latitude") or ours.empty:
            tally["unplaceable"] += 1
            continue
        km = min(haversine_km(float(point["latitude"]), float(point["longitude"]), float(a), float(b))
                 for a, b in zip(ours.latitude, ours.longitude))
        tally["checked"] += 1
        tally["within_1km"] += km <= 1
        tally["within_5km"] += km <= 5
    (AUDIT / "results.json").write_text(json.dumps(
        {"date": DATE, "note": NOTE, "levels": levels}, indent=2))
    print(json.dumps(levels, indent=1))


if __name__ == "__main__":
    main()
