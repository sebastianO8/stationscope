"""What-if page: lose an ambulance, gain one, or place several new ones.

Each scenario asks the engine for the nearest station twice, before and after a
change, and shows the places that crossed the cutoff in between.
"""

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

import ui
from engine import LEVELS, MAX_SHOWN

LOSE, GAIN, PLACE = ("An ambulance goes out of service", "A first-responder agency gets an ambulance",
                     "Best places for new ambulance posts")


# --- Rankings (cached: the same settings always give the same table) ---------------
@st.cache_data(max_entries=40, show_spinner="Comparing agencies…")
def loss_ranking(rows: tuple, cutoff: int) -> pd.DataFrame:
    """Per agency, the residents that no other agency reaches within the cutoff."""
    return ui.model().effect_of_closing(np.array(rows), cutoff).sort_values("lost", ascending=False)


@st.cache_data(max_entries=40, show_spinner="Comparing agencies…")
def gain_ranking(rows: tuple, candidates: tuple, cutoff: int) -> pd.DataFrame:
    return ui.model().effect_of_adding(np.array(rows), np.array(candidates), cutoff).sort_values(
        "gained", ascending=False)


@st.cache_data(max_entries=40, show_spinner="Choosing sites…")
def ten_sites(rows: tuple, candidates: tuple, cutoff: int) -> pd.DataFrame:
    """Sites are picked one after another, so the best 3 are the first 3 of these 10."""
    return ui.model().best_sites(np.array(rows), np.array(candidates), cutoff, 10)


def first_responders() -> pd.DataFrame:
    """Located first-responder stations that pass the sidebar's trust setting."""
    s = ui.model().stations
    levels = ui.LOCATION_CHOICES[st.session_state.get("trust", "All located stations")]
    return s[(s.role == "first_response") & s.evidence.isin(levels)]


# --- Shared pieces ----------------------------------------------------------------
def average_minutes(answer, where: np.ndarray) -> str:
    """Average drive for the residents of these places; anything over 60 counts as 60."""
    people = ui.model().population[where]
    mins = np.minimum(answer.seconds[where] / 60, MAX_SHOWN)
    return f"{(mins * people).sum() / people.sum():.0f} min"


def show_result(before, after, after_rows, changed: np.ndarray, facts: list, county: str | None,
                closed: list[str] = (), focus: list[str] = ()) -> None:
    """The map, the facts and the towns: the same for every scenario."""
    m, cut = ui.model(), ui.cutoff()
    ui.legend("beyond", "covered", "worse" if closed else "better", "station",
              *(["proposed"] if focus else []))
    ui.draw_map(after, after_rows, county=county, changed=changed, closed=closed, focus=focus,
                worse=bool(closed), height=520, key="what_if_map")
    left, right = st.columns([0.4, 0.6], gap="large")
    with left:
        st.markdown("### Before and after")
        ui.facts([("Residents beyond the cutoff now", ui.num(m.people_beyond(before, cut))),
                  ("In this scenario", ui.num(m.people_beyond(after, cut))), *facts])
    if not changed.any():
        return
    t = m.places.loc[changed, ["town", "county"]].assign(
        residents=m.population[changed],
        now=np.minimum(before.seconds[changed] / 60, MAX_SHOWN) * m.population[changed],
        then=np.minimum(after.seconds[changed] / 60, MAX_SHOWN) * m.population[changed])
    t = t.groupby(["town", "county"], as_index=False).sum().sort_values("residents", ascending=False)
    t["now"], t["then"] = t.now / t.residents, t.then / t.residents
    t["town"] = t.town.str.replace(r" (town|city|village|borough)$", r" (\1)", regex=True)
    with right:
        st.markdown("### Towns affected")
        st.dataframe(t, hide_index=True, width="stretch", height="content" if len(t) < 9 else 330,
                     column_config={
                         "town": st.column_config.TextColumn("Town or city", pinned=True),
                         "county": "County",
                         "residents": st.column_config.NumberColumn("Residents", format="localized"),
                         "now": st.column_config.NumberColumn("Drive now (min)", format="%.0f"),
                         "then": st.column_config.NumberColumn(
                             "Drive then (min)", format="%.0f",
                             help="Average for the affected residents. Over 60 minutes counts as 60.")})


