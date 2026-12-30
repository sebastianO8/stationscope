"""
The printable county brief: one web page in one file, black on white, for a
meeting packet or an email. No Streamlit in here.

The map is drawn again as SVG because the app's map is a canvas, which some
browsers print as a blank box. Nothing in the file is loaded from the internet.
"""

import html
import math
import re

import pandas as pd

LEGAL = re.compile(r",? (Inc|LLC)\.?(?=$| \()")  # "Inc." only makes the table rows taller
MAX_TOWNS, MAX_CONFIRM = 24, 10   # keeps the largest counties to two sheets of paper

# (source, what we use it for, date of the copy we use, link)
SOURCES = [
    ("NY Department of Health EMS agency registry", "Which agencies exist, their type and number of ambulances",
     "2026-07-06", "https://www.health.ny.gov/professionals/ems/pdf/agency_list_aalffrs.pdf"),
    ("Federal provider registry (NPPES)", "Street addresses for agencies the state lists by PO box",
     "2026-12-25", "https://npiregistry.cms.hhs.gov/"),
    ("USGS National Map", "Mapped ambulance stations in New York and five neighboring states",
     "2026-12-25", "https://carto.nationalmap.gov/arcgis/rest/services/structures/MapServer/50"),
    ("HIFLD fire and EMS stations", "Mapped station buildings, to check addresses against", "2025-01", ""),
    ("New York State geocoder", "Turning an address into a point on the map",
     "2026-12-25", "https://pubgis.health.ny.gov/arcgis/rest/services/NYS/GeocodeServer"),
    ("OpenStreetMap roads, from Geofabrik", "Drive times, worked out by the OSRM routing program",
     "2026-12-24", "https://download.geofabrik.de/north-america/us/new-york.html"),
    ("2020 Census population centers", "Where people live, by block group",
     "2020", "https://www.census.gov/geographies/reference-files/time-series/geo/centers-population.html"),
    ("NY State health facility data", "Which hospitals have an emergency department, and where",
     "2026-12-24", "https://health.data.ny.gov/d/vn5v-hh5r"),
]

LIMITS = [
    ("Real response times.", "This is driving time from a model. It leaves out answering the call and "
                             "getting a crew to the ambulance."),
    ("Staffing: a station is not a crew.", "A 2026 Lewis County study counted 13 ambulances at seven bases, "
                                           "with only two to three staffed around the clock."),
    ("Call volume and calls at the same time.", "The second-agency column only hints at what "
                                                "happens when the first ambulance is out."),
    ("Who is assigned where.", "The state assigns each ambulance service a territory. We do not have those "
                               "maps, so the nearest agency may not be the one that is sent."),
    ("Mutual aid.", "Agencies cover for each other by agreement. We do not know the agreements."),
    ("Traffic, weather and ferries.", "Every trip is a normal drive on a clear road. Ferries are "
                                       "not used, so a place reached only by boat shows as 60+ minutes."),
]

CSS = """
@page { size: letter; margin: 0.5in 0.55in; }
* { box-sizing: border-box; }
body { font: 10pt/1.42 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; color: #1b1f24;
       background: #fff; max-width: 7.4in; margin: 0 auto; padding: 14px;
       -webkit-print-color-adjust: exact; print-color-adjust: exact; }
h1 { font: 600 17.5pt/1.22 Georgia, "Times New Roman", serif; margin: 2px 0 6px; }
h2 { font: 600 12pt/1.3 Georgia, "Times New Roman", serif; margin: 10px 0 3px; break-after: avoid; }
p { margin: 0 0 6px; }
.small { font-size: 8.3pt; color: #4b525a; }
.care { border-left: 3px solid #a86200; padding-left: 9px; }
svg { width: 100%; height: auto; border: 1px solid #b9b5aa; display: block; margin: 6px 0 4px; }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 8pt; line-height: 1.22; }
th { text-align: left; vertical-align: bottom; border-bottom: 1.5px solid #1b1f24; padding: 3px 6px 3px 0; }
td { border-bottom: 1px solid #d8d5cc; padding: 2.5px 6px 2.5px 0; vertical-align: top; }
.n { text-align: right; font-variant-numeric: tabular-nums; }
th:first-child, td:first-child { white-space: nowrap; }
th.n { width: .55in; }
.fill { width: 1.05in; border-left: 1px solid #d8d5cc; padding-left: 6px; }
ul { margin: 0; padding: 0; list-style: none; columns: 2; column-gap: 22px; font-size: 8.3pt; line-height: 1.28; }
li { break-inside: avoid; margin-bottom: 4px; }
.box { display: inline-block; width: 9px; height: 9px; border: 1.2px solid #1b1f24; margin-right: 5px; }
tr { break-inside: avoid; }
@media print { body { padding: 0; max-width: none; } }
@media screen and (max-width: 600px) { ul { columns: 1; } table { min-width: 620px; } }
"""


