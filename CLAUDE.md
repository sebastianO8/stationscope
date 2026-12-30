# StationScope

StationScope shows how many New Yorkers live beyond a chosen drive time from an
ambulance station, how sure we are of each station's location, and what would
change the answer. It covers all 62 counties.

**Who it is for:** a county EMS coordinator checking the gaps in their county's
EMS plan (required by General Municipal Law 122-b). Everything else is secondary.

## The one idea

One table, `data/processed/drive_times.npz`: a row per station, a column per
place (census block group), holding the drive time in seconds. Every feature is
arithmetic on it: take the smallest value in each column, compare it to the
cutoff, add up the residents. Closing a station leaves its row out. Accepting a
location puts its row in. If a feature can't be explained that way, question it.

## Objects

- **Agency**: one certificate in the state registry, keyed by its state agency
  code. Never key by name: 15 names repeat within a county.
- **Operator**: who actually runs it. Some services hold several certificates;
  "only one agency in reach" and "what if" group by operator.
- **Station**: a place an agency operates from. An agency can have none or many.
- **Evidence**: how we know. A Confirmed, B Documented, C Inferred, P Proposed
  (never counted), X out of state (off by default). Rules are at the top of
  `scripts/build_stations.py`.
- **Place**: a populated 2020 Census block group.
- **Review decision**: a person's accept / reject / can't tell on one station.

## Structure

```
app/engine.py         the calculations, no web code
app/ui.py             colours, the map, the shared sidebar
app/views/            one file per page
app/brief.py          the printable county brief
web/                  the published website: a JavaScript port, no server
scripts/              data prep, raw -> processed, each re-runnable
data/raw/             sources as retrieved, dated in the file name
data/processed/       what the app reads
data/audit/           checks: blind re-lookup, second router, first version
```

Build order: `fetch_*.py`, `build_registry.py`, `match_nppes_agencies.py`,
`setup_osrm.sh`, `extract_osm_stations.py`, `check_research_links.py`,
`build_stations.py`, `build_drive_times.py`, `build_basemap.py`. Then the checks:
`compare_with_first_version.py`, `score_location_audit.py`,
`check_second_router.py`. After any change to stations, rerun from
`build_stations.py` and update the numbers in README.md.

## Rules

- No backend server and no database. Review decisions live in the visitor's
  session and leave as a CSV. The published numbers change only when a returned
  file has been checked and committed.
- Cite the source and date of every raw dataset.
- Never type a location into a processed file by hand. A hand correction is a row
  in `data/raw/corrections_*.csv` with a reason and a source.
- Every number on screen states its settings. Never write "upper bound",
  "validated", "true number", or that an agency "fails" or "should close".
- Say "modeled drive time", never "response time".
- Do not publish coordinates from the state Health Department's map layer of
  first responders: its terms say secondary release needs authorization.
- The Maine chartbook is marked "do not reproduce without permission": cite its
  figures, never copy its map.

## Decisions

- [2026-12-29] The public version is a plain website (`web/`, GitHub Pages,
  branch `gh-pages`), because free Streamlit hosting puts apps to sleep. It
  keeps the map, county brief and method pages. `web/engine.js` matched
  `app/engine.py` on every setting and town when published.
- [2026-12-29] The project is finished. The corrected version was published with
  a findings summary; no further updates are planned. Reasons: no user has been
  shown to need it, and the data cannot pin the headline number down.
- [2026-12-13] Dark theme on screen. The county brief is light because it is
  made to be printed.
- [2026-12-25] Replaced the "strict" and "full" scenarios with evidence levels.
  Two pipeline settings had been presented as if they were a range of truth.
- [2026-12-25] Dropped the county density maps (agencies per resident and per
  square mile). They ranked counties by how many agencies happen to exist.
- [2026-12-25] No commercial map tiles, so there is no key to leak or expire.
  Roads and town names come from OpenStreetMap and ship with the app.

## Limitations / things we've learned

This section is a running log of gotchas, data quirks, and constraints
discovered while building StationScope. Add to it as they come up — future
work (including expanding to more counties) should check here first.

<!-- Add entries below as they're discovered, e.g.:
- [2026-XX-XX] County X's EMS station list double-counts stations that serve
  multiple districts — dedupe by station ID, not by name.
-->