# --- The three scenarios ----------------------------------------------------------
def lose_an_ambulance(rows: np.ndarray, before) -> None:
    m, cut = ui.model(), ui.cutoff()
    counted = m.stations.iloc[rows].assign(owner=m.owner[rows])
    counted["name"] = counted.name.where(counted.operator == "", counted.operator)
    ranking = loss_ranking(tuple(rows.tolist()), cut)
    # Every such resident is in exactly one agency's row, so the column adds up to all of them.
    st.markdown(f'<h2>About <span class="ss-warm">{ui.about(ranking.lost.sum())}</span> New Yorkers have '
                f"only one ambulance agency within {cut} minutes</h2>", unsafe_allow_html=True)
    st.write("When that agency's ambulances are all out, the next one is further than the cutoff. "
             "Choose an agency to see who depends on it.")
    in_state = counted[counted.evidence != "X"].drop_duplicates("owner")
    ranking = ranking.merge(in_state[["owner", "name", "county"]], on="owner")
    label = {r.owner: f"{r.name} ({r.county}): {ui.num(r.lost)} residents"
             for r in ranking.itertuples(index=False)}
    owner = st.selectbox("Scenario: no ambulance available from this agency", ranking.owner.tolist(),
                         format_func=label.get, key="lose_agency")
    sites = counted[counted.owner == owner]
    after_rows, after = ui.current(closed=sites.station_id.tolist())
    changed = after.beyond(cut) & ~before.beyond(cut)
    nearest = np.isin(before.station, sites.index)

    lost = int(m.population[changed].sum())
    if lost:
        st.markdown(f'<h3><span class="ss-bad">{ui.num(lost)}</span> more residents would be over '
                    f"{cut} minutes away</h3>", unsafe_allow_html=True)
    else:
        st.markdown(f"### Nobody new would be over {cut} minutes away")
        st.write("Every place this agency reaches within the cutoff is also reached by another "
                 "agency, though the drive may be longer.")
    if (sites.evidence == "C").any():
        ui.note("This agency's location is inferred, not confirmed. Check it on the "
                "Review locations page before relying on this result.")
    facts = [("Locations out of service", str(len(sites)))]
    if m.population[nearest].sum():
        facts += [("Residents closest to this agency", ui.num(m.population[nearest].sum())),
                  ("Their average drive now", average_minutes(before, nearest)),
                  ("From the next-nearest agency", average_minutes(after, nearest))]
    show_result(before, after, after_rows, changed, facts, sites.county.iloc[0],
                closed=sites.station_id.tolist())
    st.caption("The same thing happens for a while whenever all of an agency's crews are out on calls. "
               "This is driving time only and says nothing about the quality of the agency.")

    st.markdown("## Where one agency matters most")
    st.write("A high number means there is no backup nearby, not that the agency is in trouble.")
    st.dataframe(ranking[ranking.lost > 0][["name", "lost", "county"]], hide_index=True, width="stretch",
                 height=380, column_config={
                     "name": "Agency", "county": "County",
                     "lost": st.column_config.NumberColumn("Residents with no other agency in reach",
                                                           format="localized")})


def gain_an_ambulance(rows: np.ndarray, before) -> None:
    m, cut = ui.model(), ui.cutoff()
    helpers = first_responders()
    ranking = gain_ranking(tuple(rows.tolist()), tuple(helpers.index), cut)
    ranking = ranking[ranking.gained > 0].merge(m.stations, left_on="row", right_index=True)
    if ranking.empty:
        ui.note(f"No first-responder location would bring anyone within {cut} minutes. "
                "Try a shorter cutoff, or trust more locations in the sidebar.")
        return
    ranking = ranking.set_index("station_id", drop=False)
    st.write(f"First-responder agencies treat patients but cannot transport them. {len(ranking)} of "
             f"{len(helpers)} known locations would bring someone within {cut} minutes.")
    picks = st.multiselect(
        "Agencies that get an ambulance", ranking.station_id.tolist(), key="gain_picks",
        default=ranking.station_id.iloc[0], placeholder="Choose one or more",
        format_func=lambda i: f"{ranking.name[i]} ({ranking.county[i]}): {ui.num(ranking.gained[i])} residents")
    if picks:
        show_added(before, picks)
    else:
        ui.note("Choose at least one agency to see the change on the map.")

    st.markdown("## Which locations would reach the most people")
    st.dataframe(ranking.assign(level=ranking.evidence.map(LEVELS))[
        ["name", "county", "address", "level", "gained"]], hide_index=True, width="stretch", height=380,
        column_config={"name": "First-responder agency", "county": "County", "address": "Location",
                       "level": "Location evidence",
                       "gained": st.column_config.NumberColumn("Residents brought within the cutoff",
                                                               format="localized")})


