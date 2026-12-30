"""Shared look, map and wording for every StationScope page."""

import html
import json
import math
from urllib.parse import quote

import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st
from pydeck.bindings.json_tools import default_serialize

from engine import DEFAULT_CUTOFF, LEVELS, PROCESSED, Answer, Model

# --- Colours (the dark theme; .streamlit/config.toml mirrors PAGE and SURFACE) ---
PAGE, SURFACE, LINE = "#0a0e1a", "#111729", "#28324c"
TEXT, MUTED = "#eef2f8", "#a9b4c8"
EMBER = "#ff7d4d"     # no ambulance within the cutoff
AMBER = "#e8b93e"     # only one agency within the cutoff
COVERED = "#46598a"   # two or more agencies within the cutoff
STATION = "#a9d4ff"   # ambulance station
GREEN = "#5ddba8"     # better off after a review or a what-if
ROSE = "#ff7eb6"      # worse off after a what-if


def rgb(hex_colour: str, alpha: int = 255) -> list[int]:
    return [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)] + [alpha]


CSS = f"""
<style>
.block-container {{ max-width: 1320px; padding-top: 4.2rem; padding-bottom: 4rem; }}
h1 {{ font-size: clamp(1.7rem, 3.4vw, 2.75rem) !important; line-height: 1.14 !important;
      letter-spacing: -0.012em; text-wrap: balance; padding-top: 0 !important; }}
h2 {{ font-size: 1.45rem !important; padding-top: 1.6rem !important; }}
h3 {{ font-size: 1.1rem !important; }}
p, li {{ font-size: 1.02rem; line-height: 1.6; }}
.ss-lede {{ color: {MUTED}; font-size: 1.08rem; max-width: 62ch; margin: 0 0 .9rem; }}
[data-testid="stDeckGlJsonChart"] {{ background: {PAGE}; }}
.ss-hot {{ color: {EMBER}; }}
.ss-warm {{ color: {AMBER}; }}
.ss-good {{ color: {GREEN}; }}
.ss-bad {{ color: {ROSE}; }}
.ss-key {{ display: flex; flex-wrap: wrap; gap: .35rem 1.3rem; color: {MUTED};
           font-size: .92rem; margin: .1rem 0 .6rem; }}
.ss-key span {{ display: inline-flex; align-items: center; gap: .45rem; }}
.ss-dot {{ width: 11px; height: 11px; border-radius: 50%; display: inline-block; }}
.ss-ring {{ width: 11px; height: 11px; border-radius: 50%; border: 2px solid; display: inline-block; }}
.ss-facts {{ border-top: 1px solid {LINE}; margin: .4rem 0 1rem; }}
.ss-facts div {{ display: flex; justify-content: space-between; gap: 1rem;
                 border-bottom: 1px solid {LINE}; padding: .5rem 0; }}
.ss-facts b {{ font-variant-numeric: tabular-nums; text-align: right; }}
.ss-facts span {{ color: {MUTED}; }}
.ss-note {{ border-left: 3px solid {AMBER}; padding: .15rem 0 .15rem .9rem; color: {TEXT};
            max-width: 72ch; margin: .6rem 0 1rem; }}
[data-testid="stDeckGlJsonChart"] {{ background: {SURFACE}; border: 1px solid {LINE};
                                     border-radius: 6px; overflow: hidden; }}
:focus-visible {{ outline: 2px solid {STATION} !important; outline-offset: 2px; }}
</style>
"""


# --- Data and the choices every page shares ---------------------------------------
@st.cache_resource(show_spinner="Loading drive times…")
def model() -> Model:
    return Model()


@st.cache_data
def basemap() -> dict:
    return json.loads((PROCESSED / "basemap.json").read_text())


def county_shapes() -> dict:
    return basemap()["counties"]


LOCATION_CHOICES = {
    "All located stations": ("A", "B", "C"),
    "Confirmed and documented": ("A", "B"),
    "Confirmed only": ("A",),
}


