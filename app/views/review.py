"""Review page: a person confirms or rejects station locations with weak evidence.

There is no database. Decisions live in this browser session, leave as a CSV
file, and can be loaded back from one.
"""

import io
from datetime import datetime

import numpy as np
import pandas as pd
import streamlit as st

import ui
from engine import DECISION_FIELDS, DECISIONS, LEVELS

ANSWERS = {"accept": "Yes, accept this location", "reject": "No, reject it", "unsure": "Can't tell"}
PAST = {"accept": "Accepted", "reject": "Rejected", "unsure": "Can't tell"}
REASONS = ["Office or mailing address only", "Ambulances are not kept here",
           "Does not answer public 911 calls", "Belongs to a different agency", "Closed"]


def at_stake(queue: np.ndarray, rows: np.ndarray, cutoff: int) -> np.ndarray:
    """Residents whose result depends on each station in the queue: those only it
    reaches if it counts now, those nobody reaches yet if it does not."""
    m = ui.model()
    reached_by = (m.seconds[rows] <= cutoff * 60).sum(axis=0)
    inside = m.seconds[queue] <= cutoff * 60
    lost = inside[:, reached_by == 1] @ m.population[reached_by == 1]
    gained = inside[:, reached_by == 0] @ m.population[reached_by == 0]
    return np.where(np.isin(queue, rows), lost, gained)


def read_decisions(raw: bytes, known: set[str]) -> tuple[dict[str, dict], str]:
    """Check an uploaded file. Returns the usable decisions and a message."""
    try:
        table = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False,
                            index_col=False)  # so an extra comma cannot shift the columns
    except ValueError:  # covers empty files, broken rows and files that are not text
        return {}, "That file could not be read as a CSV. Nothing was loaded."
    missing = [c for c in DECISION_FIELDS if c not in table.columns]
    if missing:
        return {}, f"That file has no column named {', '.join(missing)}. Nothing was loaded."

    good, unknown, invalid = {}, 0, 0
    for record in table[DECISION_FIELDS].to_dict("records"):
        if record["station_id"] not in known:
            unknown += 1
        elif record["decision"] not in DECISIONS or (record["decision"] == "reject"
                                                     and not record["reason"].strip()):
            invalid += 1
        else:
            good[record["station_id"]] = record
    message = f"Loaded {len(good)} decision{'s' if len(good) != 1 else ''}."
    if unknown:
        message += f" Ignored {unknown} with a station id that is not in the current data."
    if invalid:
        message += f" Ignored {invalid} with an unknown decision, or a rejection without a reason."
    return good, message


# --- Buttons ----------------------------------------------------------------------
def load_file(known: set[str]) -> None:
    file = st.session_state.review_file
    if file is not None:
        good, st.session_state.review_message = read_decisions(file.getvalue(), known)
        ui.decisions().update(good)


def undo(station_id: str) -> None:
    ui.decisions().pop(station_id, None)


@st.fragment  # choosing an answer redraws only this box, not the map
def decide(station: pd.Series, before: int) -> None:
    sid = station.station_id
    answer = st.radio("Are ambulances kept at this location?", list(ANSWERS), index=None,
                      format_func=ANSWERS.get, key=f"answer_{sid}")
    reason = ""
    if answer == "reject":
        reason = st.selectbox("Why not? (required)", REASONS, index=None,
                              placeholder="Choose a reason", key=f"reason_{sid}")
    initials = st.text_input("Your initials (optional)", max_chars=10, key="initials")
    ready = answer is not None and reason is not None
    if st.button("Save and go to the next one", type="primary", disabled=not ready):
        ui.decisions()[sid] = dict(zip(DECISION_FIELDS, [
            sid, station["name"], station.address, answer, reason, initials.strip(),
            datetime.now().isoformat(timespec="seconds")]))
        after = ui.model().people_beyond(ui.current()[1], ui.cutoff())
        change = ("The estimate did not change." if after == before else
                  f"That moved the estimate from {ui.num(before)} to {ui.num(after)} residents.")
        st.session_state.review_message = f"{PAST[answer]}: {station['name'].rstrip('.')}. {change}"
        st.rerun()


