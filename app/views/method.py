"""Method and data: how the numbers are made, and how far to trust them."""

import json
from math import sqrt

import pandas as pd
import streamlit as st

import ui
from brief import SOURCES
from engine import LEVEL_HELP, LEVELS, PROCESSED

AUDIT = PROCESSED.parent / "audit" / "results.json"
SECOND_ROUTER = PROCESSED.parent / "audit" / "second_router_2026-12-25.csv"
CHANGE = PROCESSED.parent / "audit" / "change_from_first_version.csv"
# Maine Rural Health Research Center, "Ambulance Deserts", May 2023, New York page.
MAINE_PEOPLE, MAINE_STATIONS = 64069, 980
MAINE_LINK = "https://ruralhealthresearch.org/publications/1596"
LEWIS_LINK = "https://lewiscountyny.gov/public_notices/lewis-county-shares-findings-of-countywide-ems-study/"
CUTOFFS = (20, 25, 30)

m = ui.model()
counted = m.agencies[m.agencies.counts == "yes"]
located = int(counted.best_evidence.isin(list(LEVELS)).sum())


@st.cache_data(show_spinner="Working out every combination…")
def sensitivity() -> pd.DataFrame:
    """The headline number under every mix of the sidebar choices. Ignores reviews."""
    table = []
    for name, levels in ui.LOCATION_CHOICES.items():
        for neighbours in (False, True):
            use = m.counted(levels, neighbours)
            answer = m.nearest(use)
            table.append({"locations": name, "neighbours": "Counted" if neighbours else "Not counted",
                          "stations": len(use), **{str(c): m.people_beyond(answer, c) for c in CUTOFFS}})
    return pd.DataFrame(table)


def wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a share. Unlike the simple formula, it stays between 0 and
    100% and holds up for samples as small as ours."""
    p, spread = hits / n, z * z / n
    middle = (p + spread / 2) / (1 + spread)
    half = z * sqrt(p * (1 - p) / n + spread / (4 * n)) / (1 + spread)
    return max(0.0, middle - half), min(1.0, middle + half)


def audit_table(levels: dict) -> str:
    lines = ["| Evidence | Within 1 km | Within 5 km |", "|---|---|---|"]
    for key, r in levels.items():
        n = r["checked"]
        cells = ["none compared"] * 2
        if n:
            ranges = [(r[k], *wilson(r[k], n)) for k in ("within_1km", "within_5km")]
            cells = [f"{hits} of {n} (range {low:.0%} to {high:.0%})" for hits, low, high in ranges]
        lines.append(f"| {LEVELS.get(key, key)} | {cells[0]} | {cells[1]} |")
    return "\n".join(lines)


st.markdown("<h1>How the numbers are made, and how far to trust them</h1>", unsafe_allow_html=True)
body, side = st.columns([0.66, 0.34], gap="large")

with side:
    st.markdown("### On this page\n"
                "- [The calculation](#calculation)\n- [Where the stations come from](#stations)\n"
                "- [How accurate the locations are](#accuracy)\n- [Too high, and too low](#errors)\n"
                "- [Next to published work](#compare)\n- [How much the choices matter](#choices)\n"
                "- [What changed in this version](#changes)\n- [Data sources](#sources)\n- [How AI was used](#ai)")
    st.markdown("### Data")
    for file, label in (("stations.csv", "Stations (CSV)"), ("agencies.csv", "Agencies (CSV)")):
        st.download_button(label, (PROCESSED / file).read_bytes(), f"stationscope_{file}", "text/csv",
                           icon=":material/download:", on_click="ignore")
    st.caption("Stations has one row per location, with its evidence and source link. Agencies has one row for "
               "every service the state lists, counted or not, with the reason.")

with body:
    st.header("The calculation", anchor="calculation")
    st.markdown(f"""
1. A road-routing program gave us the drive time from every station to {len(m.places):,} places, which are Census
   block groups, each measured from the center of where its people live.
