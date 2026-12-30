"""
StationScope's calculations. No web-page code in here.

Everything rests on one table, `seconds`: a row per station, a column per place
(census block group), holding the drive time from that station to that place.

    who is covered?          take the smallest number in each column
    what if one closes?      leave its row out and take the smallest again
    what if one is added?    put its row in and take the smallest again

A place is "beyond" the cutoff when its smallest number is larger than the
cutoff. We add up the residents of those places. That is the whole model.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

PROCESSED = Path(__file__).resolve().parent.parent / "data" / "processed"
FAR = 65535  # "more than 60 minutes, or no road" in the table
DEFAULT_CUTOFF = 25

# Evidence levels, strongest first. See scripts/build_stations.py for the rules.
LEVELS = {
    "A": "Confirmed",
    "B": "Documented",
    "C": "Inferred",
}
LEVEL_HELP = {
    "A": "A checked web page gives this address for the station, or the address sits on a "
         "mapped station building that carries the agency's name.",
    "B": "An official list gives this address, but it could be an office. No sign yet that ambulances are kept there.",
    "C": "Matched by name to a fire station, or from a source we could not confirm.",
    "P": "A possible match that a person has to judge. Not counted.",
    "X": "Across the state line. Only comes under a mutual-aid agreement.",
}
DECISIONS = ("accept", "reject", "unsure")
DECISION_FIELDS = ["station_id", "agency", "address", "decision", "reason", "reviewer", "decided_at"]


@dataclass(frozen=True)
class Answer:
    """Drive time to the nearest counted station, for every place."""

    seconds: np.ndarray   # per place
    station: np.ndarray   # per place: row number of that nearest station, -1 if none

    def beyond(self, cutoff_min: float) -> np.ndarray:
        """True where the nearest station is further than the cutoff."""
        return self.seconds > cutoff_min * 60


class Model:
    def __init__(self, folder: Path = PROCESSED) -> None:
        self.stations = pd.read_csv(folder / "stations.csv", dtype=str, keep_default_na=False)
        for c in ("latitude", "longitude"):
            self.stations[c] = self.stations[c].astype(float)
        self.agencies = pd.read_csv(folder / "agencies.csv", dtype=str, keep_default_na=False)
        self.places = pd.read_csv(folder / "places.csv", dtype={"geoid": str},
                                  keep_default_na=False)
        self.places["hospital_min"] = pd.to_numeric(self.places.hospital_min, errors="coerce")
        with np.load(folder / "drive_times.npz") as z:
            self.seconds = z["seconds"]
            same = (list(z["station_id"]) == self.stations.station_id.tolist()
                    and list(z["geoid"]) == self.places.geoid.tolist())
        if not same:
            raise ValueError("drive_times.npz does not match stations.csv / places.csv; "
                             "run scripts/build_drive_times.py")
        self.population = self.places.population.to_numpy()
        self.row = {s: i for i, s in enumerate(self.stations.station_id)}
        # Who runs each station. Some services hold several state registrations, so
        # the operator's name comes first when we know it. Mapped and out-of-state
        # stations have neither and stand for themselves.
        s = self.stations
        self.owner = np.where(s.operator != "", s.operator,
                              np.where(s.agency_code != "", s.agency_code, s.station_id))

    # --- which stations count -------------------------------------------------
    def counted(self, levels=("A", "B", "C"), neighbours=False, closed=(), added=(),
                decisions: dict[str, str] | None = None) -> np.ndarray:
        """Row numbers of the stations that count under these choices.

        `closed` and `added` are station ids. `decisions` maps a station id to a
        reviewer's verdict: an accepted station counts whatever its evidence
        level, a rejected one never does.
        """
        s = self.stations
        allowed = set(levels) | ({"X"} if neighbours else set())
        use = ((s.role == "transport") & s.evidence.isin(allowed)).to_numpy().copy()
        for sid, verdict in (decisions or {}).items():
            if sid in self.row and verdict != "unsure":
                use[self.row[sid]] = verdict == "accept"
        use[[self.row[i] for i in added]] = True
        use[[self.row[i] for i in closed]] = False
        return np.flatnonzero(use)

    # --- the calculation ------------------------------------------------------
    def nearest(self, rows: np.ndarray) -> Answer:
        if len(rows) == 0:
            n = len(self.places)
            return Answer(np.full(n, FAR, np.uint16), np.full(n, -1))
        block = self.seconds[rows]
        which = block.argmin(axis=0)
        sec = block[which, np.arange(block.shape[1])]
        return Answer(sec, np.where(sec == FAR, -1, rows[which]))

    def second_nearest(self, rows: np.ndarray) -> np.ndarray:
        """Drive time to the closest station run by a DIFFERENT agency.

        This is the time that matters when the first agency's ambulance is
        already out on a call.
        """
        if len(rows) == 0:
            return np.full(len(self.places), FAR, np.uint16)
        agencies, which = np.unique(self.owner[rows], return_inverse=True)
        fastest = np.full((len(agencies), len(self.places)), FAR, np.uint16)
        for i, agency in enumerate(which):          # each agency's quickest station
            np.minimum(fastest[agency], self.seconds[rows[i]], out=fastest[agency])
        if len(agencies) < 2:
            return np.full(len(self.places), FAR, np.uint16)
        return np.partition(fastest, 1, axis=0)[1]  # second smallest in each column

    def people_beyond(self, answer: Answer, cutoff_min: float) -> int:
        return int(self.population[answer.beyond(cutoff_min)].sum())

    def curve(self, answer: Answer, cutoffs=range(10, 46)) -> pd.DataFrame:
        """Residents beyond every cutoff: how much the choice of 25 matters."""
        return pd.DataFrame({"cutoff": list(cutoffs),
                             "people": [self.people_beyond(answer, c) for c in cutoffs]})

    def by_area(self, answer: Answer, second: np.ndarray, cutoff_min: float,
                area: str = "county") -> pd.DataFrame:
        """By county or town: residents, how many are beyond the cutoff, and how
        many have only one agency inside it (`second` is from second_nearest)."""
        keys = ["county"] if area == "county" else ["county", "town"]
        t = self.places[keys].assign(
            residents=self.population,
            beyond=np.where(answer.beyond(cutoff_min), self.population, 0),
            single=np.where(~answer.beyond(cutoff_min) & (second > cutoff_min * 60),
                            self.population, 0),
            _w=np.where(answer.seconds == FAR, MAX_SHOWN, answer.seconds / 60.0) * self.population)
        g = t.groupby(keys, as_index=False).sum()
        g["share"] = g.beyond / g.residents
        g["avg_min"] = g.pop("_w") / g.residents
        return g

    # --- questions ------------------------------------------------------------
    def effect_of_adding(self, rows: np.ndarray, candidates: np.ndarray,
                         cutoff_min: float) -> pd.DataFrame:
        """For each candidate row: residents it would bring inside the cutoff."""
        gap = self.nearest(rows).beyond(cutoff_min)
        reach = self.seconds[np.ix_(candidates, np.flatnonzero(gap))] <= cutoff_min * 60
        return pd.DataFrame({"row": candidates, "gained": reach @ self.population[gap]})

    def effect_of_closing(self, rows: np.ndarray, cutoff_min: float) -> pd.DataFrame:
        """For each counted AGENCY: residents who would fall beyond the cutoff
        if all of its stations were out of service."""
        inside = self.seconds[rows] <= cutoff_min * 60
        owners, idx = np.unique(self.owner[rows], return_inverse=True)
        reach = np.zeros((len(owners), inside.shape[1]), dtype=bool)
        np.logical_or.at(reach, idx, inside)
        only_one = reach.sum(axis=0) == 1       # places that a single agency reaches
        lost = (reach & only_one) @ self.population
        return pd.DataFrame({"owner": owners, "lost": lost})

    def best_sites(self, rows: np.ndarray, candidates: np.ndarray, cutoff_min: float,
                   how_many: int) -> pd.DataFrame:
        """Pick sites one at a time, each time the one that helps the most people
        still not covered (the "greedy" method; good, not guaranteed perfect)."""
        gap = np.flatnonzero(self.nearest(rows).beyond(cutoff_min))
        reach = self.seconds[np.ix_(candidates, gap)] <= cutoff_min * 60
        people = self.population[gap].copy()
        picks = []
        for _ in range(how_many):
            gained = reach @ people
            best = int(gained.argmax())
            if gained[best] == 0:
                break
            picks.append((int(candidates[best]), int(gained[best])))
            people = np.where(reach[best], 0, people)
        return pd.DataFrame(picks, columns=["row", "gained"])


MAX_SHOWN = 60.0  # minutes used for "over 60, or no road" when averaging