def assumptions() -> None:
    """The sidebar. Every number on every page depends on these three choices."""
    with st.sidebar:
        st.markdown("### Assumptions")
        st.caption("Every number and map in the app follows these settings.")
        st.slider("Drive-time cutoff (minutes)", 10, 45, DEFAULT_CUTOFF, key="cutoff",
                  help="25 minutes is the cutoff used in national ambulance-desert research. "
                       "It covers driving only, not the time to answer the call or get a crew.")
        st.radio("Which station locations to trust", list(LOCATION_CHOICES), key="trust",
                 help="Confirmed: an official page or a mapped station building backs the address. "
                      "Documented: on an official list, but it could be an office. "
                      "Located also includes weaker matches.")
        st.toggle("Count ambulances from neighboring states", key="neighbours",
                  help="They come only under mutual-aid agreements, so this is off by default.")
        if decisions():
            st.markdown(f"**Your review:** {len(decisions())} decision"
                        f"{'s' if len(decisions()) != 1 else ''} applied on every page.")


def decisions() -> dict[str, dict]:
    """This visitor's review decisions: station id -> decision record."""
    return st.session_state.setdefault("decisions", {})


def cutoff() -> int:
    return st.session_state.get("cutoff", DEFAULT_CUTOFF)


def current(use_decisions: bool = True, trust: str | None = None, **changes) -> tuple:
    """(rows, answer) for the sidebar settings plus any `closed=` / `added=` change."""
    rows = model().counted(
        levels=LOCATION_CHOICES[trust or st.session_state.get("trust", "All located stations")],
        neighbours=st.session_state.get("neighbours", False),
        decisions={k: v["decision"] for k, v in decisions().items()} if use_decisions else None,
        **changes)
    return rows, model().nearest(rows)


@st.cache_data(max_entries=40, show_spinner=False)
def _second(rows: tuple):
    return model().second_nearest(list(rows))


def second_agency(rows):
    """Seconds to the closest station of a second, different agency, per place."""
    return _second(tuple(int(r) for r in rows))


def on_phone() -> bool:
    return "Mobi" in (st.context.headers.get("User-Agent") or "")


# --- Words and small blocks -------------------------------------------------------
def esc(text) -> str:
    return html.escape(str(text))


def num(n: float) -> str:
    return f"{n:,.0f}"


def about(n: float) -> str:
    """Three significant figures: a modeled count is not good to the last person."""
    return num(round(n, 2 - len(str(int(n))) + 1)) if n >= 1000 else num(n)


def minutes(sec: float) -> str:
    return "over 60 min" if sec >= 65535 else f"{sec / 60:.0f} min"


def lede(text: str) -> None:
    st.markdown(f'<p class="ss-lede">{text}</p>', unsafe_allow_html=True)


def note(text: str) -> None:
    st.markdown(f'<div class="ss-note">{text}</div>', unsafe_allow_html=True)


def facts(rows: list[tuple[str, str]]) -> None:
    body = "".join(f"<div><span>{esc(k)}</span><b>{esc(v)}</b></div>" for k, v in rows)
    st.markdown(f'<div class="ss-facts">{body}</div>', unsafe_allow_html=True)


def legend(*items: str) -> None:
    """items: any of the names in `parts` below."""
    dot = '<i class="ss-dot" style="background:{}"></i>'
    ring = '<i class="ss-ring" style="border-color:{}"></i>'
    parts = {
        "beyond": [(dot.format(EMBER), f"No ambulance within {cutoff()} min")],
        "covered": [(dot.format(AMBER), "Only one agency in reach"),
                    (dot.format(COVERED), "Two or more")],
        "station": [(dot.format(STATION), "Ambulance station")],
        "inferred": [(ring.format(STATION), "Station, location inferred")],
        "better": [(dot.format(GREEN), "Newly in reach")],
        "worse": [(dot.format(ROSE), "Newly out of reach")],
        "proposed": [(ring.format(GREEN), "Location being considered")],
    }
    body = "".join(f"<span>{mark}{text}</span>" for i in items for mark, text in parts[i])
    st.markdown(f'<div class="ss-key">{body}<span>Dot size = residents</span></div>',
                unsafe_allow_html=True)


# --- The map ----------------------------------------------------------------------
def state_view() -> dict:
    return dict(latitude=42.86, longitude=-75.85, zoom=4.7 if on_phone() else 6.08)