2. That makes one table: a row for each station, a column for each place.
3. For each place we take the smallest number in its column, which is the nearest station.
4. If that number is larger than the cutoff ({ui.cutoff()} minutes right now), the place is beyond it.
5. We add up the residents of those places, and that sum is the number on the map page.

Closing a station means leaving its row out and taking the smallest numbers again. Adding one means putting its row in.
""")

    st.header("Where the stations come from", anchor="stations")
    boxes = int((~counted.registry_street.str.match(r"\d")).sum())
    st.markdown(f"""
We count {len(counted)} agencies on the state's list that run ground ambulances for the public. (A few are second
registrations of the same service; we treat those as one when we ask who has a backup.) For {boxes} of them the list
gives a PO box or no street number, which cannot be put on a map. We filled those in from the federal provider
registry, mapped station buildings, and web research. {located} of the {len(counted)}
({located / len(counted):.0%}) now have a location. Each one carries a label for how we know:
""")
    used = m.stations[m.stations.role == "transport"]
    for level, name in LEVELS.items():
        st.markdown(f"- **{name}: {(used.evidence == level).sum()} stations.** {LEVEL_HELP[level]}")
    maybe = ((used.evidence == "P") & (used.agency_code == "")).sum()
    st.markdown(f"- **Not located: {len(counted) - located} agencies.** Their area may look worse than it is.\n"
                f"- **On public maps, but matching no agency on the state's list: {maybe} stations.** Some have closed. "
                "They are not counted, and each county page lists its own.\n\n"
                "The state and federal lists are both filled in by the agencies themselves, so the two agreeing "
                "does not count as confirmation.")

    st.header("How accurate the locations are", anchor="accuracy")
    if AUDIT.exists():
        audit = json.loads(AUDIT.read_text())
        st.markdown(f"On {audit['date']} we drew random stations from each evidence level. A separate AI agent, "
                    "given only the agency's name, town and county, looked each one up from scratch. The table shows "
                    "how often it landed near the location on our map. "
                    f"{sum(r['not_searched'] for r in audit['levels'].values())} of the 120 were never looked up.")
        st.markdown(audit_table(audit["levels"]))
        if audit.get("note"):
            ui.note(ui.esc(audit["note"]))
        st.markdown("The ranges are 95% intervals (the Wilson method): small samples leave room for luck, and the "
                    "range shows how much. This measures whether two searches agree, so a mistake both made would "
                    "not show.")
    else:
        ui.note("<b>This check is not finished yet.</b> We have drawn a random sample of stations from each evidence "
                "level, to be looked up again without seeing the first answer. The results will appear here. Until "
                "then, read the labels above as rules we followed, not as measured accuracy.")

    st.header("The estimate can be too high, and too low", anchor="errors")
    other = pd.read_csv(SECOND_ROUTER).dropna(subset="valhalla_min")
    valhalla = int(other.population[other.valhalla_min > 25].sum())
    ours = int((other.osrm_min > 25).sum())
    agree = int(((other.osrm_min > 25) & (other.valhalla_min > 25)).sum())
    theirs = int((other.valhalla_min > 25).sum())
    st.markdown(f"""
**Too high**, if a real station is missing from the map, if the closest ambulance is across the state line and
neighboring states are switched off, or if the modeled speeds are slower than real driving.

**Road speeds** matter most near the line. Most back roads have no speed limit in the map data, so any routing program
has to guess, and ours guesses about 15 mph on the smallest ones. On four routes checked against Google Maps the
distances matched, but our times were 4% to 37% longer. We also asked a second open router, Valhalla,
about the {len(other)} places our model puts 20 minutes or more away. It puts at least {valhalla:,} people beyond 25 minutes.
Our model puts {ours} of those places beyond and Valhalla {theirs}, but only {agree} are the same ones. So trust the size of the total more than any single place close to the cutoff.

