"""The calculations, checked on a tiny made-up state small enough to do by hand.

Four places, five stations. Drive times in minutes:

                     Ash    Birch   Cedar   Dell
                    (100)   (200)   (400)   (800 people)
  a-1 Agency A        5      30      60      far
  a-2 Agency A       40      20      60      far
  b-1 Agency B       10      40      26      far
  c-1 inferred       60      60      10      far
  f-1 first resp.    60      60      60       5
"""

import numpy as np
import pandas as pd
import pytest

from engine import FAR, Model

MIN = 60
TIMES = [[5, 30, 60, None], [40, 20, 60, None], [10, 40, 26, None],
         [60, 60, 10, None], [60, 60, 60, 5]]


@pytest.fixture()
def tiny(tmp_path) -> Model:
    pd.DataFrame({
        "station_id": ["a-1", "a-2", "b-1", "c-1", "f-1"],
        "agency_code": ["a", "a", "b", "c", "f"],
        "name": ["A", "A", "B", "C", "F"], "county": "Test",
        "role": ["transport"] * 4 + ["first_response"],
        "evidence": ["A", "B", "A", "C", "A"],
        "operator": "", "address": "", "latitude": 42.0, "longitude": -75.0, "basis": "", "source_url": "",
    }).to_csv(tmp_path / "stations.csv", index=False)
    pd.DataFrame({"agency_code": list("abcf")}).to_csv(tmp_path / "agencies.csv", index=False)
    pd.DataFrame({
        "geoid": ["1", "2", "3", "4"], "county": "Test", "town": ["Ash", "Birch", "Cedar", "Dell"],
        "population": [100, 200, 400, 800], "latitude": 42.0, "longitude": -75.0,
        "hospital": "", "hospital_min": "",
    }).to_csv(tmp_path / "places.csv", index=False)
    seconds = np.array([[FAR if t is None else t * MIN for t in row] for row in TIMES], np.uint16)
    np.savez_compressed(tmp_path / "drive_times.npz", seconds=seconds,
                        station_id=np.array(["a-1", "a-2", "b-1", "c-1", "f-1"]),
                        geoid=np.array(["1", "2", "3", "4"]))
    return Model(tmp_path)


def beyond(m: Model, cutoff=25, **choices) -> int:
    return m.people_beyond(m.nearest(m.counted(**choices)), cutoff)


def test_only_places_past_the_cutoff_are_added_up(tiny):
    # Ash 5, Birch 20, Cedar 10 are inside 25 minutes. Only Dell is out.
    assert beyond(tiny) == 800


def test_exactly_at_the_cutoff_is_inside(tiny):
    assert beyond(tiny, cutoff=20) == 800      # Birch is at exactly 20
    assert beyond(tiny, cutoff=19) == 1000     # now Birch is out as well


def test_a_place_no_road_reaches_is_always_beyond(tiny):
    assert beyond(tiny, cutoff=45) == 800
    assert tiny.nearest(tiny.counted()).station[3] == -1


def test_trusting_less_evidence_never_lowers_the_number(tiny):
    everything, no_inferred, confirmed = beyond(tiny), beyond(tiny, levels="AB"), beyond(tiny, levels="A")
    assert (everything, no_inferred, confirmed) == (800, 1200, 1400)
    assert everything <= no_inferred <= confirmed


def test_first_responders_never_count_unless_added(tiny):
    assert "f-1" not in tiny.stations.station_id.iloc[tiny.counted()].tolist()
    assert beyond(tiny, added=["f-1"]) == 0


def test_closing_an_agency(tiny):
    assert beyond(tiny, closed=["a-1", "a-2"]) == 1000        # Birch loses its only cover
    effect = tiny.effect_of_closing(tiny.counted(), 25).set_index("owner").lost
    assert effect.to_dict() == {"a": 200, "b": 0, "c": 400}


def test_effect_tables_agree_with_doing_it_the_long_way(tiny):
    rows = tiny.counted()
    base = beyond(tiny)
    for code, lost in tiny.effect_of_closing(rows, 25).itertuples(index=False):
        ids = [s for s in tiny.stations.station_id if s.startswith(code)]
        assert beyond(tiny, closed=ids) - base == lost
    gained = tiny.effect_of_adding(rows, np.array([4]), 25).gained.iloc[0]
    assert base - beyond(tiny, added=["f-1"]) == gained == 800


def test_review_decisions(tiny):
    assert beyond(tiny, decisions={"c-1": "reject"}) == 1200
    assert beyond(tiny, decisions={"c-1": "unsure"}) == 800
    assert beyond(tiny, levels="A", decisions={"c-1": "accept"}) == 1000
    assert beyond(tiny, decisions={"not-a-station": "reject"}) == 800


def test_second_nearest_means_a_different_agency(tiny):
    rows = tiny.counted()
    second = tiny.second_nearest(rows) / MIN
    # Ash: nearest is A (5). A's other station (40) must not count; B is 10.
    assert second[0] == 10
    # Cedar: nearest is C (10), then B (26).
    assert second[2] == 26


def test_best_sites_stops_when_nothing_more_helps(tiny):
    picks = tiny.best_sites(tiny.counted(), np.array([4]), 25, how_many=5)
    assert picks.gained.tolist() == [800]


def test_mismatched_files_are_refused(tiny, tmp_path):
    p = pd.read_csv(tmp_path / "places.csv", dtype=str).iloc[::-1]
    p.to_csv(tmp_path / "places.csv", index=False)
    with pytest.raises(ValueError, match="does not match"):
        Model(tmp_path)


def test_two_registrations_of_one_service_are_not_backup_for_each_other(tiny):
    # Agencies A and B turn out to be one operator, so Ash loses its backup
    # within 25 minutes: the next different one is C, an hour away.
    assert tiny.second_nearest(tiny.counted())[0] == 10 * MIN
    tiny.owner = np.array(["same", "same", "same", "c", "f"])
    assert tiny.second_nearest(tiny.counted())[0] == 60 * MIN