- [2026-08-03] The standalone HIFLD "Emergency Medical Service (EMS) Stations"
  layer (the EMS-only dataset data.gov cites) is no longer hosted anywhere we
  could find — the HIFLD ArcGIS Online portal was decommissioned around
  2025-08-25. The dataset actually available (via the Source Cooperative
  archive at source.coop/seerai/hifld) is "Fire and Emergency Medical Service
  (EMS) Stations," a *combined* USGS National Structures layer that does not
  distinguish EMS/ambulance stations from fire stations. We use it only as a
  coordinate source for map display, joined against the NY DOH registry below
  — never as a station count or category source.

- [2026-08-03] NY's authoritative EMS station *count* comes from the NY DOH
  Bureau of EMS agency registry (two statewide PDFs: ambulance/ALS services
  and BLS non-transporting agencies, linked from
  health.ny.gov/professionals/ems/counties/). Both are organized by county
  with repeating "County of X" headers, so county-level counts can be pulled
  directly without needing a geographic join. See
  scripts/build_ems_station_density.py.

- [2026-08-03] The DOH PDFs have no lat/long — they're mailing-address
  listings only. Counts and the two density metrics can be computed straight
  from the registry, but map-view coordinates still require a separate
  geocoding/join step. **Built since:** Census batch geocoding of registered
  street addresses (2026-08-05) plus a name-match against the HIFLD layer
  (2026-08-08), together covering 1,313 of 1,770 agencies — see those entries
  below for the method and its limits.

- [2026-08-03] Parsing the DOH PDFs is heuristic, not a structured export:
  text layout has overlapping columns (service ID digits get smashed into the
  service name in naive extraction), so `build_ems_station_density.py` counts
  one agency per "City, ST ZIP" line via `pdfplumber`'s `layout=True` mode
  rather than parsing every field.

  The ambulance/ALS PDF (`agency_list_aalffrs.pdf`) prints its own per-county
  "Level of Care Totals" subtotal, so it could be validated exhaustively, not
  just spot-checked: parsed counts matched the document's own subtotal for
  **all 63 sections** (62 counties + "Out Of State"), zero mismatches —
  including Erie, Kings, Nassau, Essex, and Hamilton (smallest-population NY
  county) as diversity checks across urban/suburban/rural and small/large.

  The BLS non-transport PDF (`agency_list_blsnt.pdf`) has no such built-in
  subtotal, so 5 counties were instead verified by hand (reading the raw
  extracted text and counting agencies line-by-line): Onondaga (45, urban),
  Rensselaer (28 — this county's BLS list is larger than its ALS list, a
  "primarily BLS" case), Cortland (10), Schoharie (4, rural), and Kings (1,
  NYC borough). All 5 matched the parser exactly. Note: an ad hoc secondary
  check (counting a different per-record marker line) was tried first for
  BLSNT and gave *lower* counts for several counties (e.g. 43 vs 45 for
  Onondaga) — manual recount confirmed the parser's "City, ST ZIP" count
  (45) was correct and the secondary marker was the flawed one, undercounting
  due to its own regex fragility. Kept here as a caution against trusting a
  second automated method over careful manual verification when the two
  disagree.

  Combined: 11 distinct counties now verified exactly (Chemung, Suffolk,
  Erie, Kings, Nassau, Essex, Hamilton, Onondaga, Rensselaer, Cortland,
  Schoharie — Kings was checked in both PDFs), plus all 63 AALFFRS sections
  via the document's own subtotals. No discrepancies found anywhere.

- [2026-08-03] Per-capita outliers in very low-population counties (e.g.,
  Hamilton, population ~5,000) may reflect small-sample noise rather than
  genuine service differences — interpret extreme values in sparse counties
  cautiously. A handful of stations swings the per-10k-residents rate wildly
  when the denominator is a few thousand people; the same handful barely
  moves the rate in a populous county. This caveat is echoed in the app's
  methodology note under the map.

