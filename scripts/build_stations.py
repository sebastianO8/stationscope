"""
Build the one station table the whole app runs on: every place in New York we
believe an EMS agency operates from, how we know, and whether it counts.

WHO COUNTS AS AN AMBULANCE (role = "transport")
  The state registry lists the agency as "Ambulance" (not "First Responder"), it
  runs at least one ground ambulance, and it serves the general public. Air
  ambulances, factory brigades and campus squads are kept but do not count.

HOW SURE WE ARE OF THE LOCATION (evidence level)
  A  Confirmed   A web page (usually the agency's, a county's or local news) gives
                 this address for the station and our link checker found it there; or
                 an address from an official list or our research sits on a mapped
                 ambulance or fire station that shares the agency's name.
  B  Documented  An official list (state registry or federal provider registry), or
                 a checked news/map page, gives this street address, but nothing
                 yet shows ambulances are kept there. It could be an office.
  C  Inferred    We matched the agency by name to a building on a map, or have only
                 a weak or unconfirmed source.
  P  Proposed    A person has to judge it: a possible match, or an ambulance station
                 drawn on a map that we cannot tie to a registered agency (some
                 belong to squads that have closed). Never counted.
  X  Out of state  A neighbouring state's station. Counted only when the user
                 switches it on.
The state and federal lists are both filled in by the agency itself, so the two
agreeing is NOT treated as confirmation. If research could not tell whether an
agency still operates, none of its locations is graded above C.

Fixes made by hand are rows in data/raw/corrections_*.csv, each with a reason and
a source: exclude, link (map pin -> agency), ignore, nosite, point, operator (one
service, several registrations), cap (highest grade allowed), question and office
(both feed the review page).

Inputs: registry.csv, ny_ems_agencies_located.csv, nppes_matches.csv,
        research_link_checks.csv (data/processed); corrections_*.csv, station_research_*.json,
        usgs_ambulance_stations_*.csv, osm_ny_ems_*.csv, hifld_*.geojson (data/raw)
Output: data/processed/stations.csv, data/processed/agencies.csv
"""

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from build_ambulance_deserts import haversine_km, load_centroids, load_county_names
from geocoding import geocode
from match_nppes_agencies import agency_key

ROOT = Path(__file__).resolve().parent.parent
RAW, PROCESSED = ROOT / "data" / "raw", ROOT / "data" / "processed"
# An address this close to a mapped building is that building. Fire stations get
# the tighter limit: cities have so many that a wider one would match by chance.
WITNESS_KM = {"ambulance": 0.3, "fire": 0.15}
SAME_SITE_KM = 0.3
NEW_SITE_KM = 1.0  # a mapped station closer than this to one we have adds nothing
BORDER_KM = 45.0   # 25 minutes at highway speed
OWN_SITE_ONLY = {"Industrial": "factory or plant brigade", "College": "campus squad",
                 "US Government": "federal site"}
LEVEL_NAMES = {"A": "Confirmed", "B": "Documented", "C": "Inferred",
               "P": "Proposed", "X": "Out of state"}
STATION_FIELDS = ["station_id", "agency_code", "name", "county", "role", "evidence",
                  "address", "latitude", "longitude", "basis", "source_url", "ambulances", "operator"]
AGENCY_FIELDS = ["agency_code", "agency_name", "county", "city", "registry_street",
                 "service_type", "ambulances", "level_of_care", "ownership", "counts",
                 "why_not", "status", "sites", "best_evidence", "note", "question"]