def spaced_out(labels: list[dict], gap: float) -> list[dict]:
    """Drop any label too close to a bigger place's label (they arrive biggest first)."""
    kept: list[dict] = []
    for q in labels:
        if all(abs(q["lon"] - k["lon"]) > gap or abs(q["lat"] - k["lat"]) > gap * 0.3 for k in kept):
            kept.append(q)
    return kept


def county_view(county: str) -> dict:
    p = model().places
    p = p[p.county == county]
    span = max((p.latitude.max() - p.latitude.min()) * 1.35,
               p.longitude.max() - p.longitude.min(), 0.12)
    zoom = 8.75 - math.log2(max(span, 0.12)) - (1.0 if on_phone() else 0)
    return dict(latitude=(p.latitude.max() + p.latitude.min()) / 2,
                longitude=(p.longitude.max() + p.longitude.min()) / 2, zoom=zoom)


# An empty background. Without it Streamlit loads a commercial map underneath ours.
BLANK_STYLE = "data:application/json," + quote(json.dumps({
    "version": 8, "sources": {}, "layers": [
        {"id": "sea", "type": "background", "paint": {"background-color": PAGE}}]}))


class Deck(pdk.Deck):
    def to_json(self) -> str:  # pydeck's own version indents the text, which is many times slower
        return json.dumps(self, default=default_serialize)


