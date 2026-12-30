# StationScope

[![tests](https://github.com/sebastianO8/stationscope/actions/workflows/ci.yml/badge.svg)](https://github.com/sebastianO8/stationscope/actions/workflows/ci.yml)

**[Open the website](https://sebastiano8.github.io/stationscope/)**

StationScope maps how far New Yorkers live from an ambulance station, how sure
we are of each station's location, and what would change the answer. It is built
for county EMS coordinators, whose counties now have to plan for exactly these
gaps under New York's General Municipal Law 122-b.

> **Finished on 29 December 2026.** This project is no longer updated. The data is
> a snapshot: the agency registry of 6 July 2026 and station locations gathered
> on 25 December 2026. Check locations before relying on them.

![Statewide map](docs/map.jpg)

## Summary of findings

- **Missing data can look like missing ambulances.** The first version reported
  310,062 to 546,536 people in "ambulance deserts". Finding the missing stations
  brought the comparable figure to 30,628.
- **Backup is the larger gap.** 229,816 residents have only one ambulance agency
  within a 25-minute modeled drive.
- **Public data cannot pin the number down.** Assuming 10% faster driving turns
  30,628 into 12,479. Nine public ambulance agencies are still not on the map,
  and nothing here shows whether a station has a crew.
- **Unfinished:** the blind location check (29 of 120), timing real drives to
  calibrate road speeds, and asking a county EMS coordinator whether this is
  useful. No coordinator has been asked, so the need for it is untested.

## What it finds

| Residents, at a 25-minute drive | All located stations | Confirmed and documented | Confirmed only |
|---|---|---|---|
| No ambulance station in reach | 30,628 | 53,498 | 141,254 |
| Only one ambulance agency in reach | 229,816 | 280,975 | 496,492 |

The second row matters as much as the first. If that one agency's ambulances are
all busy or unstaffed, the next agency is more than 25 minutes away.

These are modeled driving times from a station to the population center of each
census block group. They are not response times. The first number is sensitive:
move the cutoff to 20 minutes and it is 145,927; to 30 minutes and it is 7,924.

## The first version was wrong

The first version of this project reported 310,062 to 546,536 people in
"ambulance deserts". Most of that was missing data.

| What changed | Residents beyond 25 minutes |
|---|---|
| First version, as published | 310,062 |
| Same stations, new road data and router | 306,396 |
| Remove First Responder agencies that had been counted as ambulances | 366,061 |
| Find the stations that were missing | **30,628** |

The table counts all located stations at each step. Half of the state's ambulance
agencies register a PO box. The first version could not place about a third of
them, and showed the places they serve as uncovered. It also counted 64 squads
that treat patients but cannot transport them.
This version locates 915 of 924 public ambulance agencies (99%). Jefferson County
went from 41% "desert" to under 1% once the 10 agencies missing there, including
both of Watertown's, were on the map.

`scripts/compare_with_first_version.py` reproduces the table.

## How it works

1. For every station and every census block group, compute the drive time on real
   roads. That is one table: 2,229 rows (983 counted
   ambulance stations, plus first responders, stations in other states and
   locations nobody has reviewed) by 15,739 places.
2. For each place, take the smallest number.
3. If it is larger than the cutoff, the place is not covered. Add up the residents.

Everything else is arithmetic on the same table. Close a station and its row is
left out. Accept a proposed location and its row goes in. The whole model is
[`app/engine.py`](app/engine.py), and [`tests/test_engine.py`](tests/test_engine.py)
checks it against a four-town example small enough to work out by hand.

## The app

The website has the map, the county brief and the method page. It is plain files
on GitHub Pages with no server: the browser does the arithmetic. The Streamlit
version in `app/` also has the review and what-if pages; run it on your own
computer.

- **Map**: the statewide picture, with a cutoff slider and a choice of how much
  evidence a station needs before it counts.
- **County brief**: one county, town by town, with a printable version and a list
  of locations to confirm.
- **Review locations**: the weak locations, ordered by how many residents depend
  on them. Accept or reject one and every number updates. Decisions download as a
  file; the published data changes only after someone checks it.
- **What if**: an agency has no ambulance available, a first-responder squad gets
  one, or new posts are added where they reach the most people.
- **Method and data**: rules, limits, comparison with published research.

## How sure are the locations?

| Level | Meaning | Counted |
|---|---|---|
| Confirmed | A web page gives the address for the station and a program found it there, or an official address sits on a mapped station building that carries the agency's name | Yes |
| Documented | An official list gives the address; it could still be an office | Yes |
| Inferred | Matched by name to a mapped building, or found by research but not confirmed | Yes, unless switched off |
| Proposed | A mapped ambulance station nobody has tied to a current agency | No, waits for review |
| Out of state | Comes only under mutual aid | No, unless switched on |

**Blind check.** 120 stations were drawn at random and looked up again by separate
AI agents that could not see the first answer. The check stopped after 29
because the search allowance ran out. Of the 27 that could be compared, 26 were
within 1 km and all were within 5 km. Those are probably the easier ones to find,
so this is encouraging rather than an error rate, and two searches agreeing is not
the same as someone standing at the building.

## Limits

**Road speeds decide who is near the line.** Most back roads have no speed limit
in OpenStreetMap, so a router has to guess, and OSRM's guess is slow (about 15 mph
on small roads). If real driving is 10% faster than modeled, 30,628 becomes 12,479;
at 20% faster it is 7,924. Google Maps was faster on all four routes compared. But a
second open router, Valhalla, asked about the 138 places we put 20 minutes or more
away, puts at least 33,538 people beyond 25 minutes. Our model puts 33 of those
places beyond and Valhalla also 33, but only 23 are the same ones. So trust the size
of the total more than any single place close to the cutoff
(`scripts/check_second_router.py`).

The estimate can also be **too high** because 9 agencies are still not on the map,
and stations just across the state line are left out by default.

One minute matters: at 24 minutes the number is 39,909, and at 26 it is 20,949. One
part of Constantia (4,046 people, modeled at 25.2 minutes) is 13% of the headline.

Drive times end at the road nearest to each population center. Counting that last
stretch at 25 mph would make the number 36,315.

It can be **too low** because a station is not a crew. Lewis County's own [2026 study](https://lewiscountyny.gov/public_notices/lewis-county-shares-findings-of-countywide-ems-study/)
counted 13 ambulances at seven bases, "only two to three of which are staffed
around the clock". An address may also be an office rather than a garage, and New
York assigns each agency a territory that this model does not know.

Traffic, weather, staffing and call volume are not modeled.

For comparison, the Maine Rural Health Research Center's 2023 report gives New
York 64,069 people in ambulance deserts, from 980 stations, using 2021-22
addresses and different routing. That falls between this project's second
and third columns. It is a reasonable neighbor, not a validation.

## Data

| Source | Used for | Date |
|---|---|---|
| [NY Department of Health EMS agency registry](https://www.health.ny.gov/professionals/ems/counties/) | Which agencies exist, service type, ambulances | 2026-07-06 |
| [NPPES federal provider registry](https://npiregistry.cms.hhs.gov/) | Practice addresses | 2026-12-25 |
| Agency, county and town web pages (links in `stations.csv`) | Station addresses | 2026-12-25 |
| [USGS National Map](https://www.usgs.gov/programs/national-geospatial-program/national-map), HIFLD, [OpenStreetMap](https://www.openstreetmap.org/copyright) | Mapped station buildings | 2026-12-25, 2025-01, 2026-12-24 |
| OpenStreetMap roads, six states, via [Geofabrik](https://download.geofabrik.de/) and [OSRM](https://project-osrm.org/) | Drive times, background map | 2026-12-24 |
| [2020 Census population centers](https://www.census.gov/geographies/reference-files/time-series/geo/centers-population.html) | Where people live | 2020 |
| New York State health facility data | Emergency departments | 2026-12-24 |

Road and place data © OpenStreetMap contributors, available under the
[Open Database License](https://opendatacommons.org/licenses/odbl/).

## How AI was used

I directed AI agents (Claude) to do most of the coding and the web research. A
program then reopened every link they cited and looked for the address on the page:
of 403 citations, 253 were confirmed, 127 could not be read automatically and 23
did not show the address. An address that rests only on an unconfirmed page is
marked "Inferred" and can be switched off. Other agents were then told to prove the
result wrong. They found a point in the wrong town, one ambulance counted as three
agencies, and the road-speed problem above; the fixes are in
[`data/raw/corrections_2026-12-25.csv`](data/raw/corrections_2026-12-25.csv), each
with its source. The decisions, and the reasons for them, are in
[CLAUDE.md](CLAUDE.md).

## Run it

The website, from the files in [`web/`](web/) (rebuild its data with
`python scripts/build_web.py`):

```bash
python -m http.server -d web
```

Publish it with `git subtree push --prefix web origin gh-pages`.

The Streamlit version:

```bash
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

The app needs no accounts, keys or network. To run the tests:

```bash
pip install -r requirements-dev.txt
pytest
```

Rebuilding the drive times needs a local routing server; see
[`scripts/setup_osrm.sh`](scripts/setup_osrm.sh).