# --- Sections ---------------------------------------------------------------------
def show_item(station: pd.Series, rows: np.ndarray, answer) -> None:
    m, cut, sid = ui.model(), ui.cutoff(), station.station_id
    registry_address, remark, question = "No registered agency matches this station", "", ""
    if station.agency_code:  # blank when the station is only known from a map
        agency = m.agencies[m.agencies.agency_code == station.agency_code].iloc[0]
        registry_address = f"{agency.registry_street}, {agency.city}"
        remark, question = agency.note, agency.question
    accepted, rejected = ui.current(added=[sid])[1], ui.current(closed=[sid])[1]
    now, yes, no = (m.people_beyond(a, cut) for a in (answer, accepted, rejected))

    def effect(then: int) -> str:
        if then == now:
            return "no change"
        return f"{ui.num(abs(then - now))} {'more' if then > now else 'fewer'} residents beyond"

    st.markdown(f"<h2>{ui.esc(station['name'])}</h2>", unsafe_allow_html=True)
    left, right = st.columns([0.55, 0.45], gap="large")
    with left:
        ui.facts([
            ("Location to check", station.address),
            ("Agency's address in the state registry", registry_address),
            ("County", station.county),
            ("Evidence", LEVELS.get(station.evidence, "Proposed, not counted")),
        ])
        if question:
            st.write(f"**Question to settle:** {question}")
        st.write(f"**What we have:** {station.basis}")
        if remark:
            ui.note(f"Research note: {ui.esc(remark)}")
        lat, lon = station.latitude, station.longitude
        with st.container(horizontal=True):
            if station.source_url and "openstreetmap.org" not in station.source_url:
                st.link_button("Source", station.source_url, icon=":material/link:")
            st.link_button("OpenStreetMap", icon=":material/map:",
                           url=f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=18/{lat}/{lon}")
            st.link_button("Satellite view", icon=":material/satellite_alt:",
                           url="https://www.google.com/maps/@?api=1&map_action=map"
                               f"&center={lat},{lon}&zoom=20&basemap=satellite",
                           help="Google Maps, centered on the location. Look for ambulance bays.")
    with right:
        st.markdown("### What your answer would change")
        if yes == no:
            st.write("No residents are affected at this cutoff. Either answer still improves the map.")
        else:
            ui.facts([("If you accept", effect(yes)), ("If you reject", effect(no))])
        decide(station, now)
    ui.legend("beyond", "covered", "station", "inferred", "proposed")
    st.caption("Green dots are the places whose result depends on this location.")
    ui.draw_map(answer, rows, county=station.county, focus=[sid], height=520,
                changed=accepted.beyond(cut) != rejected.beyond(cut), key="review_map")


def show_decisions(now: int, known: set[str]) -> None:
    made = ui.decisions()
    st.markdown("## Your decisions")
    if made:
        start = ui.model().people_beyond(ui.current(use_decisions=False)[1], ui.cutoff())
        st.write(f"Your review moved the estimate from {ui.num(start)} to {ui.num(now)} residents."
                 if start != now else "Your review has not changed the estimate so far.")
    ui.note("Decisions last only until you close or reload this page, so download them as a file. "
            "The published numbers do not change until you send that file back and it is checked.")
    if made:
        with st.container(height=340 if len(made) > 5 else "content", border=False):
            for sid, d in reversed(made.items()):
                text, button = st.columns([0.85, 0.15], vertical_alignment="center")
                why = f" ({d['reason']})" if d["reason"] else ""
                text.text(f"{PAST[d['decision']]}: {d['agency']}, {d['address']}{why}")
                button.button("Undo", key=f"undo_{sid}", on_click=undo, args=(sid,))
        with st.container(horizontal=True):
            st.download_button(
                "Download decisions (CSV)", pd.DataFrame(made.values(), columns=DECISION_FIELDS)
                .to_csv(index=False).encode(), "stationscope_decisions.csv", "text/csv",
                icon=":material/download:", type="primary")
            with st.popover("Clear all"):
                st.write(f"This removes all {len(made)} of your decisions from this session.")
                st.button("Clear them", on_click=made.clear)
    st.file_uploader("Resume from a decisions file", type="csv", key="review_file",
                     max_upload_size=1, on_change=load_file, args=(known,),
                     help="A decision in the file replaces your decision for the same location.")


def show_unplaced(agencies: pd.DataFrame) -> None:
    st.markdown("## Agencies with no location at all")
    if agencies.empty:
        st.write("None here: every public ambulance agency has at least a possible location.")
        return
    st.write("These run ambulances, but we found no address to trust. The map leaves them out, "
             "so the real number of residents beyond the cutoff could be lower.")
    items = "".join(f"<li><b>{ui.esc(a.agency_name)}</b>, {ui.esc(a.county)} County. Registry address: "
                    f"{ui.esc(a.registry_street)}, {ui.esc(a.city)}. {ui.esc(a.note)}</li>"
                    for a in agencies.itertuples())
    st.markdown(f"<ul>{items}</ul>", unsafe_allow_html=True)


def page() -> None:
    m, cut = ui.model(), ui.cutoff()
    rows, answer = ui.current()

    st.markdown("# Review locations")
    ui.lede("Some stations rest on weak evidence, or have a question only a local can settle. Check one, "
            "decide, and see what it does to the estimate. The ones that affect the most residents come first.")
    if "review_message" in st.session_state:
        st.success(st.session_state.pop("review_message"))

    pick, option = st.columns([0.4, 0.6], gap="large", vertical_alignment="bottom")
    county = pick.selectbox("County", ["All counties", *sorted(m.places.county.unique())],
                            key="review_county")
    dispute = option.toggle("Also list the locations we are surer of, to dispute one",
                            key="review_dispute")

    can_review = m.stations[(m.stations.role == "transport") & m.stations.evidence.isin(list("ABCP"))]
    here = can_review if county == "All counties" else can_review[can_review.county == county]
    # Weak locations, plus well-documented ones where a person raised a doubt.
    asked = m.agencies.agency_code[(m.agencies.question != "") & (m.agencies.counts == "yes")]
    weak = here[here.evidence.isin(["C", "P"]) | here.agency_code.isin(asked)]
    done = int(weak.station_id.isin(ui.decisions()).sum())
    if len(weak):
        st.progress(done / len(weak), text=f"{done} of {len(weak)} open locations reviewed")

    todo = here if dispute else weak
    todo = todo[~todo.station_id.isin(ui.decisions())]
    if todo.empty:
        ui.note(f"Nothing left to review in {ui.esc(county)}. Pick another county, or turn on "
                "the switch above to dispute a location we are surer of.")
    else:
        todo = todo.assign(stake=at_stake(todo.index.to_numpy(), rows, cut),
                           counts_now=np.isin(todo.index, rows))
        todo = todo.sort_values(["stake", "name"], ascending=[False, True]).set_index(
            "station_id", drop=False)
        sid = st.selectbox(
            f"Location to review ({len(todo)} left)", todo.station_id.tolist(), key="review_item",
            format_func=lambda i: f"{todo.name[i]} ({todo.county[i]}): " + (
                "no residents affected at this cutoff" if not todo.stake[i] else
                f"{ui.num(todo.stake[i])} residents " + ("depend on it" if todo.counts_now[i] else
                                                         "would gain an ambulance in reach")))
        show_item(todo.loc[sid], rows, answer)

    show_decisions(m.people_beyond(answer, cut), set(can_review.station_id))
    unplaced = m.agencies[(m.agencies.counts == "yes") & (m.agencies.best_evidence == "")]
    show_unplaced(unplaced if county == "All counties" else unplaced[unplaced.county == county])


if __name__ == "__main__":  # true inside Streamlit; lets tests import the functions above
    page()