def esc(text) -> str:
    return html.escape(str(text))


def share(part: float) -> str:
    return "" if part > .995 else f" ({part:.0%})"


def svg_map(shape: dict, places: pd.DataFrame, stations: pd.DataFrame) -> str:
    """County outline, places as dots (area = residents), stations as squares.

    places: lon, lat, population, town, beyond, no_backup.   stations: lon, lat, sure.
    """
    parts = shape["coordinates"] if shape["type"] == "MultiPolygon" else [shape["coordinates"]]
    rings = [ring for part in parts for ring in part]
    lons, lats = zip(*[p[:2] for ring in rings for p in ring])
    west, north = min(lons), max(lats)
    # A degree of longitude is shorter than a degree of latitude this far north.
    squeeze = math.cos(math.radians((north + min(lats)) / 2))
    wide, tall = (max(lons) - west) * squeeze, north - min(lats)
    scale = min(680 / wide, 300 / tall)
    pad_x, pad_y, height = (700 - wide * scale) / 2, 10, tall * scale + 20

    def xy(lon: float, lat: float) -> tuple[float, float]:
        return round(pad_x + (lon - west) * squeeze * scale, 1), round(pad_y + (north - lat) * scale, 1)

    out = [f'<svg viewBox="0 0 700 {height:.0f}" role="img" aria-label="Map of the county: '
           'places beyond the cutoff, places within it, and ambulance stations">']
    for ring in rings:
        points = " ".join("{},{}".format(*xy(*p[:2])) for p in ring)
        out.append(f'<polygon points="{points}" fill="#f6f5f0" stroke="#6b6759" stroke-width="1.3"/>')
    for p in places.sort_values(["beyond", "no_backup"]).itertuples():
        x, y = xy(p.lon, p.lat)
        # Dark, mid and white, so the three groups survive a black-and-white copier.
        look = 'fill="{}" stroke="{}" stroke-width=".8"'.format(
            *(("#a3231a", "#a3231a") if p.beyond else ("#f0b95a", "#8a5a00") if p.no_backup else ("#fff", "#8b929b")))
        out.append(f'<circle cx="{x}" cy="{y}" r="{min(max(p.population ** .5 / 9, 2), 7):.1f}" {look}/>')
    for s in stations.itertuples():
        x, y = xy(s.lon, s.lat)
        if 0 < x < 700 and 0 < y < height:
            look = 'fill="#16324f" stroke="#fff"' if s.sure else 'fill="#fff" stroke="#16324f" stroke-width="1.6"'
            out.append(f'<rect x="{x - 3.5:.1f}" y="{y - 3.5:.1f}" width="7" height="7" {look}/>')
    out += town_labels(places, xy)
    return "".join(out) + "</svg>"


def town_labels(places: pd.DataFrame, xy) -> list[str]:
    """Town names at the middle of their residents, skipping any that would overlap."""
    w = places.population
    t = pd.DataFrame({"town": places.town, "n": w, "far": w * places.beyond,
                      "x": places.lon * w, "y": places.lat * w}).groupby("town").sum()
    placed, out = [], []
    for name, r in t.sort_values(["far", "n"], ascending=False).iterrows():
        short = str(name).split(" (")[0]
        x, y = xy(r.x / r.n, r.y / r.n)
        half = len(short) * 2.9
        if all(abs(x - a) > half + b + 5 or abs(y - c) > 12 for a, b, c in placed):
            placed.append((x, half, y))
            out.append(f'<text x="{x}" y="{y - 7:.1f}" text-anchor="middle" font-size="10.5" '
                       'font-family="Helvetica, Arial, sans-serif" fill="#1b1f24" stroke="#fff" '
                       f'stroke-width="2.6" paint-order="stroke">{esc(short)}</text>')
    return out