def read(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def newest(pattern: str) -> Path:
    return sorted(RAW.glob(pattern))[-1]


def km(a: dict, b: dict) -> float:
    return haversine_km(float(a["latitude"]), float(a["longitude"]),
                        float(b["latitude"]), float(b["longitude"]))


def mapped_buildings() -> list[tuple]:
    """(kind, latitude, longitude, name, source, address) from three public maps."""
    out = [("ambulance", float(r["latitude"]), float(r["longitude"]), r["name"],
            "USGS National Map", f"{r['address']}, {r['city']}")
           for r in read(newest("usgs_ambulance_stations_*.csv")) if r["state"] == "NY"]
    out += [(r["kind"], float(r["latitude"]), float(r["longitude"]), r["name"], "OpenStreetMap", "")
            for r in read(newest("osm_ny_ems_*.csv"))]
    for f in json.load(open(newest("hifld_fire_ems_stations_*.geojson")))["features"]:
        lon, lat = f["geometry"]["coordinates"][:2]
        out.append(("fire", lat, lon, f["properties"]["NAME"], "HIFLD", ""))
    return out


class Witnesses:
    """Mapped ambulance and fire station buildings, searchable by distance."""

    def __init__(self, buildings: list[tuple]) -> None:
        self.cells = defaultdict(list)
        for p in buildings:
            self.cells[round(p[1], 1), round(p[2], 1)].append(p)

    def near(self, lat: float, lon: float, agency: str) -> str:
        """The closest mapped building here that shares a distinctive word with the
        agency's name. A firehouse that merely stands nearby proves nothing."""
        hits = []
        for i in (-0.1, 0, 0.1):
            for j in (-0.1, 0, 0.1):
                for kind, y, x, name, source, _ in self.cells.get((round(lat + i, 1), round(lon + j, 1)), []):
                    d = haversine_km(lat, lon, y, x)
                    if d <= WITNESS_KM[kind] and (name_key(name) & name_key(agency)) - WEAK_WORDS:
                        hits.append((d, name))
        return min(hits)[1] if hits else ""


GENERIC = set("""ambulance ambulances volunteer vol fire department dept district company co corps
    corporation corp inc incorporated llc ltd squad rescue emergency medical service services ems
    station unit first aid of the and at a town village city county community area mapped vac vfd
    number system health oxygen building""".split())


WEAK_WORDS = {"new", "york", "north", "south", "east", "west", "on", "in", "saint", "st", "lake"}


def name_key(name: str) -> frozenset:
    """The distinctive words of a name: "Greece Volunteer Ambulance, Inc." -> {greece}."""
    words = re.findall(r"[a-z]+", name.lower().replace("’", "'").replace("'s", "s"))
    return frozenset(w for w in words if w not in GENERIC and len(w) > 1)


def carries_name_of(name: str, lat: float, lon: float, agencies: list[dict],
                    sites: dict[str, list[dict]], county: str) -> dict | None:
    """The registered ambulance agency a mapped station is named after, if one clearly is.

    The distinctive words must be identical ("Oswego" is not "Southern Oswego"),
    only one agency may fit, and it must be in the same county or have another
    base within 40 km, because names repeat across the state.
    """
    if re.search(r"FDNY|^EMS Station \d|Fire Department Of New York", name):
        return next(a for a in agencies if a["agency_code"] == "0167")
    key = name_key(name)
    if not key:
        return None
    hits = [a for a in agencies if name_key(a["agency_name"]) == key
            and (a["county"] == county or any(
                haversine_km(lat, lon, float(s["latitude"]), float(s["longitude"])) <= 40
                for s in sites.get(a["agency_code"], [])))]
    return hits[0] if len(hits) == 1 else None


def full_address(street: str, city: str, zip5: str = "") -> str:
    return f"{street}, {city}, NY {zip5}".strip()


def split_city(city: str) -> tuple[str, str]:
    m = re.match(r"^(.*), [A-Z]{2} (\d{5})$", city)
    return (m.group(1), m.group(2)) if m else (city, "")


def public_note(note: str) -> str:
    """Research notes, minus the researcher's remarks about how a page was opened."""
    keep = [x for x in re.split(r"(?<=[.;])\s+(?=[A-Z])", note)
            if not re.search(r"snippet|search result|fetch|refused|404|openable|could not be opened|"
                             r"not opened|Verify\.|federal candidate|registry-federal", x, re.I)]
    text = " ".join(keep).replace("Wadsworth", "state laboratory registry")
    return re.sub(r"\bNPI\b", "The federal provider list", text).strip()


def open_question(a: dict, research: dict, fixes: dict) -> str:
    """What a person who knows the area could settle about this agency."""
    code = a["agency_code"]
    if code in fixes["question"]:
        return fixes["question"][code][0]["value"]
    if research.get("status") == "unknown":
        return "Does this service still run ambulances? We could not confirm it."
    if code in fixes["office"]:
        return "This address is a town hall or government office. Where are the ambulances kept?"
    if research.get("service_type") == "private_transport":
        return "Does this private service answer public 911 calls, or only move patients between hospitals?"
    return ""


def why_not_counted(a: dict, research: dict, fixes: dict) -> str:
    if a["service_type"] != "Ambulance":
        return "first responder: treats patients but cannot transport them"
    if a["agency_code"] in fixes["exclude"]:
        return fixes["exclude"][a["agency_code"]][0]["reason"]
    if a["ambulances"] == "0" or re.search(r"\bAir (Response|Methods)|Aviation", a["agency_name"]):
        return "no ground ambulance (air or special service)"
    if a["ownership"] in OWN_SITE_ONLY:
        return f"serves its own site only ({OWN_SITE_ONLY[a['ownership']]})"
    # "merged" still counts: the ambulances usually keep running from the same
    # building under the new name, so dropping them would invent a gap.
    if research.get("status") == "closed":
        return "closed according to our research"
    if research.get("service_type") in ("restricted", "air"):
        return "does not serve the general public"
    return ""


def main() -> None:
    registry = read(PROCESSED / "registry.csv")
    located = defaultdict(list)
    for r in read(PROCESSED / "ny_ems_agencies_located.csv"):
        located[r["agency_type"], r["county"], r["agency_name"], r["street"]].append(r)
    nppes = {r["agency_key"]: r for r in read(PROCESSED / "nppes_matches.csv")}
    research = {r["code"]: r for r in json.load(open(newest("station_research_*.json")))}
    checked = {(r["agency_code"], r["street"], r["source_url"]): r["result"]
               for r in read(PROCESSED / "research_link_checks.csv")}
    fixes = defaultdict(lambda: defaultdict(list))  # kind -> key -> rows
    for r in read(newest("corrections_*.csv")):
        fixes[r["kind"]][r["key"]].append(r)
    buildings = mapped_buildings()
    witness = Witnesses(buildings)

    # Geocode everything first, in one batch.
    queries = set()
    for a in registry:
        city, zip5 = split_city(a["city"])
        if re.match(r"\d", a["street"]):
            queries.add(full_address(a["street"], city, zip5))
        n = nppes.get(agency_key(a)) if a["list"] == "ambulance_als" else None
        if n and n["street"]:
            queries.add(full_address(n["street"], n["nppes_city"], n["zip"]))
        r = research.get(a["agency_code"], {})
        for s in [r, *r.get("other_stations", [])]:
            if s.get("street"):
                queries.add(full_address(s["street"], s.get("city", ""), s.get("zip", "") or ""))
    points = geocode(sorted(queries))
    for query, rows in fixes["point"].items():
        lat, lon = rows[0]["value"].split(";")
        points[query] = {"latitude": lat, "longitude": lon}

    def operator(code: str) -> str:
        return fixes["operator"][code][0]["value"] if code in fixes["operator"] else ""

    def shown(name: str) -> str:
        return name.strip(" ,")  # the registry prints one name with a trailing comma

    stations, agencies = [], []
    moved = set()  # a checked page gives a newer address than the older lists
    for a in registry:
        code, (city, zip5) = a["agency_code"], split_city(a["city"])
        old = located[a["list"], a["county"], a["agency_name"], a["street"]].pop(0)
        r = research.get(code, {})
        reason = why_not_counted(a, r, fixes)
        found: list[dict] = []

        def add(level: str, address: str, point: dict | None, basis: str, url: str = "") -> None:
            if not point or not point.get("latitude") or any(
                    x["value"].lower() in address.lower() for x in fixes["nosite"].get(code, [])):
                return
            if code in fixes["cap"] and level < fixes["cap"][code][0]["value"]:
                level, basis = fixes["cap"][code][0]["value"], fixes["cap"][code][0]["reason"]
            if r.get("status") == "unknown" and level < "C":
                level, basis = "C", basis + ". We could not confirm that this service still operates"
            site = {"evidence": level, "address": address, "basis": basis, "source_url": url,
                    "latitude": point["latitude"], "longitude": point["longitude"]}
            for s in found:
                if km(s, site) <= SAME_SITE_KM:  # same building: keep the stronger claim
                    if level < s["evidence"]:
                        s.update(site)
                    return
            found.append(site)

        def official(address: str, point: dict | None, source: str, url: str = "") -> None:
            """An address from an official list: A if a station building stands there."""
            if not point or not point.get("latitude"):
                return
            seen = witness.near(float(point["latitude"]), float(point["longitude"]), a["agency_name"])
            add("A" if seen else "B", address, point,
                f"{source}; matches mapped station “{seen}”" if seen else source, url)

        # 1. Researched addresses.
        replaced = False
        for i, s in enumerate([r, *r.get("other_stations", [])] if r else []):
            if not s.get("street"):
                continue
            addr = full_address(s["street"], s.get("city", ""), s.get("zip", "") or "")
            ok = checked.get((code, s["street"], s["source_url"])) == "found"
            strong = r["confidence"] == "high" if i == 0 else True
            usable = r["confidence"] in ("high", "medium") and ok
            before = len(found)
            if usable and strong:
                add("A", addr, points.get(addr), "address on the cited page, link checked", s["source_url"])
            elif usable:
                official(addr, points.get(addr), "address on the cited page, link checked", s["source_url"])
            elif points.get(addr) and (seen := witness.near(
                    float(points[addr]["latitude"]), float(points[addr]["longitude"]), a["agency_name"])):
                add("A", addr, points[addr], f"found by research; matches mapped station “{seen}”",
                    s["source_url"])
            else:
                add("C", addr, points.get(addr), "found by research, but the source is weak" if ok else
                    "found by research; the page could not be confirmed automatically", s["source_url"])
            if i == 0 and len(found) > before and r["verdict"] in ("different_address", "new_address") and usable:
                replaced = True  # a checked page contradicts the older address
                moved.add(code)

        # 2. Official lists, unless a checked page says the agency is elsewhere.
        n = nppes.get(agency_key(a), {}) if a["list"] == "ambulance_als" else {}
        if not replaced and not any(s["evidence"] == "A" for s in found):
            reg = full_address(a["street"], city, zip5)
            if points.get(reg):
                official(reg, points[reg], "street address in the state registry")
            elif old["coordinate_source"] == "census_street":
                official(old["matched_address"].title(), old, "street address in the state registry")
            elif n.get("match_level") in ("exact", "near"):
                addr = full_address(n["street"], n["nppes_city"], n["zip"])
                official(addr, points.get(addr) or n, "practice address in the federal provider registry",
                         f"https://npiregistry.cms.hhs.gov/provider-view/{n['npi']}")

        # 3. A name match to a mapped fire/EMS building, then unjudged candidates.
        if not found and old["coordinate_source"] == "hifld_station_name_match":
            add("C", old["hifld_station_name"], old, "matched by name to this fire/EMS station")
        if not found and n.get("match_level") == "candidate":
            addr = full_address(n["street"], n["nppes_city"], n["zip"])
            add("P", addr, points.get(addr) or n,
                f"possible match: listed federally as “{n['nppes_name']}”",
                f"https://npiregistry.cms.hhs.gov/provider-view/{n['npi']}")

        role = "excluded" if reason and a["service_type"] == "Ambulance" else (
            "first_response" if reason else "transport")
        for i, s in enumerate(sorted(found, key=lambda s: s["evidence"])):
            stations.append({**s, "station_id": f"S{code}-{i + 1}", "agency_code": code,
                             "name": shown(a["agency_name"]), "county": a["county"], "role": role,
                             "operator": operator(code),
                             "ambulances": a["ambulances"]})
        agencies.append({
            **{k: a.get(k, "") for k in AGENCY_FIELDS}, "agency_name": shown(a["agency_name"]),
            "registry_street": a["street"],
            "counts": "yes" if role == "transport" else "no", "why_not": reason,
            "status": r.get("status", ""), "sites": len(found),
            "best_evidence": min((s["evidence"] for s in found), default=""),
            "note": public_note(r.get("notes") or ""),
            "question": "" if reason else open_question(a, r, fixes)})

    # 4. Ambulance stations on public maps that none of the above gave us.
    sites = defaultdict(list)
    for s in stations:
        sites[s["agency_code"]].append(s)
    by_code = {a["agency_code"]: a for a in agencies}
    ambulances = [a for a in agencies if a["service_type"] == "Ambulance"]
    counting = [s for s in stations if s["role"] == "transport" and s["evidence"] != "P"]
    left_out = [s for s in stations if s["role"] == "excluded"]
    used_links = set()
    centroids = load_centroids()
    county_names = load_county_names()
    for kind, lat, lon, name, source, address in buildings:
        here = {"latitude": lat, "longitude": lon}
        if kind != "ambulance" or any(km(here, s) <= NEW_SITE_KM for s in counting):
            continue
        if re.search(r"Life ?(Net|Flight)|Mercy Flight", name) or any(km(here, s) <= 0.5 for s in left_out):
            continue  # air ambulances, campus squads and factory brigades
        close = min(centroids, key=lambda p: (p["lat"] - lat) ** 2 + (p["lon"] - lon) ** 2)
        county = county_names[close["county_fips"]]
        pin = f"M{lat:.3f}{lon:.3f}"
        if pin in fixes["ignore"]:
            continue
        for x in fixes["link"].get(pin, []):  # tied to an agency by hand
            code, web = x["value"], x["source"].startswith("http")
            linked = {**here, "agency_code": code, "name": by_code[code]["agency_name"],
                      "county": county, "role": "transport", "evidence": "B" if web else "C",
                      "address": address or f"mapped point {lat:.4f}, {lon:.4f}",
                      "station_id": f"S{code}-{len(sites[code]) + 1}", "ambulances": "",
                      "operator": operator(code), "source_url": x["source"] if web else "",
                      "basis": f"{source} shows an ambulance station here: “{name}”. {x['reason']}"}
            by_code[code]["sites"] += 1
            by_code[code]["best_evidence"] = min(by_code[code]["best_evidence"] or "Z", linked["evidence"])
            sites[code].append(linked)
            stations.append(linked)
            counting.append(linked)
            used_links.add(pin)
        if pin in used_links:
            continue
        owner = carries_name_of(name, lat, lon, ambulances, sites, county)
        if owner and (owner["counts"] == "no" or any(
                km(here, s) <= NEW_SITE_KM for s in sites[owner["agency_code"]])):
            continue  # already known, or an air / campus / factory service
        site = {**here, "role": "transport", "county": county, "ambulances": "", "operator":
                operator(owner["agency_code"]) if owner else "", "source_url":
                f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=18/{lat}/{lon}",
                "address": address or f"mapped point {lat:.4f}, {lon:.4f}"}
        if owner:
            code = owner["agency_code"]
            basis = f"{source} shows an ambulance station here with this agency's name: “{name}”"
            level = "C"
            if code in moved:
                level, basis = "P", basis + ". Its current address is elsewhere, so this may be the old building"
            site.update(agency_code=code, name=owner["agency_name"], evidence=level,
                        station_id=f"S{code}-{len(sites[code]) + 1}", basis=basis)
            by_code[code]["sites"] += 1
            by_code[code]["best_evidence"] = min(by_code[code]["best_evidence"] or level, level)
            sites[code].append(site)
        else:
            site.update(agency_code="", name=name or "Unnamed ambulance station", evidence="P",
                        station_id=pin,
                        basis=f"{source} shows an ambulance station here; we cannot tie it to a "
                              "registered ambulance agency. It may have closed or changed its name.")
        stations.append(site)
        counting.append(site)  # so the next map's copy of the same station is skipped

    # Neighbouring states, close enough to reach New York within the cutoff.
    border = [(p["lat"], p["lon"]) for p in centroids]
    grid = defaultdict(list)
    for lat, lon in border:
        grid[round(lat * 2), round(lon * 2)].append((lat, lon))
    n_out = 0
    for s in read(newest("usgs_ambulance_stations_*.csv")):
        if s["state"] == "NY":
            continue
        lat, lon = float(s["latitude"]), float(s["longitude"])
        near = (q for i in (-1, 0, 1) for j in (-1, 0, 1)
                for q in grid.get((round(lat * 2) + i, round(lon * 2) + j), []))
        if any(haversine_km(lat, lon, *q) <= BORDER_KM for q in near):
            n_out += 1
            stations.append({
                "station_id": f"{s['state']}-{n_out}", "agency_code": "", "name": s["name"],
                "county": s["state"], "role": "transport", "evidence": "X",
                "address": f"{s['address']}, {s['city']}, {s['state']}", "latitude": s["latitude"],
                "longitude": s["longitude"], "basis": "USGS National Map ambulance station",
                "source_url": "", "ambulances": "", "operator": ""})

    for path, fields, rows in ((PROCESSED / "stations.csv", STATION_FIELDS, stations),
                               (PROCESSED / "agencies.csv", AGENCY_FIELDS, agencies)):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)

    if set(fixes["link"]) - used_links:
        print("  WARNING, links not used:", sorted(set(fixes["link"]) - used_links))
    counted = [a for a in agencies if a["counts"] == "yes"]
    print(f"{len(counted)} agencies count as public ground ambulances; "
          f"{sum(a['sites'] > 0 and a['best_evidence'] != 'P' for a in counted)} have a location")
    print("  best evidence:", dict(sorted(Counter(a["best_evidence"] or "none" for a in counted).items())))
    print("  station points:", dict(Counter((s["role"], s["evidence"]) for s in stations)))
    print("  not counted:", dict(Counter(a["why_not"] for a in agencies if a["why_not"]
                                         and a["service_type"] == "Ambulance")))


if __name__ == "__main__":
    main()
