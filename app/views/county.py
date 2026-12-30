"""County brief: what a county EMS coordinator can read, print, check and correct."""

import re
from datetime import date

import numpy as np
import pandas as pd
import streamlit as st

import brief
import ui
from engine import FAR, LEVELS, MAX_SHOWN

FIRST_SHOWN = "Jefferson"  # the first version could not place 11 of its 14 agencies
CARE = {"EMT-P": "Paramedic", "EMT-CC": "Critical care", "AEMT": "Advanced EMT", "EMT": "Basic (EMT)"}

KIND = r" (town|city|village|borough)$"

m = ui.model()
rows, answer = ui.current()
cut = ui.cutoff()
second = ui.second_agency(rows)


def town_table(county: str) -> pd.DataFrame:
    """One row per town: residents, gaps, average minutes, and the nearest agency."""
    t = m.by_area(answer, second, cut, "town")
    t = t[t.county == county].set_index("town")
    here = m.places[m.places.county == county]
    hospital = m.places.hospital_min.mul(60).fillna(FAR).to_numpy()
    for column, seconds in (("second_min", second), ("hospital_min", hospital)):
        mins = np.where(seconds == FAR, MAX_SHOWN, seconds / 60)[here.index]
        t[column] = (here.population * mins).groupby(here.town).sum() / t.residents

    s = m.stations
    label = s.name.where(s.county == county, s.name + " (" + s.county + ")").to_numpy()
    who = np.where(answer.station >= 0, label[answer.station], "None within 60 minutes")[here.index]
    lead = here.assign(who=who).groupby(["town", "who"]).population.sum().reset_index("who")
    lead = lead.sort_values("population").groupby("town").last()
    t["nearest"], t["nearest_share"] = lead.who, lead.population / t.residents
    t = t.sort_values(["beyond", "single", "avg_min"], ascending=False).reset_index()
    # The Census writes "Adams town"; "Adams (town)" still sorts and reads well.
    t["town"] = t.town.str.replace(KIND, r" (\1)", regex=True)
    return t


def why_off_map(agency) -> str:
    """Why an agency that should count has no station on the map right now."""
    if agency.best_evidence == "P":
        return "only a possible match so far (see Review locations)"
    if agency.best_evidence in LEVELS:
        return f"location is “{LEVELS[agency.best_evidence]}”, left out by your settings or your review"
    listed = f"the state lists {agency.registry_street}, {agency.city}" if agency.registry_street else "no address listed"
    return f"no street address found; {listed}"


def upper_first(text: str) -> str:  # str.capitalize() would also turn "NY" into "ny"
    return text[:1].upper() + text[1:]


# --- Which county: from the link, else the last one looked at ---------------------
counties = sorted(m.places.county.unique())
asked = st.query_params.get("county", "")
match = {c.lower(): c for c in counties}.get(asked.strip().lower())
if "brief_county" not in st.session_state:
    st.session_state.brief_county = match or st.session_state.get("last_county", FIRST_SHOWN)

county = st.selectbox("County", counties, key="brief_county", width=320)
if asked and not match:
    ui.note(f"There is no New York county called “{ui.esc(asked)}”. Pick one from the list.")
st.session_state.last_county = st.query_params["county"] = county

# --- The numbers ------------------------------------------------------------------
here = (m.places.county == county).to_numpy()
people = int(m.population[here].sum())
beyond = {c: int(m.population[here & answer.beyond(c)].sum()) for c in {cut, 20, 25, 30}}
towns = town_table(county)

agencies = m.agencies[m.agencies.county == county]
counted = agencies[agencies.counts == "yes"]
used = m.stations.iloc[rows]
sites = used[used.county == county].merge(
    m.agencies[["agency_code", "level_of_care", "note"]], on="agency_code", how="left").fillna("")
# Stations drawn on a public map that match no agency on the state's list.
unknown = m.stations[(m.stations.county == county) & (m.stations.evidence == "P")
                     & (m.stations.agency_code == "") & ~m.stations.index.isin(rows)]
off_map = counted[~counted.agency_code.isin(used.agency_code)]
weak = int((~counted.best_evidence.isin(["A", "B"])).sum())

if beyond[cut]:
    headline = (f"About {ui.about(beyond[cut])} of {county} County's {ui.num(people)} residents live more than "
                f"{cut} modeled minutes' drive from an ambulance station")
    spread = "At other cutoffs: " + ", ".join(
        (f"about {ui.about(beyond[c])}" if beyond[c] else "none") + f" at {c} minutes"
        for c in (20, 25, 30) if c != cut) + "."
