"""Team ratings in runs, and park factors.

Team ratings. For each game, two observations, in runs per nine innings with the park
taken out:
    home runs/9 / park = mu + h/2 + o[home] - d[away]
    away runs/9 / park = mu - h/2 + o[away] - d[home]
(h is 0 at a neutral site, so h is the home edge in runs of margin.) Only the nine
regulation innings count (extra innings start with a runner on second since 2020), and
each side is scaled by the innings it batted: 8 when the home team didn't need the
bottom of the 9th, 7 in the 2020-21 doubleheaders. The weight is innings/9.

The fit is weighted ridge least squares, as in the NBA and NFL forecasters: every game's
weight decays by exp(-xi * days), when a new season starts all old weight is multiplied
by `season_carry` once, and o and d are pulled toward 0 by `ridge`. The normal
equations are kept as running sums, so each day's ratings are one small linear solve.

Park factors are kept apart, with a much longer memory: runs per nine (both teams) in
a venue's games against the home team's runs per nine on the road, shrunk toward 1
until the venue has `park_games` games behind it. Multiplicative: Coors Field about 1.25.

Prediction: expected runs for both teams, hence margin and total; the win chance comes
from predict.py.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

REGULATION = 9


@dataclass(frozen=True)
class RatingParams:
    xi: float = 0.004  # per day; half-life = ln2/xi (~173 days)
    season_carry: float = 0.5
    ridge: float = 20.0  # o/d penalty, in units of fully-weighted games
    sigma: float = 4.4  # margin standard deviation for the win probability
    total_offset: float = 0.0  # added to predicted totals
    park_xi: float = 0.0007  # park memory: half-life about 2.7 years
    park_games: float = 120.0  # pseudo-games of a neutral park in each park factor


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


@dataclass
class TeamRating:
    off: float  # runs scored per game above league average (neutral park)
    deff: float  # runs prevented per game below average (higher = better)

    @property
    def net(self) -> float:
        """Runs of margin per game against an average team in a neutral park."""
        return self.off + self.deff


@dataclass
class Ratings:
    mu: float  # league runs per team per nine innings, neutral park
    home: float  # home edge, runs of margin
    teams: dict[str, TeamRating]

    def team(self, team_id: str) -> TeamRating:
        return self.teams.get(team_id) or TeamRating(0.0, 0.0)

    def predict(self, home_id: str, away_id: str, neutral: bool = False, park: float = 1.0) -> dict:
        h = 0.0 if neutral else self.home
        th, ta = self.team(home_id), self.team(away_id)
        base_h = self.mu + h / 2 + th.off - ta.deff
        base_a = self.mu - h / 2 + ta.off - th.deff
        runs_h, runs_a = base_h * park, base_a * park
        return {
            "home_pts": runs_h,
            "away_pts": runs_a,
            "margin": runs_h - runs_a,
            "total": runs_h + runs_a,
            "home_field": h * park,
            "park": park,
            "park_runs": (base_h + base_a) * (park - 1.0),
        }


def per_nine(runs: float, innings: float) -> tuple[float, float]:
    """(runs per nine innings, weight) for one side of one game."""
    innings = min(max(float(innings), 1.0), REGULATION)
    return float(runs) * REGULATION / innings, innings / REGULATION


class RatingState:
    """Running weighted normal equations for the runs fit."""

    def __init__(self, team_ids: list[str], params: RatingParams):
        self.params = params
        self.team_ids = list(team_ids)
        self.index = {t: i for i, t in enumerate(self.team_ids)}
        n = len(self.team_ids)
        self.n = n
        self.A = np.zeros((2 + 2 * n, 2 + 2 * n))
        self.b = np.zeros(2 + 2 * n)
        self.weight_total = 0.0
        self.day: int | None = None  # ordinal of the last date advanced to
        self.season: int | None = None
        self._cache: Ratings | None = None

    def advance(self, day_ordinal: int, season: int) -> None:
        """Decay everything to `day_ordinal`; apply the season carry on a season change."""
        factor = 1.0
        if self.day is not None and day_ordinal > self.day:
            factor *= math.exp(-self.params.xi * (day_ordinal - self.day))
        if self.season is not None and season != self.season:
            factor *= self.params.season_carry
        if factor != 1.0:
            self.A *= factor
            self.b *= factor
            self.weight_total *= factor
            self._cache = None
        if self.day is None or day_ordinal > self.day:
            self.day = day_ordinal
        self.season = season

    def add_game(self, home_id: str, away_id: str, home_r9: float, away_r9: float, home_w: float, away_w: float,
                 neutral: bool) -> None:
        """Add one game: park-neutral runs per nine for each side, with each side's weight."""
        if home_id not in self.index or away_id not in self.index:
            return
        n = self.n
        hi, ai = self.index[home_id], self.index[away_id]
        h = 0.0 if neutral else 0.5
        # rows: [mu, h, o..., d...]
        for idx, vals, y, w in (
            ((0, 1, 2 + hi, 2 + n + ai), (1.0, h, 1.0, -1.0), home_r9, home_w),
            ((0, 1, 2 + ai, 2 + n + hi), (1.0, -h, 1.0, -1.0), away_r9, away_w),
        ):
            idx_a = np.array(idx)
            v = np.array(vals)
            self.A[np.ix_(idx_a, idx_a)] += w * np.outer(v, v)
            self.b[idx_a] += w * v * y
        self.weight_total += (home_w + away_w) / 2
        self._cache = None

    def solve(self) -> Ratings:
        if self._cache is not None:
            return self._cache
        n = self.n
        if self.weight_total <= 0:
            self._cache = Ratings(mu=4.4, home=0.15, teams={})
            return self._cache
        reg = np.full(2 + 2 * n, self.params.ridge)
        reg[:2] = 1e-6
        x = np.linalg.solve(self.A + np.diag(reg), self.b)
        teams = {t: TeamRating(off=float(x[2 + i]), deff=float(x[2 + n + i])) for t, i in self.index.items()}
        self._cache = Ratings(mu=float(x[0]), home=float(x[1]), teams=teams)
        return self._cache