def minutes(value: float) -> str:
    return "60+" if value >= 59.95 else f"{value:.0f}"


def page(*, county: str, headline: str, spread: str, care: str, settings: str, cutoff: int,
         svg: str, towns: pd.DataFrame, confirm: list[tuple[str, str]], made: str) -> str:
    """The whole brief as HTML text.

    towns: town, residents, beyond, single, avg_min, second_min, hospital_min,
           nearest, nearest_share.
    confirm: (agency, what we have) pairs for the county to check.
    """
    body = "".join(
        f'<tr><td>{esc(t.town.replace(" (town)", ""))}</td><td class="n">{t.residents:,}</td><td class="n">{t.beyond:,}</td>'
        f'<td class="n">{t.single:,}</td><td class="n">{minutes(t.avg_min)}</td><td class="n">{minutes(t.second_min)}</td>'
        f'<td class="n">{minutes(t.hospital_min)}</td><td>{esc(LEGAL.sub("", t.nearest))}{share(t.nearest_share)}</td>'
        '<td class="fill"></td></tr>' for t in towns.head(MAX_TOWNS).itertuples())
    rest = towns.iloc[MAX_TOWNS:]
    more_towns = (f'<p class="small">Not shown: {len(rest)} more towns, with {rest.beyond.sum():,} residents '
                  "beyond the cutoff between them. The table of towns (CSV) has every one.</p>") if len(rest) else ""
    checks = "".join(f'<li><span class="box"></span><b>{esc(name)}</b><br>{esc(have)}</li>'
                     for name, have in confirm[:MAX_CONFIRM])
    left = len(confirm) - MAX_CONFIRM
    more_checks = (f'<p class="small">And {left} more, in the table of stations (CSV).</p>') if left > 0 else ""
    confirm_html = (f"<ul>{checks}</ul>{more_checks}" if confirm else
                    "<p>Every ambulance agency here has a confirmed address. Please tell us if one has moved.</p>")
    limits = "".join(f"<li><b>{esc(a)}</b> {esc(b)}</li>" for a, b in LIMITS)
    dates = "; ".join(f"{name}, {when}" for name, _, when, _ in SOURCES)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(county)} County ambulance access brief</title><style>{CSS}</style></head><body>
<p class="small">StationScope · {esc(county)} County ambulance access brief · made {esc(made)}</p>
<h1>{esc(headline)}</h1>
<p>{esc(spread)}</p>
{f'<p class="care">{esc(care)}</p>' if care else ''}
{svg}
<p class="small">Dots are places where people live, sized by residents. Dark red: no ambulance within {cutoff} minutes.
Orange: only one agency within {cutoff} minutes. White: two or more. Dark squares: ambulance stations with a confirmed or
documented address, including some in the next county. White squares: stations whose location is only inferred.</p>
<p class="small">Settings: {esc(settings)}</p>
<h2>Town by town</h2>
<div class="scroll"><table><thead><tr><th>Town or city</th><th class="n">Residents</th><th class="n">Beyond {cutoff} min</th>
<th class="n">One agency only</th><th class="n">Minutes to nearest</th><th class="n">Minutes to 2nd agency</th>
<th class="n">Minutes to ER</th><th>Nearest by road, for all residents or the share shown</th>
<th class="fill">Assigned provider (county to fill in)</th></tr></thead>
<tbody>{body}</tbody></table></div>{more_towns}
<p class="small">One agency only: residents with exactly one ambulance agency within {cutoff} minutes.
Minutes are averages over residents; a place more than 60 minutes away counts as 60. ER: hospital emergency department, New York only. The nearest agency by road is not always the one assigned.</p>
<h2>Please confirm: where are these ambulances kept?</h2>
{confirm_html}
<h2>What this does not measure</h2>
<ul>{limits}</ul>
<h2>Data dates</h2>
<p class="small">{esc(dates)}. Road data © OpenStreetMap contributors.</p>
</body></html>"""
