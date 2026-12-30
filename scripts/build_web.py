"""
Write the data the plain website (web/) reads.

    python scripts/build_web.py

The website has no server: the browser downloads these files and does the same
arithmetic as app/engine.py. Run this again after any change to data/processed.
"""

import gzip
import html
import json
import shutil
import sys
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import brief  # noqa: E402
from engine import LEVEL_HELP, LEVELS, Model  # noqa: E402

WEB = ROOT / "web"
DATA = WEB / "data"
AUDIT = ROOT / "data" / "audit"
MAINE_LINK = "https://ruralhealthresearch.org/publications/1596"
LEWIS_LINK = ("https://lewiscountyny.gov/public_notices/"
              "lewis-county-shares-findings-of-countywide-ems-study/")
CHOICES = {"All located stations": ("A", "B", "C"),
           "Confirmed and documented": ("A", "B"),
           "Confirmed only": ("A",)}
CUTOFFS = (20, 25, 30)

e = html.escape


def dump(name: str, value) -> None:
    (DATA / name).write_text(json.dumps(value, separators=(",", ":")))


def table(head: list[str], rows: list[list]) -> str:
    cells = lambda tag, row: "".join(f"<{tag}>{e(str(c))}</{tag}>" for c in row)
    body = "".join(f"<tr>{cells('td', r)}</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{cells("th", head)}</tr></thead><tbody>{body}</tbody></table></div>'


def wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p, spread = hits / n, z * z / n
    middle = (p + spread / 2) / (1 + spread)
    half = z * sqrt(p * (1 - p) / n + spread / (4 * n)) / (1 + spread)
    return max(0.0, middle - half), min(1.0, middle + half)


def method_page(m: Model) -> str:
    """The method page as HTML. Its numbers do not depend on the visitor's settings."""
    counted = m.agencies[m.agencies.counts == "yes"]
    located = int(counted.best_evidence.isin(list(LEVELS)).sum())
    boxes = int((~counted.registry_street.str.match(r"\d")).sum())
    used = m.stations[m.stations.role == "transport"]
    levels = "".join(f"<li><b>{e(name)}: {(used.evidence == k).sum()} stations.</b> {e(LEVEL_HELP[k])}</li>"
                     for k, name in LEVELS.items())
    unmatched = ((used.evidence == "P") & (used.agency_code == "")).sum()

    audit = json.loads((AUDIT / "results.json").read_text())
    rows = []
    for key, r in audit["levels"].items():
        n = r["checked"]
        cells = ["none compared"] * 2
        if n:
            cells = [f"{r[k]} of {n} (range {wilson(r[k], n)[0]:.0%} to {wilson(r[k], n)[1]:.0%})"
                     for k in ("within_1km", "within_5km")]
        rows.append([LEVELS.get(key, key), *cells])
    missing = sum(r["not_searched"] for r in audit["levels"].values())

    other = pd.read_csv(AUDIT / "second_router_2026-12-25.csv").dropna(subset="valhalla_min")
    valhalla = int(other.population[other.valhalla_min > 25].sum())
    ours = int((other.osrm_min > 25).sum())
    theirs = int((other.valhalla_min > 25).sum())
    agree = int(((other.osrm_min > 25) & (other.valhalla_min > 25)).sum())

    mixes, results = [], {}
    for name, keep in CHOICES.items():
        for neighbours in (False, True):
            use = m.counted(keep, neighbours)
            people = [m.people_beyond(m.nearest(use), c) for c in CUTOFFS]
            results[name, neighbours] = (len(use), people)
            mixes.append([name, "Counted" if neighbours else "Not counted", f"{len(use):,}",
                          *(f"{p:,}" for p in people)])
    wide, strict = results["All located stations", False], results["Confirmed and documented", False]
    everyone = m.population.sum()

    change = pd.read_csv(AUDIT / "change_from_first_version.csv")
    changes = [[r.step, f"{r.stronger_locations_only:,}", f"{r.all_locations:,}"] for r in change.itertuples()]
    links = pd.read_csv(ROOT / "data" / "processed" / "research_link_checks.csv")
    sources = "".join(
        "<li>" + (f'<a href="{e(url)}">{e(name)}</a>' if url else e(name)) + f", {e(when)}. {e(use)}.</li>"
        for name, use, when, url in brief.SOURCES)

    return f"""
<h1>How the numbers are made, and how far to trust them</h1>
<h2>The calculation</h2>
<ol>
<li>A road-routing program gave us the drive time from every station to {len(m.places):,} places, which are Census
block groups, each measured from the center of where its people live.</li>
<li>That makes one table: a row for each station, a column for each place.</li>
<li>For each place we take the smallest number in its column, which is the nearest station.</li>
<li>If that number is larger than the cutoff (25 minutes unless you change it), the place is beyond it.</li>
<li>We add up the residents of those places, and that sum is the number on the map page.</li>
</ol>

<h2>Where the stations come from</h2>
<p>We count {len(counted)} agencies on the state's list that run ground ambulances for the public. (A few are second
registrations of the same service; we treat those as one when we ask who has a backup.) For {boxes} of them the list
gives a PO box or no street number, which cannot be put on a map. We filled those in from the federal provider
registry, mapped station buildings, and web research. {located} of the {len(counted)}
({located / len(counted):.0%}) now have a location. Each one carries a label for how we know:</p>
<ul>{levels}
<li><b>Not located: {len(counted) - located} agencies.</b> Their area may look worse than it is.</li>
<li><b>On public maps, but matching no agency on the state's list: {unmatched} stations.</b> Some have closed.
They are not counted, and each county page lists its own.</li></ul>
<p>The state and federal lists are both filled in by the agencies themselves, so the two agreeing does not count
as confirmation.</p>

<h2>How accurate the locations are</h2>
<p>On {e(audit["date"])} we drew random stations from each evidence level. A separate AI agent, given only the
agency's name, town and county, looked each one up from scratch. The table shows how often it landed near the
location on our map. {missing} of the 120 were never looked up.</p>
{table(["Evidence", "Within 1 km", "Within 5 km"], rows)}
<p class="note">{e(audit.get("note", ""))}</p>
<p>The ranges are 95% intervals (the Wilson method): small samples leave room for luck, and the range shows how
much. This measures whether two searches agree, so a mistake both made would not show.</p>

<h2>The estimate can be too high, and too low</h2>
<p><b>Too high</b>, if a real station is missing from the map, if the closest ambulance is across the state line and
neighboring states are switched off, or if the modeled speeds are slower than real driving.</p>
<p><b>Road speeds</b> matter most near the line. Most back roads have no speed limit in the map data, so any routing
program has to guess, and ours guesses about 15 mph on the smallest ones. On four routes checked against Google Maps
the distances matched, but our times were 4% to 37% longer. We also asked a second open router, Valhalla, about the
{len(other)} places our model puts 20 minutes or more away. It puts at least {valhalla:,} people beyond 25 minutes.
Our model puts {ours} of those places beyond and Valhalla {theirs}, but only {agree} are the same ones. So trust the
size of the total more than any single place close to the cutoff.</p>
<p><b>Too low</b>, above all because a station is not a crew. Lewis County's own 2026 study counted 13 ambulances at
seven bases, <a href="{LEWIS_LINK}">"only two to three of which are staffed around the clock"</a>. It is also too low
if an address turns out to be an office with no ambulance in it, or if the ambulance is already out. The time to
answer the call and get a crew on the road is not in the number.</p>
<p>We do not know which side wins, so we show a range and not one answer.</p>

<h2>Next to published work</h2>
<p>The <a href="{MAINE_LINK}">Maine Rural Health Research Center</a> counted "ambulance deserts" in 41 states in May
2023, also with a 25-minute drive. We give two results, with and without the stations whose location is only
inferred.</p>
{table(["New York, 25 minutes", "Maine study", "All located stations", "Confirmed and documented"],
       [["Residents beyond", "64,069 (0.3%)", f"{wide[1][1]:,} ({wide[1][1] / everyone:.1%})",
         f"{strict[1][1]:,} ({strict[1][1] / everyone:.1%})"],
        ["Stations", "980", f"{wide[0]:,}", f"{strict[0]:,}"]])}
<p>Likely reasons for the differences: they used state EMS office addresses from 2021 and 2022, and ours are from the
July 2026 list plus research; they measured Census blocks, which are smaller than our block groups; and their drive
times came from Esri, ours from OSRM on OpenStreetMap roads. We have not measured how much each one matters. Close
totals would not prove that the two studies mark the same places, and neither has been checked against real response
times.</p>

<h2>How much the choices matter</h2>
<p>Residents beyond the cutoff, for every mix of settings.</p>
{table(["Locations trusted", "Neighboring states", "Stations", *(f"{c} min" for c in CUTOFFS)], mixes)}

<h2>What changed from the first version</h2>
<p>The first version said that between 310,062 and 546,536 New Yorkers were beyond 25 minutes. Most of that was
missing station addresses, not missing ambulances: it could not place about a third of the agencies, so the places
near them looked uncovered. It also made the opposite mistake, and counted 64 first-responder agencies as
ambulances, although they cannot drive a patient to a hospital.</p>
{table(["Residents beyond 25 minutes", "Stronger locations only", "All locations"], changes)}

<h2>Data sources</h2>
<ul>{sources}</ul>
<p class="caption">Dates are for the copy used here. Road data © OpenStreetMap contributors.
Download <a href="data/stations.csv" download>stations (CSV)</a> or
<a href="data/agencies.csv" download>agencies (CSV)</a>.</p>

<h2>How AI was used</h2>
<p>AI agents did the web research for station addresses and most of the coding, under the author's direction. An AI
agent can misread a page or invent a link, so a separate program re-opened every cited link and looked for the street
address on the page. It checked {len(links)} citations: {(links.result == "found").sum()} showed the address,
{(links.result == "not_found").sum()} did not, and {(links.result == "unreadable").sum()} could not be read by a
program. An address without a confirmed page is labeled Inferred at best, unless an official list also gives it or a
mapped station with the agency's name stands there.</p>
"""


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    m = Model()

    # Only stations that can ever count need a row of drive times.
    s = m.stations.assign(owner=m.owner, row=-1)
    keep = np.flatnonzero((s.role == "transport") & s.evidence.isin(list("ABCX")))
    s.loc[keep, "row"] = range(len(keep))
    seconds = m.seconds[keep].astype("<u2")
    (DATA / "drive_times.bin.gz").write_bytes(gzip.compress(seconds.tobytes(), 9, mtime=0))

    dump("stations.json", s[["station_id", "agency_code", "name", "county", "role", "evidence", "address",
                             "latitude", "longitude", "basis", "source_url", "ambulances", "owner",
                             "row"]].to_dict("records"))
    a = m.agencies[["agency_code", "agency_name", "county", "city", "registry_street", "service_type",
                    "level_of_care", "counts", "why_not", "best_evidence", "note", "question"]]
    dump("agencies.json", a.to_dict("records"))
    p = m.places
    dump("places.json", {
        "county": p.county.tolist(), "town": p.town.tolist(), "population": p.population.tolist(),
        "lat": p.latitude.round(5).tolist(), "lon": p.longitude.round(5).tolist(),
        "hospital": [None if pd.isna(v) else v for v in p.hospital_min.tolist()]})
    shutil.copy(ROOT / "data" / "processed" / "basemap.json", DATA / "basemap.json")
    for file in ("stations.csv", "agencies.csv"):
        shutil.copy(ROOT / "data" / "processed" / file, DATA / file)
    dump("brief.json", {"css": brief.CSS, "limits": brief.LIMITS, "sources": brief.SOURCES})
    (DATA / "method.html").write_text(method_page(m))
    print(f"{len(s)} stations ({len(keep)} with drive times), {len(p)} places -> {DATA}")


if __name__ == "__main__":
    main()
