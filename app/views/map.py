"""Front page: how many people, where, and how sure we are."""

import altair as alt
import streamlit as st

import ui

m = ui.model()
rows, answer = ui.current()
cut = ui.cutoff()
second = ui.second_agency(rows)
beyond = m.people_beyond(answer, cut)
single = int(m.population[~answer.beyond(cut) & (second > cut * 60)].sum())
counted = m.agencies[m.agencies.counts == "yes"]
counted = counted.assign(on_map=counted.agency_code.isin(m.stations.iloc[rows].agency_code))
located = int(counted.on_map.sum())

st.markdown(
    f'<h1>About <span class="ss-hot">{ui.about(beyond)}</span> New Yorkers live more than {cut} '
    f'minutes\' drive from an ambulance station. Another <span class="ss-warm">{ui.about(single)}</span> '
    "have only one ambulance agency in reach.</h1>", unsafe_allow_html=True)
trust = st.session_state.get("trust", "All located stations").lower()
ui.lede("If that one agency's ambulances are all busy or unstaffed, the next agency is more than "
        f"{cut} minutes away. These are modeled driving times, not response times, "
        f"counting {trust}{' and neighboring states' if st.session_state.get('neighbours') else ''}.")

ui.legend("beyond", "covered", "station", "inferred")
ui.draw_map(answer, rows, height=640, key="state_map")

one, two, three, four = st.columns([0.31, 0.23, 0.23, 0.23], gap="medium")
with one:
    st.markdown("### The cutoff matters")
    curve = m.curve(answer, range(10, 46))
    line = alt.Chart(curve).mark_line(color=ui.EMBER, strokeWidth=2.5).encode(
        x=alt.X("cutoff:Q", title="Cutoff (minutes)", scale=alt.Scale(domain=[10, 45]),
                axis=alt.Axis(values=[10, 15, 20, 25, 30, 35, 40, 45], grid=False)),
        y=alt.Y("people:Q", title=None, axis=alt.Axis(format="~s", tickCount=4)),
        tooltip=[alt.Tooltip("cutoff:Q", title="Cutoff (min)"),
                 alt.Tooltip("people:Q", title="Residents beyond", format=",")])
    here = alt.Chart(curve[curve.cutoff == cut]).mark_point(
        color=ui.EMBER, filled=True, size=110).encode(x="cutoff:Q", y="people:Q")
    st.altair_chart((line + here).properties(height=200), width="stretch")
    st.caption("Residents with no ambulance station inside each cutoff. Research on ambulance "
               "deserts uses 25 minutes.")
with two:
    st.markdown("### So does trusting an address")
    everyone = {name: m.people_beyond(ui.current(trust=name)[1], cut) for name in ui.LOCATION_CHOICES}
    ui.facts([(name, ui.num(n)) for name, n in everyone.items()])
    st.caption(f"Residents more than {cut} minutes away if we count only stations with that much "
               "evidence. Switch between them in the sidebar.")
with three:
    st.markdown("### So do road speeds")
    ui.facts([("As modeled", ui.num(beyond)),
              ("If driving is 10% faster", ui.num(m.people_beyond(answer, cut * 1.1))),
              ("If driving is 20% faster", ui.num(m.people_beyond(answer, cut * 1.2)))])
    st.caption("Most back roads have no speed limit in the map data, so routers guess. Google Maps gave "
               "shorter times than our model on all four test routes; a second open router gave a similar total.")
with four:
    st.markdown("### What is on the map")
    ui.facts([("Public ambulance agencies", ui.num(len(counted))),
              ("Placed on the map", f"{located} ({located / len(counted):.0%})"),
              ("Station locations counted", ui.num(len(rows)))])
    st.caption("First-responder squads that treat but cannot transport are not counted as "
               "ambulances. See Method and data.")

st.markdown("## County by county")
table = m.by_area(answer, second, cut).sort_values(["beyond", "single"], ascending=False)
have = counted.assign(ok=counted.best_evidence.isin(["A", "B"]),
                      no=~counted.on_map).groupby("county").agg(
    agencies=("agency_code", "size"), solid=("ok", "mean"), missing=("no", "sum"))
table = table.merge(have, left_on="county", right_index=True, how="left").fillna(0)
st.dataframe(
    table[["county", "beyond", "single", "share", "avg_min", "agencies", "solid", "missing"]],
    hide_index=True, width="stretch", height=430,
    column_config={
        "county": st.column_config.TextColumn("County", pinned=True),
        "beyond": st.column_config.NumberColumn(f"None within {cut} min", format="localized",
                                                help="Residents"),
        "single": st.column_config.NumberColumn("Only one agency", format="localized",
                                                help="Residents with exactly one agency in reach"),
        "share": st.column_config.NumberColumn("Share with none", format="percent"),
        "avg_min": st.column_config.NumberColumn("Average drive (min)", format="%.1f"),
        "agencies": st.column_config.NumberColumn("Ambulance agencies"),
        "solid": st.column_config.ProgressColumn(
            "Well-documented locations", format="percent", min_value=0, max_value=1,
            help="Share of agencies whose location is confirmed or documented. Where it is low, "
                 "treat the county's result with caution."),
        "missing": st.column_config.NumberColumn(
            "Not on the map", help="Agencies with no station counted under the current settings."),
    })
st.download_button("Download this table", table.to_csv(index=False).encode(),
                   "stationscope_counties.csv", "text/csv", icon=":material/download:")