**Too low**, above all because a station is not a crew. Lewis County's own 2026 study counted 13 ambulances at seven
bases, ["only two to three of which are staffed around the clock"]({LEWIS_LINK}). It is also too low if an address
turns out to be an office with no ambulance in it, or if the ambulance is already out. The time to answer the call and
get a crew on the road is not in the number.

We do not know which side wins, so we show a range and not one answer.
""")

    table = sensitivity()
    # Neighbouring states not counted: every located station, then only those with a real address.
    wide, strict = table.iloc[0], table.iloc[2]
    everyone = m.population.sum()
    st.header("Next to published work", anchor="compare")
    st.markdown(f"""
The [Maine Rural Health Research Center]({MAINE_LINK}) counted "ambulance deserts" in 41 states in May 2023, also with
a 25-minute drive. We give two results, with and without the stations whose location is only inferred.

| New York, 25 minutes | Maine study | All located stations | Confirmed and documented |
|---|---|---|---|
| Residents beyond | {MAINE_PEOPLE:,} (0.3%) | {wide["25"]:,} ({wide["25"] / everyone:.1%}) | {strict["25"]:,} ({strict["25"] / everyone:.1%}) |
| Stations | {MAINE_STATIONS} | {wide["stations"]:,} | {strict["stations"]:,} |

Likely reasons for the differences: they used state EMS office addresses from 2021 and 2022, and ours are from the July
2026 list plus research; they measured Census blocks, which are smaller than our block groups; and their drive times
came from Esri, ours from OSRM on OpenStreetMap roads. We have not measured how much each one matters. Close totals would
not prove that the two studies mark the same places, and neither has been checked against real response times.
""")

    st.header("How much the choices matter", anchor="choices")
    st.markdown("Residents beyond the cutoff, for every mix of settings. This ignores any reviews you have made.")
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "locations": st.column_config.TextColumn("Locations trusted"),
        "neighbours": st.column_config.TextColumn("Neighboring states"),
        "stations": st.column_config.NumberColumn("Stations", format="localized"),
        **{str(c): st.column_config.NumberColumn(f"{c} min", format="localized") for c in CUTOFFS}})

    st.header("What changed in this version", anchor="changes")
    st.markdown(f"""
The first version said that between 310,062 and 546,536 New Yorkers were beyond 25 minutes. Most of that was missing
station addresses, not missing ambulances: it could not place about a third of the agencies, so the places near them
looked uncovered. It also made the opposite mistake, and counted 64 first-responder agencies as ambulances, although they
cannot drive a patient to a hospital. Now the state list is read with its service-type column, and
{located / len(counted):.0%} of public ambulance agencies have a location.
""")
    if CHANGE.exists():
        st.dataframe(pd.read_csv(CHANGE), hide_index=True, width="stretch", column_config={
            "step": st.column_config.TextColumn("Residents beyond 25 minutes", width="medium"),
            "stronger_locations_only": st.column_config.NumberColumn("Stronger locations only", format="localized"),
            "all_locations": st.column_config.NumberColumn("All locations", format="localized")})

    st.header("Data sources", anchor="sources")
    st.markdown("\n".join(f"- {f'[{name}]({url})' if url else name}, {when}. {use}."
                          for name, use, when, url in SOURCES))
    st.caption("Dates are for the copy used here. Road data © OpenStreetMap contributors.")

    st.header("How AI was used", anchor="ai")
    links = pd.read_csv(PROCESSED / "research_link_checks.csv")
    st.markdown(f"""
AI agents did the web research for station addresses and most of the coding, under the author's direction. An AI agent
can misread a page or invent a link, so a separate program re-opened every cited link and looked for the street address
on the page. It checked {len(links)} citations: {(links.result == "found").sum()} showed the address,
{(links.result == "not_found").sum()} did not, and {(links.result == "unreadable").sum()} could not be read by a
program. An address without a confirmed page is labeled Inferred at best, unless an official list also gives it or a
mapped station with the agency's name stands there.
""")