def draw_map(answer: Answer, rows, *, county: str | None = None, changed=None,
             focus: list[str] = (), closed: list[str] = (), worse: bool = False,
             height: int = 640, key: str = "map") -> None:
    """Every populated place as a dot, over roads and county lines.

    changed: optional True/False per place moved by a scenario: green, or rose if `worse`.
    focus / closed: station ids to ring in green / in orange with an empty middle.
    """
    m, base, near = model(), basemap(), county is not None
    beyond = answer.beyond(cutoff())
    single = ~beyond & (second_agency(rows) > cutoff() * 60)
    changed = np.zeros(len(beyond), bool) if changed is None else np.asarray(changed)

    # Send the browser only what this view can show.
    p = m.places
    if near:
        home = p[p.county == county]
        west, east = home.longitude.min() - .35, home.longitude.max() + .35
        south, north = home.latitude.min() - .25, home.latitude.max() + .25
    else:
        west, east, south, north = -80.5, -71.0, 40.0, 45.6

    def in_view(lon, lat):
        return (lon > west) & (lon < east) & (lat > south) & (lat < north)

    dots = pd.DataFrame({
        "lon": p.longitude.round(4), "lat": p.latitude.round(4),
        "r": ((p.population ** 0.5).clip(8, 70) * (9 if near else 26)).astype(int),
        "sec": answer.seconds, "town": p.town, "county": p.county, "pop": p.population,
    })
    shown = in_view(p.longitude, p.latitude).to_numpy()

    def places(which, colour: str, alpha: int, smallest: float, hover: bool = True) -> pdk.Layer:
        d = dots[which & shown]
        data = d[["lon", "lat", "r"]]
        if hover:
            data = data.assign(tip=[
                f"<b>{esc(t)}</b>, {esc(c)} County<br>{n:,} residents<br>Nearest ambulance: {minutes(x)}"
                for t, c, n, x in zip(d.town, d.county, d["pop"], d.sec)])
        return pdk.Layer("ScatterplotLayer", data, get_position=["lon", "lat"], get_radius="r",
                         pickable=hover,
                         get_fill_color=rgb(colour, alpha), radius_min_pixels=smallest,
                         radius_max_pixels=22 if near else 10)

    # Stations, drawn hollow when the location is not confirmed.
    s = m.stations
    special = s.station_id.isin([*focus, *closed])
    s = s[(special | s.index.isin(rows)) & in_view(s.longitude, s.latitude)]
    names = {**LEVELS, "P": "Proposed", "X": "Out of state"}
    pins = pd.DataFrame([{
        "lon": r.longitude, "lat": r.latitude,
        "tip": f"<b>{esc(r.name_)}</b><br>{esc(r.address)}<br>{names[r.evidence]}: {esc(r.basis)}",
        "fill": rgb(STATION) if r.evidence in "AB" and r.station_id not in closed else rgb(PAGE, 220),
        "line": rgb(EMBER) if r.station_id in closed else rgb(GREEN) if r.station_id in focus
        else rgb(PAGE) if r.evidence in "AB" else rgb(STATION),
        "size": 9 if r.station_id in focus or r.station_id in closed else 5 if near else 1.5,
    } for r in s.rename(columns={"name": "name_"}).itertuples()])

    style = {1: ("#3b4a70", 1.6), 2: ("#2a3656", 1.1), 3: ("#1e2843", .7)}
    roads = [{"path": path, "c": rgb(style[c][0]), "w": style[c][1]} for c, path in base["roads"]
             if (near or c < 3) and any(in_view(x, y) for x, y in path[::4])]
    kinds = ("city", "town", "village") if near else ("city",)
    labels = spaced_out([{"t": n, "lon": x, "lat": y} for n, kind, _, x, y in base["labels"]
                         if kind in kinds and in_view(x, y)],
                        (east - west) / 9 if near else 1.5 if on_phone() else 0.75)
    shapes = base["counties"]["features"]
    if near:
        shapes = [f for f in shapes if f["properties"]["county"] in set(p.county[shown])]

    layers = [
        pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": shapes},
                  stroked=True, filled=True, get_fill_color=rgb("#141c31"),
                  get_line_color=rgb("#33405f"), line_width_min_pixels=1),
        pdk.Layer("PathLayer", roads, get_path="path", get_color="c", get_width="w",
                  width_units="'pixels'"),
        # Statewide, the 15,000 covered dots go without hover text: it triples the page size.
        places(~beyond & ~single & ~changed, COVERED, 130, 1, hover=near),
        pdk.Layer("ScatterplotLayer", pins, get_position=["lon", "lat"], get_radius="size",
                  radius_units="'pixels'", get_fill_color="fill", get_line_color="line",
                  stroked=True, line_width_min_pixels=2 if near else .7, pickable=True),
        # Places with a problem go on top, and never shrink out of sight.
        places(single & ~changed, AMBER, 190, 2.4),
        places(beyond & ~changed, EMBER, 235, 2.4),
        places(changed, ROSE if worse else GREEN, 235, 2.4),
        # The stations a page is asking about, ringed so they can be found at any zoom.
        pdk.Layer("ScatterplotLayer", pins[pins["size"] == 9] if len(pins) else pins,
                  get_position=["lon", "lat"], get_radius="size", radius_units="'pixels'",
                  get_fill_color="fill", get_line_color="line", stroked=True,
                  line_width_min_pixels=3, pickable=True),
        pdk.Layer("TextLayer", labels, get_position=["lon", "lat"], get_text="t",
                  get_size=12 if near else 13, get_color=rgb("#dfe6f3", 225),
                  get_pixel_offset=[0, -13], font_family="'Source Sans Pro, sans-serif'",
                  outline_width=3, outline_color=rgb(PAGE), font_settings={"sdf": True}),
    ]
    if near:
        edge = [f for f in shapes if f["properties"]["county"] == county]
        layers.insert(1, pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": edge},
                                   stroked=True, filled=False, get_line_color=rgb("#c9d6ee"),
                                   line_width_min_pixels=2))
    view = county_view(county) if near else state_view()
    if not near and height < 600:
        view["zoom"] -= 0.32  # keep the whole state in a shorter frame
    if near and special.any():  # a small county-edge station would otherwise fall off the map
        at = m.stations[special]
        view.update(latitude=at.latitude.mean(), longitude=at.longitude.mean())
    st.pydeck_chart(Deck(
        layers=layers, map_provider="carto", map_style=BLANK_STYLE,
        initial_view_state=pdk.ViewState(**view),
        tooltip={"html": "{tip}", "style": {
            "backgroundColor": SURFACE, "color": TEXT, "border": f"1px solid {LINE}",
            "borderRadius": "4px", "fontSize": "13px", "maxWidth": "300px"}},
    ), height=min(height, 430) if on_phone() else height, key=key)
    st.caption("Roads and place names © OpenStreetMap contributors. Drive times are modeled, "
               "not response times.")