else:
    headline = (f"Every populated place in {county} County is within {cut} modeled minutes' drive "
                "of an ambulance station")
    spread = "That does not prove every call is covered. Residents beyond other cutoffs: " + ", ".join(
        f"{ui.about(beyond[c])} at {c} minutes" for c in (20, 25, 30) if c != cut) + "."
single = int(towns.single.sum())
if single:
    spread += (f" {'Another' if beyond[cut] else 'About'} {ui.about(single)} have only one ambulance agency "
               f"within {cut} minutes, so they depend on that one being free.")
care = ""
if weak * 3 > len(counted):
    care = (f"Treat this number with care: for {weak} of the {len(counted)} ambulance agencies here, "
            "the location is inferred or missing.")

# --- The printable version --------------------------------------------------------
first_site = used.drop_duplicates("agency_code").set_index("agency_code").address
confirm = [(a.agency_name, (f"We used {first_site[a.agency_code]}. " if a.agency_code in first_site.index else "")
            + a.question) for a in counted.itertuples() if a.question]
left_out = m.stations[m.stations.evidence.isin(list("ABC"))].drop_duplicates("agency_code").set_index("agency_code")
confirm += [(a.agency_name, f"We have {left_out.address[a.agency_code]}, not counted in this version of the brief."
             if a.agency_code in left_out.index else upper_first(why_off_map(a)))
            for a in off_map.itertuples() if not a.question]
asked = {name for name, _ in confirm}
for level in "CB":  # weakest first, so the printed page keeps the ones most worth asking about
    confirm += [(s.name, f"We used {s.address} ({LEVELS[level].lower()}: {s.basis})")
                for s in sites[sites.evidence == level].itertuples() if s.name not in asked]
    if level == "C":
        confirm += [(s.name, f"A public map shows a station at {s.address}, but no agency on the state list matches. "
                     "Is it open, and who runs it? Not counted.") for s in unknown.itertuples()]
places = m.places[here].assign(lon=m.places.longitude, lat=m.places.latitude,
                               beyond=answer.beyond(cut)[here], no_backup=second[here] > cut * 60)
places["town"] = places.town.str.replace(KIND, "", regex=True)
shape = next(f["geometry"] for f in ui.county_shapes()["features"] if f["properties"]["county"] == county)
reviewed = len(ui.decisions())
settings = (f"{cut}-minute cutoff; {st.session_state.get('trust', 'All located stations').lower()}; neighboring "
            f"states {'counted' if st.session_state.get('neighbours') else 'not counted'}"
            + (f"; {reviewed} review decision{'s' if reviewed != 1 else ''} applied" if reviewed else ""))
printable = brief.page(
    county=county, headline=headline, spread=spread, care=care, settings=settings, cutoff=cut, towns=towns,
    svg=brief.svg_map(shape, places, used.assign(lon=used.longitude, lat=used.latitude,
                                                 sure=used.evidence.isin(["A", "B"]))),
    confirm=confirm, made=date.today().isoformat())

# --- The page ---------------------------------------------------------------------
slug = re.sub(r"\W+", "_", county.lower()).strip("_")
st.markdown(f"<h1>{ui.esc(headline)}</h1>", unsafe_allow_html=True)
ui.lede(ui.esc(spread))
if care:
    ui.note(ui.esc(care))
left, right = st.columns([0.68, 0.32], gap="large")
with left:
    ui.legend("beyond", "covered", "station", "inferred")
    ui.draw_map(answer, rows, county=county, height=560, key="county_map")
with right:
    st.markdown("### Take it to a meeting")
    st.download_button("Printable brief", printable.encode(), f"stationscope_{slug}_brief.html", "text/html",
                       icon=":material/print:", on_click="ignore")
    st.caption("Opens in any browser. Print it, or save it as a PDF. It has the map, the town table, and a list "
               "of station locations for the county to confirm.")
    st.markdown("### Why now")
    st.markdown("Counties had to file an EMS plan by December 19, 2026 under [General Municipal Law 122-b]"
                "(https://www.nysenate.gov/legislation/laws/GMU/122-B), covering gaps and who serves each area. "
                "The state then has 60 days to respond. This page is for checking and revising that plan.")
    st.caption("To share this page, copy its web address. The link keeps the county, but not the sidebar settings.")