- [2026-08-04] Extracting individual agency *names* (not just counts) from
  the DOH PDFs required going beyond `pdfplumber`'s `extract_text()`, which
  sorts characters by x-position to reconstruct reading order. That sorting
  is exactly what causes the "service ID digits get smashed into the
  service name" quirk logged above: the 4-digit Service ID is drawn at a
  fixed column x-position regardless of name length, and when a name is
  long enough to reach that x-position, x-sorting interleaves the ID's
  digits into the name character-by-character (e.g. "Rocky Mtn Holdings
  LLC" + ID 0767 flattens to "Rocky Mtn 0H7o6l7dings LLC"). No regex over
  that flattened text can undo it. The fix (see
  `group_rows_global`/`split_name_id` in `build_ems_station_density.py`):
  read `page.chars` directly, group into rows by y-position while
  preserving each character's *original stream order* within a row (which
  keeps the full name intact ahead of the ID's digits, no interleaving),
  then find the ID by scanning for the first digit whose x-position lands
  within a few points of the known Service ID column — not by taking "the
  last digit run in the text" (which would wrongly merge in-name digits
  like "Clarence Fire District **#1**" with an adjacent real ID). Validated
  by re-deriving agency counts from the extracted records and asserting
  they match `count_agencies_by_county`'s independent, already-verified
  counts — 63/63 sections matched exactly for both PDFs once the bug below
  was also fixed.

  This same pass also found and fixed a real off-by-one in the
  already-shipped BLS non-transport counts: `count_agencies_by_county`
  counted one line per "City, ST ZIP" match, but a mailing-address line
  can incidentally match that same pattern (e.g. Jefferson County's
  "PO Box 2, **Brownville, NY 13615**" address line, immediately followed
  by that agency's real city line, "Dexter, NY 13634"), double-counting
  that one agency. Fixed by only counting a match when the *next* line
  does **not** also match — the true city line is always the last such
  match in a record — which corrected Jefferson's BLS
  `bls_nontransport_station_count` from 20 to 19 (statewide BLS total:
  728 → 727) in `data/processed/ny_ems_station_density_by_county.csv`. A
  blanket "reject lines containing PO Box" filter was tried first and
  rejected; it fixed Jefferson but incorrectly dropped a legitimate
  Orleans County record whose registered city field is literally "PO Box
  387, NY 14476" — a reminder that content-based filters are riskier than
  position/structure-based ones here.

- [2026-08-05] Geocoding the ~1,770 individual agency addresses (via the US
  Census Bureau's free batch geocoder, `scripts/geocode_agencies.py` ->
  `data/processed/ny_ems_agencies_geocoded.csv`) required first extracting a
  *street* address per agency, not just city/state/zip — the mailing-address
  row (the 2nd of each record's 3 wrapped lines) wasn't captured by the
  original agency extraction. It uses the same left-of-column boundary trick
  as `split_name_id` (same fixed column x-position, ~257pt ALS / ~267pt
  BLS), just without needing to isolate a trailing ID: whatever text sits
  left of that column on the address row is the street. One wrinkle:
  columns after the street aren't always in strict left-to-right stream
  order (the BLS PDF draws phone before ownership on this row for some
  records), but that doesn't matter — we only need to know where column 1
  *ends*, not what follows it.

  Match rate: 881/1,770 (49.8%) matched (772 exact, 109 non-exact), 10 ties,
  879 no-match. Of the 889 unmatched/tied, 791 (89%) are PO Box addresses —
  expected and not a geocoder failure, since a PO Box has no street-network
  entry to geocode against; ~45% of all registered agency addresses in this
  dataset are PO Boxes, so a ~50% overall match rate is close to the
  ceiling for street-only geocoding. The remaining 98 are genuine street
  addresses that still failed (non-standard formats like "One City Plaza"
  or "Floyd Bennett Field", abbreviation mismatches, rural routes) or tied
  on multiple equally-good candidates (e.g. "2502 Rt 52" — TIGER likely has
  more than one matching segment) — these are flagged per-row in the output
  CSV's `needs_manual_review` / `review_reason` columns rather than silently
  dropped. A PO-Box-aware fallback (e.g. geocoding to a city/zip centroid
  instead of a street point) would recover most of the remaining ~45% but
  was deliberately left out of this pass — it changes the precision
  semantics of the resulting points and deserves its own explicit decision
  rather than being bundled into "geocode the addresses."

- [2026-08-05] **The geocoded agency points are not a random sample of
  stations — they skew away from rural counties, which matters for any
  future coverage-desert analysis.** PO Box addresses (the dominant reason
  a record fails to geocode, see above) are not evenly distributed: in the
  20 lowest-population-density counties, 61.0% of agencies list a PO Box,
  versus 31.3% in the 20 highest-density counties (Pearson correlation
  between county population density and PO Box rate: -0.46). Hamilton
  County — already flagged above as a small-sample outlier — is 100% PO
  Box (7/7 agencies); Essex, Lewis, Franklin, and Delaware are all above
  65%. This tracks with how rural EMS is actually organized: small
  volunteer fire departments and ambulance corps commonly register a PO
  Box rather than a station street address, whereas urban/municipal
  services (city fire departments, hospital-based EMS) more often register
  a real street address.

  Net effect: a map or analysis built only from the successfully geocoded
  points (881/1,770, see above) will systematically under-represent rural
  counties' station counts more than urban ones — not because rural
  counties have fewer stations, but because a larger share of their real
  stations simply didn't produce a point. Any future "coverage desert"
  analysis built on the geocoded point layer needs to account for this
  skew explicitly (e.g. by working from the county-level DOH-registry
  counts already in `ny_ems_station_density_by_county.csv` for the
  *denominator*, rather than treating geocoded-point density as a proxy
  for station density) — otherwise rural counties would look artificially
  under-served on the point map even in counties where the registry-based
  per-capita/per-area metrics show adequate coverage.

- [2026-08-07] The app's county drill-down now plots geocoded agency pins
  (`render_county_map` in `app/streamlit_app.py`), which puts the rural
  geocoding skew above directly in front of users — so the pin layer is
  built to never let a missing point read as a missing station:
  * Every county view states "X of Y registered agencies shown as pins" in
    the caption **and** as an annotation baked into the map figure itself,
    so the caveat survives a screenshot or a glance at the map alone.
  * Counties where *nothing* geocoded get a centered on-map panel instead
    of an empty outline. This is not hypothetical: **Hamilton is 0 of 7**
    (100% PO Box), and Essex is 2 of 16 — without the panel, Hamilton
    renders as a blank county, the exact "looks like no coverage" failure.
  * The drill-down list below the map is still built from *all* agencies,
    mapped or not, so the address-only listing remains the complete record.
  Only `match_status == "Match"` rows are plotted (both Exact and
  Non_Exact/interpolated); Tie and No_Match have no usable coordinate.

  Two implementation notes worth keeping. (1) The county map is built with
  `graph_objects`, not `px.choropleth`, because px splits one frame into a
  trace per color class, which fights the "one county highlighted, rest
  muted" treatment. (2) The map has multiple clickable layers, so the click
  handler validates the clicked `customdata` against the real county list
  before treating it as a selection — otherwise clicking an agency pin
  feeds an *agency name* into the county selector. Both the pin-click guard
  and the "click a faded neighbour to jump counties" path were verified in
  the browser.

- [2026-08-08] **Similarity scoring was circular for the HIFLD name-match, so
  matches are tiered by evidence instead.** Recovering coordinates for the
  ~889 agencies the Census geocoder could not place
  (`scripts/match_hifld_agencies.py` -> `ny_ems_agencies_located.csv`) works
  by name-matching them to the HIFLD combined Fire/EMS layer, restricted to
  the same county (via point-in-polygon — HIFLD has no county field) and the
  same city. That city filter is exactly what makes a name-similarity
  threshold worthless here: once filler words (fire, department, volunteer,
  inc, ...) are stripped, most agency names reduce to just their town name,
  which the filter already guaranteed matches. "Delmar Volunteer Ambulance
  Service, Inc." vs "Delmar Fire District" scored **100/100** while carrying
  no evidence beyond "both are in Delmar" — 71% of the top-scoring band rested
  on a single shared token, and for 327 of those that token *was* the city.
  The score is also **inverted**: richer names have more tokens that must all
  agree, so a true match like "Findley Lake Volunteer Firemans Association" vs
  "Findlay Lake Volunteer Fire Department" scored only 75. Ranking by score
  therefore surfaces the *weakest* evidence first. If this is ever revisited,
  don't reach for a better string metric — the filter and the score are
  measuring the same thing.

  What was accepted instead, on what the evidence actually is:
  * **Tier A (429)** — the two names denote the same organisation: either both
    are fire bodies, or they share a distinctive token that isn't the city.
  * **Tier B corroborated (3)** — DOH lists an ambulance corps and HIFLD a fire
    station, but the HIFLD name *itself* names an ambulance/rescue service
    (e.g. "Long Lake Volunteer Fire Department **and Rescue Squad**").
  * **Rejected (376)** — 150 sharing only the town name across organisation
    types (asserting a specific building we have no evidence for), 223 below a
    similarity floor, 3 with a station/district number conflict (right
    organisation, wrong firehouse). A further 81 had no candidate at all.

  Coverage went 881 -> 1,313 of 1,770 (49.8% -> 74.2%). These points are a
  **different kind of fact** from Census ones and are stored and drawn as
  such: `coordinate_source` is `census_street` (the agency's own registered
  address, geocoded) or `hifld_station_name_match` (a third-party station
  matched by name). The app counts them separately in every disclosure and
  draws them hollow vs solid — never pooled into one "mapped" number.

  Two known imprecisions, both accepted deliberately and flagged per-row:
  * **38 matches have a near-tied runner-up** (`hifld_ambiguous_runner_up`) —
    typically "X Fire District" vs "X Fire District: Station 2" scoring
    identically, so which one is picked is arbitrary. The resulting offset is
    well below the resolution of a drive-time analysis, which is why they were
    kept rather than dropped.
  * **1 station receives 2 agencies** (`hifld_shared_station`): St. Regis Falls
    Ambulance and St. Regis Falls Fire Department both land on Saint Regis
    Falls Volunteer Fire Department. Note this was **17 stations / 35 agencies**
    when measured across Tier A *and* Tier B together — nearly every collision
    was a fire department and an ambulance corps landing on the same firehouse,
    so excluding Tier B removed 16 of them. Sharing a firehouse is often
    genuine, but a shared point is also how a wrong match would look, so they
    are flagged rather than deduped.

- [2026-08-09] **Ambulance-desert analysis** (`scripts/build_ambulance_deserts.py`
  -> `ambulance_deserts_by_block_group.csv`; MRHRC definition: >25 min drive,
  station -> block group, from the nearest *transporting* ambulance/ALS
  agency — BLS non-transport agencies deliberately excluded). Routing is
  OSRM on a Geofabrik NY extract, run locally in Docker
  (`scripts/setup_osrm.sh`; the pbf is filtered to `w/highway r/type=restriction`
  first, which is what keeps osrm-extract inside an 8 GB machine's Docker
  VM). Demand points are CenPop2020 population-weighted block-group
  centroids (15,739 populated). Results: strict scenario (495
  `census_street` stations only) 546,536 people in deserts (2.71% of NY);
  full scenario (+195 HIFLD-matched) 310,062 (1.53%); 50/62 counties
  contain a desert under strict vs 51/62 in MRHRC-derived published
  figures — a close external check. Hamilton verifies at 100%/84.5%,
  Westchester at 0%/0%. Lessons and quirks, in rough order of importance:

  * **A chunking bug survived the F⊆S invariant and was only caught by
    county-level verification.** Batching sliced a lat-band-sorted centroid
    list into consecutive runs; a run straddling one band's eastern end and
    the next band's western end got a midpoint hundreds of km from its
    extremes, and the nearest-to-midpoint candidate cap then starved
    edge centroids of their local stations (western Chautauqua was assigned
    Owego, Tioga County — 250+ km away — as "nearest", inflating the first
    run's statewide numbers by ~200k people). The full-vs-strict invariant
    was blind to it because both scenarios were starved identically. Fixed
    by chunking strictly within grid cells plus a runtime assert that a
    chunk spans ≤45 km. Moral: invariants that compare two outputs of the
    same code path do not check the code path; verify against known ground
    truth (Chautauqua has Jamestown and Dunkirk; 67.5% desert was absurd).
  * **OSRM's default car profile is conservative on rural roads.** Four
    spot-checks vs Google Maps matched road *distance* exactly (network and
    snapping are right) but ran +4% to +37% slower on time. Bias direction:
    more area classified desert. Consistent with the analysis being an
    upper bound, but do not compare our minutes to posted response-time
    standards without noting it.
  * **4 Shelter Island block groups (pop 3,253) are unroutable by
    construction**: ferry-only island, no located station on it — its own
    EMS agency is one of the PO-Box unlocated. They are classified desert
    with `drive_min` empty, and the app labels them "no road route" rather
    than a number. Fishers Island nearly hit the same fate but its fire
    district was HIFLD-matched onto the island, so within-island routing
    works (4.9 min under full; desert under strict).
  * Out-of-state stations are absent from the registry, so border block
    groups are overstated — annotated on the map, not corrected.
  * The desert figures inherit the rural PO-Box skew logged on 2026-08-05:
    353 unlocated ALS agencies can only *shrink* deserts if located. Both
    scenario figures are upper bounds; the strict-vs-full gap (236,474
    people) is the visible cost of not trusting the HIFLD name-match.

- [2026-12-13] **The app is one dark theme, page and maps** (tokens at the top
  of `app/streamlit_app.py`, mirrored in `.streamlit/config.toml`). The desert
  map leads the page. Change colours through those tokens and re-check them
  with a palette validator against the map surface.

- [2026-12-13] **County boundaries are simplified** (0.001 degrees, topology
  preserved) in `join_county_density_boundaries.py`, taking the geojson from
  3.0 MB to 166 KB. `match_hifld_agencies.py` reads the same file to assign
  stations to counties; all 2,662 HIFLD stations got the same county before
  and after. Re-check that if the tolerance or the HIFLD layer changes.

- [2026-12-25] **The registry's "ambulance" PDF also lists First Responder
  services.** Its title is "Ambulance and Advanced Life Support First Response
  Services" and each record has a Service Type the first version never read. Of
  1,043 records, 966 are Ambulance, 76 are First Responder (they treat but do not
  transport) and one is a test record. The 76 had been counted as ambulances.
  Fixed in `build_registry.py`. Lesson: read the title and every column of a
  source before trusting its file name.

- [2026-12-25] **"Upper bound" was wrong.** Missing stations make the estimate
  too high, but an address that is really an office makes it too low. With errors
  in both directions there is no bound.

- [2026-12-25] **"External validation" was wrong.** The first README compared our
  50 counties with the Maine report's 51. The same report gives New York 64,069
  people in ambulance deserts and 980 stations, against our 546,536 and 495. Two
  totals agreeing is not two maps agreeing.

- [2026-12-25] The state and federal provider lists are both filled in by the
  agency, so an address appearing in both is one claim, not two. A mapped station
  building at the address, or an official page naming it, is a second source.

- [2026-12-25] "Merged" agencies still count. Their ambulances usually keep
  running from the same building under the new name; dropping them would invent a
  gap.

- [2026-12-25] Store seconds, not rounded minutes. Rounding to 0.1 minute moved
  the first version's total by about 600 people.

- [2026-12-25] OSRM no longer needs Docker: `brew install osrm-backend`. The full
  road file exhausted an 8 GB laptop; keeping only drivable roads fits in 2 GB.

- [2026-12-25] A nearest-stations shortcut is not needed. Computing every station
  within 110 km for every place takes about 10 minutes, and removes the class of
  bug logged on 2026-08-09.

- [2026-12-25] **Matching a mapped station by part of its name goes wrong.**
  "Woodhaven-Richmond Hill" became Richmond County and "Southern Oswego" became
  Oswego. The distinctive words must be identical and only one agency may fit.

- [2026-12-25] **A nearby firehouse is not proof.** Any mapped building within
  150 to 300 m used to make an address Confirmed, so a volunteer corps was
  confirmed by the city engine company next door. The building must now share a
  distinctive word with the agency's name. A town and a village can share that
  word too, so Richfield, Brunswick and Amsterdam were capped by hand.

- [2026-12-25] **The state geocoder can answer with another town.** It put "35 Main
  Street, Highland Falls" in Harriman, 17 km away, and a West Seneca corner in
  Manhattan. `geocoding.py` refuses weak matches in another town. A perfect
  score can still be wrong: Colton scored 100 and landed 37 km away. Compare pins
  with the mapped building of the same name. A link check
  proves the address is on the page, not that the point is right.

- [2026-12-25] **Several certificates can be one ambulance.** Camden, Florence and
  Osceola share one. Counted as three agencies, they hid 11,515 people with no
  backup.

- [2026-12-25] **OSRM moves islands.** Fire Island and Fishers Island have road
  networks too small for it, so it moved their stations across the water.
  `build_drive_times.py` handles both by hand.

- [2026-12-25] **Untagged back roads decide the headline.** OSRM assumes 25 km/h on
  them. 10% faster driving turns 30,628 into 12,479. We kept the standard profile
  instead of tuning speeds until the number looked right: Google Maps was faster
  on four routes, but Valhalla gives 33,538. Next step: time 20 or more real
  drives, then calibrate.

- [2026-12-25] **The blind location check is unfinished**: 29 of 120 looked up before
  the web-search allowance ran out. The other 91 are in
  `data/audit/sample_2026-12-25.csv`. The six agencies with no location at all
  are listed on the Review page.