class ParkState:
    """Park factors from home/road run rates, with their own long memory (lazy decay)."""

    def __init__(self, params: RatingParams):
        self.params = params
        # venue -> [runs/9 sum, weight]; team -> [road runs/9 sum, weight]
        self.venue: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0])
        self.road: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0])
        self.home_team: dict[str, Counter] = defaultdict(Counter)

    def _decayed(self, store: dict, key: str, day: int) -> list[float]:
        entry = store[key]
        if entry[2] and day > entry[2]:
            f = math.exp(-self.params.park_xi * (day - entry[2]))
            entry[0] *= f
            entry[1] *= f
        entry[2] = max(entry[2], day)
        return entry

    def add_game(self, day: int, venue: str | None, home_id: str, away_id: str, runs9: float, weight: float,
                 neutral: bool) -> None:
        """`runs9`: both teams' runs per nine innings in this game (regulation only)."""
        if neutral or not venue:
            return
        self.home_team[venue][home_id] += 1
        v = self._decayed(self.venue, venue, day)
        v[0] += weight * runs9
        v[1] += weight
        r = self._decayed(self.road, away_id, day)
        r[0] += weight * runs9
        r[1] += weight

    def factor(self, venue: str | None, day: int, neutral: bool = False) -> float:
        """The run factor of `venue` (1.0 = average), shrunk toward 1."""
        if neutral or not venue or venue not in self.venue or not self.home_team.get(venue):
            return 1.0
        team = self.home_team[venue].most_common(1)[0][0]
        v = self._decayed(self.venue, venue, day)
        r = self._decayed(self.road, team, day)
        if v[1] <= 0 or r[1] <= 0:
            return 1.0
        raw = (v[0] / v[1]) / (r[0] / r[1])
        k = self.params.park_games
        return 1.0 + (raw - 1.0) * v[1] / (v[1] + k)