st.markdown("## Town by town")
st.dataframe(towns[["town", "residents", "beyond", "single", "avg_min", "second_min", "hospital_min",
                    "nearest", "nearest_share"]],
             hide_index=True, width="stretch", column_config={
    "town": st.column_config.TextColumn("Town or city", pinned=True),
    "residents": st.column_config.NumberColumn("Residents", format="localized"),
    "beyond": st.column_config.NumberColumn(f"Beyond {cut} min", format="localized"),
    "single": st.column_config.NumberColumn(
        "One agency only", format="localized", help=f"Residents with exactly one ambulance "
        f"agency within {cut} minutes. If its ambulance is out, help comes from beyond the cutoff."),
    "avg_min": st.column_config.NumberColumn("Nearest (min)", format="%.0f",
                                             help="Drive from the nearest ambulance station."),
    "second_min": st.column_config.NumberColumn(
        "Second agency (min)", format="%.0f", help="Drive time from the nearest station of a different agency, "
        "for when the first ambulance is already out."),
    "hospital_min": st.column_config.NumberColumn(
        "Hospital ER (min)", format="%.0f", help="Nearest emergency department in New York. Hospitals across the state "
        "line are not included."),
    "nearest": st.column_config.TextColumn("Nearest by road for the most residents", width="medium"),
    "nearest_share": st.column_config.NumberColumn("Share of residents", format="percent",
                                                   help="Residents for whom that agency is the nearest."),
})
st.caption("Minutes are averages over residents; a place more than 60 minutes away, or reached only by ferry, "
           "counts as 60. Nearest by road "
           "does not mean responsible: the state assigns each service a territory, and we do not have those maps.")

st.markdown("## Ambulance stations in this county")
sites = sites.assign(level=sites.evidence.map(LEVELS).fillna("Accepted in review"),
                     care=sites.level_of_care.map(CARE).fillna("Not listed"),
                     source=sites.source_url)
st.dataframe(sites[["name", "level", "address", "basis", "source", "ambulances", "care", "note"]],
             hide_index=True, width="stretch", column_config={
    "name": st.column_config.TextColumn("Agency", pinned=True, width="medium"),
    "level": st.column_config.TextColumn("Location is"),
    "address": st.column_config.TextColumn("Address used", width="medium"),
    "basis": st.column_config.TextColumn("How we know", width="medium"),
    "source": st.column_config.LinkColumn("Source", display_text="Open"),
    "ambulances": st.column_config.TextColumn("Ambulances", help="The agency's total in the state registry, "
                                              "not the number staffed at any hour."),
    "care": st.column_config.TextColumn("Highest level of care", help="What the agency is certified for, "
                                        "not what is on duty around the clock."),
    "note": st.column_config.TextColumn("Research note", width="large"),
})
st.caption("The county is the one the state files the agency under; a few agencies also have stations elsewhere.")
if len(off_map):
    st.markdown(f"**Not on the map: {len(off_map)}.** People near these may be closer to an ambulance than shown.")
    st.markdown("\n".join(f"- {ui.esc(a.agency_name)}: {ui.esc(why_off_map(a))}" for a in off_map.itertuples()))
else:
    st.markdown("Every public ambulance agency the state lists in this county is on the map.")
if len(unknown):
    st.markdown(f"**Mapped, but not counted: {len(unknown)}.** Public maps show these ambulance stations, but no "
                "agency on the state's list matches. Some may have closed. Someone local will know.")
    st.markdown("\n".join(f"- {ui.esc(s.name)}, {ui.esc(s.address)}" for s in unknown.itertuples()))
apart = agencies[(agencies.counts != "yes") & (agencies.service_type == "Ambulance")]
if len(apart):
    st.markdown("**Licensed as ambulance services, but not counted:**")
    st.markdown("\n".join(f"- {ui.esc(a.agency_name)}: {ui.esc(a.why_not)}" for a in apart.itertuples()))

helpers = agencies[agencies.service_type != "Ambulance"]
st.markdown("## First responders")
st.markdown("The state lists none in this county." if not len(helpers) else
            "1 more agency here can treat a patient but cannot drive one to a hospital, so it does not shorten any "
            "time on this page." if len(helpers) == 1 else
            f"{len(helpers)} more agencies here can treat a patient but cannot drive one to a hospital, so they do "
            "not shorten any time on this page.")
if len(helpers):
    with st.expander("Show the first-responder agencies"):
        st.dataframe(helpers[["agency_name", "city"]], hide_index=True, width="stretch", column_config={
            "agency_name": "Agency", "city": "Mailing city"})

st.markdown("## What this does not measure")
st.markdown("\n".join(f"- **{a}** {b}" for a, b in brief.LIMITS))

st.markdown("## Take the data with you")
station_list = pd.concat([sites.drop(columns="source"), unknown.assign(level="Not counted")])
for column, label, table in zip(st.columns([1, 1, 2]), ("towns", "stations"), (towns, station_list)):
    column.download_button(f"Table of {label} (CSV)", table.to_csv(index=False).encode(),
                           f"stationscope_{slug}_{label}.csv", "text/csv",
                           icon=":material/download:", on_click="ignore")
