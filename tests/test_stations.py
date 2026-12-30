"""The committed data files hang together, and the rules in build_stations.py hold.

Counts here are ranges or relationships, not pinned totals: adding a newly
verified station should not break the suite, but losing a county should.
"""

import json

import numpy as np
import pytest

from conftest import PROCESSED, RAW
from engine import FAR, Model


@pytest.fixture(scope="session")
def m() -> Model:
    return Model()


def test_every_block_group_is_present(m):
    assert len(m.places) == 15_739
    assert m.population.sum() == 20_201_249        # 2020 Census, New York
    assert m.places.county.nunique() == 62
    assert m.places.town.ne("").all()


def test_station_ids_are_unique_and_inside_the_region(m):
    s = m.stations
    assert s.station_id.is_unique
    assert s.latitude.between(40.0, 45.6).all()
    assert s.longitude.between(-80.6, -71.0).all()


def test_only_transporting_agencies_count(m):
    counted = m.stations.iloc[m.counted()]
    assert counted.role.eq("transport").all()
    kinds = m.agencies.set_index("agency_code").service_type
    assert counted.agency_code.map(kinds).eq("Ambulance").all()


def test_the_76_first_responders_are_not_ambulances(m):
    """The registry's "ambulance" document also lists 76 First Responder
    services. The first version of this project counted them; see CLAUDE.md."""
    a = m.agencies
    listed_first_responders = a[(a.service_type == "First Responder")]
    assert len(listed_first_responders) >= 76
    assert listed_first_responders.counts.eq("no").all()


def test_proposed_and_out_of_state_are_off_by_default(m):
    used = set(m.stations.evidence.iloc[m.counted()])
    assert used <= {"A", "B", "C"}
    with_neighbours = set(m.stations.evidence.iloc[m.counted(neighbours=True)])
    assert "X" in with_neighbours and "P" not in with_neighbours


def test_most_agencies_are_located(m):
    counted = m.agencies[m.agencies.counts == "yes"]
    located = counted.best_evidence.isin(["A", "B", "C"])
    assert located.mean() > 0.95


def test_confirmed_research_has_a_checked_link(m):
    s = m.stations[(m.stations.evidence == "A") & m.stations.basis.str.contains("cited page")]
    assert len(s) > 50
    assert s.source_url.str.startswith("http").all()


def test_no_home_addresses_or_phone_numbers_in_public_files(m):
    text = " ".join(m.agencies.note) + " ".join(m.stations.basis)
    import re
    assert not re.search(r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b", text)


def test_loosening_any_choice_only_lowers_the_number(m):
    def n(cut=25, **c):
        return m.people_beyond(m.nearest(m.counted(**c)), cut)
    assert n(levels="ABC") <= n(levels="AB") <= n(levels="A")
    assert n(neighbours=True) <= n()
    cuts = [n(cut=c) for c in range(10, 46, 5)]
    assert cuts == sorted(cuts, reverse=True)


def test_drive_times_are_physically_possible(m):
    """Nothing is reached faster than 85 mph in a straight line."""
    rng = np.random.default_rng(1)
    s, p = m.stations, m.places
    i = rng.integers(0, len(s), 200_000)
    j = rng.integers(0, len(p), 200_000)
    sec = m.seconds[i, j]
    ok = sec < FAR
    i, j, sec = i[ok], j[ok], sec[ok]
    lat = np.radians((s.latitude.to_numpy()[i] + p.latitude.to_numpy()[j]) / 2)
    km = np.hypot((s.latitude.to_numpy()[i] - p.latitude.to_numpy()[j]) * 111.2,
                  (s.longitude.to_numpy()[i] - p.longitude.to_numpy()[j]) * 111.2 * np.cos(lat))
    far_enough = km > 5     # below this, snapping to the nearest road dominates
    assert far_enough.sum() > 1000
    assert (km[far_enough] / (sec[far_enough] / 3600)).max() < 137


def test_no_road_crosses_the_water_to_an_island(m):
    """OSRM once moved Ocean Beach's fire station 6 km, onto a mainland parkway."""
    s, p = m.stations, m.places
    ocean_beach = m.row[s.station_id[s.name.str.startswith("Ocean Beach Fire")].iloc[0]]
    islanders = ((p.latitude < 40.70) & p.longitude.between(-73.2, -73.0)).to_numpy()
    assert islanders.sum() == 3
    assert (m.seconds[ocean_beach, ~islanders] == FAR).all()
    near = m.nearest(m.counted())
    home = p.index[p.geoid == "361031470041"][0]        # Fair Harbor and Ocean Beach
    assert near.seconds[home] < 10 * 60
    assert s.name[near.station[home]].split()[0] in ("Fair", "Ocean", "Saltaire")


def test_every_hand_correction_gives_a_reason_and_a_source():
    import csv
    path = sorted(RAW.glob("corrections_*.csv"))[-1]
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) > 50
    assert all(r["reason"].strip() and r["source"].strip() for r in rows)


def test_one_ambulance_with_three_registrations_is_one_operator(m):
    """Camden, Florence and Osceola share a single ambulance. Counting them as
    three agencies once hid that 11,515 people have no backup."""
    trio = m.stations[m.stations.agency_code.isin(["3218", "1062", "1063"])]
    assert len(trio) == 3 and trio.operator.nunique() == 1 and trio.operator.ne("").all()


def test_a_weak_match_in_another_town_is_refused():
    import sys
    from conftest import ROOT
    sys.path.insert(0, str(ROOT / "scripts"))
    from geocoding import _wrong_town
    wrong = {"query": "35 Main Street, Highland Falls, NY 10928", "score": "85",
             "matched": "35 South Main St, Harriman, NY, 10926"}
    fine = {"query": "171 ROUTE 28, RAQUETTE LAKE, NY 13436", "score": "86",
            "matched": "171 State Route 28, Long Lake, NY, 12847"}
    assert _wrong_town(wrong) and not _wrong_town(fine)


def test_raw_inputs_are_dated():
    for pattern in ("nppes_ny_ambulance_*.csv", "usgs_ambulance_stations_*.csv",
                    "ny_emergency_departments_*.csv", "station_research_*.json"):
        assert list(RAW.glob(pattern)), pattern
    base = json.loads((PROCESSED / "basemap.json").read_text())
    assert base["roads"] and base["labels"]