def place_new_posts(rows: np.ndarray, before) -> None:
    m, cut = ui.model(), ui.cutoff()
    helpers = first_responders()
    sites = ten_sites(tuple(rows.tolist()), tuple(helpers.index), cut)
    if sites.empty:
        ui.note(f"No first-responder location would bring anyone within {cut} minutes.")
        return
    wanted = st.slider("Number of new ambulance posts", 1, 10, 3, key="posts")
    sites = sites.merge(m.stations, left_on="row", right_index=True)
    sites = sites.assign(order=range(1, len(sites) + 1), total=sites.gained.cumsum())
    chosen = sites.head(wanted)
    if len(chosen) < wanted:
        st.write("Only 1 site helps. After that one, no other location reaches anyone new." if len(chosen) == 1 else
                 f"Only {len(chosen)} sites help. After those, no other location reaches anyone new.")
    show_added(before, chosen.station_id.tolist())

    st.markdown("## Each new post helps less than the one before")
    st.write("Residents brought within the cutoff, in total, as posts are added.")
    bars = alt.Chart(sites).mark_line(color=ui.GREEN, strokeWidth=2.5, point=alt.OverlayMarkDef(
        color=ui.GREEN, size=60)).encode(
        x=alt.X("order:O", title="Number of new posts", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("total:Q", title=None, axis=alt.Axis(format="~s", tickCount=4)),
        tooltip=[alt.Tooltip("name:N", title="Site added"),
                 alt.Tooltip("total:Q", title="Residents, in total", format=",")])
    st.altair_chart(bars.properties(height=230), width="stretch")
    st.dataframe(chosen[["order", "name", "county", "address", "gained", "total"]], hide_index=True,
                 width="stretch", column_config={
                     "order": "Pick", "name": "Site", "county": "County", "address": "Location",
                     "gained": st.column_config.NumberColumn("Residents added", format="localized"),
                     "total": st.column_config.NumberColumn("Total so far", format="localized")})
    st.caption("How the sites are picked: take the existing first-responder building that reaches the most "
               "uncovered residents, count them as covered, and repeat. This is called a greedy method. "
               "It gives a good answer, not a guaranteed best one.")


def show_added(before, picks: list[str]) -> None:
    """Result for the two scenarios that add stations."""
    m, cut = ui.model(), ui.cutoff()
    after_rows, after = ui.current(added=picks)
    changed = before.beyond(cut) & ~after.beyond(cut)
    counties = m.stations.county[m.stations.station_id.isin(picks)].unique()
    st.markdown(f'<h2><span class="ss-good">{ui.num(m.population[changed].sum())}</span> residents '
                f"would come within {cut} minutes</h2>", unsafe_allow_html=True)
    ui.note("This is geographic reach only. Staffing, cost, state certification and whether the "
            "agency is willing are not modeled.")
    facts = [("Average drive now, for those residents", average_minutes(before, changed)),
             ("In this scenario", average_minutes(after, changed))]
    show_result(before, after, after_rows, changed, facts,
                counties[0] if len(counties) == 1 else None, focus=picks)
    if len(picks) > 1:
        st.caption("People reached by two of these locations are counted once.")


st.markdown("# What if")
ui.lede("Try a change and see who ends up closer to an ambulance, or further from one. "
        "These are scenarios to discuss, not predictions or recommendations.")
scenario = st.segmented_control("Scenario", [LOSE, GAIN, PLACE], default=LOSE, required=True,
                                label_visibility="collapsed", key="scenario")
current_rows, current_answer = ui.current()
{LOSE: lose_an_ambulance, GAIN: gain_an_ambulance, PLACE: place_new_posts}[scenario](
    current_rows, current_answer)
