"""Starting pitchers: each pitcher's value, each team's usual rotation, and tonight's difference.

Team ratings describe the starters a team has actually used (weighted the way the rating
fit weights games). So only tonight's starter's difference from that is added, as in the
NBA forecaster's availability layer:

    starter adjustment (runs the team allows) = k * (v_tonight - v_rotation) * expected outs / 27

- v: runs allowed per nine innings above league average (lower is better), in two flavours
  that become two features, each with its own coefficient fitted in the backtest:
    fip: (13 HR + 3 BB - 2 K) / IP against the league's rate (fielding-independent, stable)
    ra:  runs allowed per nine against what the opponent's offense and the park predicted
  Starts count fully; relief innings count at `relief_weight`, after adding the league's
  relief-vs-start gap (relievers look better in short stints).
  Each flavour is shrunk toward a prior with pseudo-innings; the prior is a little worse
  than average (`newcomer`), since pitchers with no record are mostly call-ups.
- v_rotation: the starts-weighted average of the current values of the pitchers who
  started for the team, decayed like the team ratings. A pitcher out for months has almost
  no weight there, so nothing is counted twice; when he returns the team gets him back.
- expected outs: a moving average of his outs per start, shrunk toward the league's.
  An opener gets a short share automatically.

Everything decays lazily (on read), so the replay stays fast.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

OUTS_PER_GAME = 27


@dataclass(frozen=True)
class PitcherParams:
    xi: float = 0.0019  # per day: a one-year half-life for pitcher values
    shrink_fip: float = 60.0  # pseudo-innings at the prior, fip flavour
    shrink_ra: float = 200.0  # pseudo-innings at the prior, runs-allowed flavour
    newcomer: float = 0.4  # prior: runs per nine worse than average
    relief_weight: float = 0.5
    relief_gap: float = 0.4  # runs per nine added to relief innings
    outs_alpha: float = 0.3  # moving-average weight of each new start's outs
    outs_prior_starts: float = 3.0
    k_fip: float = 0.6  # runs per unit of the fip feature (fitted by the backtest)
    k_ra: float = 0.3  # runs per unit of the ra feature


@dataclass
class _Pitcher:
    name: str = ""
    throws: str | None = None
    team: str | None = None
    day: int = 0  # last day the sums were decayed to
    ip: float = 0.0  # weighted innings
    fip: float = 0.0  # weighted (core - league core) * ip
    ra: float = 0.0  # weighted (runs allowed per 9 - expected) * ip
    starts: int = 0
    outs_avg: float | None = None  # moving average outs per start
    relief_outs_avg: float | None = None
    last_start: int | None = None
    total_ip: float = 0.0  # undecayed career innings in the data


@dataclass
class StarterView:
    athlete_id: str | None
    name: str | None
    throws: str | None
    v_fip: float
    v_ra: float
    exp_outs: float
    starts: int
    rotation_fip: float
    rotation_ra: float
    known: bool  # False: no probable listed (TBD) -> no adjustment

    def deltas(self) -> tuple[float, float]:
        """(fip, ra) features: runs per nine vs the usual rotation, times the expected share of the game."""
        if not self.known:
            return 0.0, 0.0
        share = self.exp_outs / OUTS_PER_GAME
        return (self.v_fip - self.rotation_fip) * share, (self.v_ra - self.rotation_ra) * share


class PitcherState:
    def __init__(self, params: PitcherParams, rating_xi: float, season_carry: float):
        self.params = params
        self.rating_xi = rating_xi
        self.season_carry = season_carry
        self.pitchers: dict[str, _Pitcher] = defaultdict(_Pitcher)
        # team -> pitcher -> [weighted starts, day, season] (rotation weights, decayed like the ratings)
        self.rotation: dict[str, dict[str, list]] = defaultdict(dict)
        # league rates, decayed like pitcher values: fip core sums, innings, relief/start outs
        self.league = {"core": 0.0, "ip": 0.0, "day": 0, "start_outs": 0.0, "starts": 0.0}

    # --- league -------------------------------------------------------------------------

    def _league(self, day: int) -> dict:
        lg = self.league
        if lg["day"] and day > lg["day"]:
            f = math.exp(-self.params.xi * (day - lg["day"]))
            for k in ("core", "ip", "start_outs", "starts"):
                lg[k] *= f
        lg["day"] = max(lg["day"], day)
        return lg

    def league_core(self, day: int) -> float:
        lg = self._league(day)
        return lg["core"] / lg["ip"] if lg["ip"] > 0 else 3.1

    def league_outs(self, day: int) -> float:
        lg = self._league(day)
        return lg["start_outs"] / lg["starts"] if lg["starts"] > 0 else 16.5

    # --- one pitcher --------------------------------------------------------------------

    def _decay(self, p: _Pitcher, day: int) -> _Pitcher:
        if p.day and day > p.day:
            f = math.exp(-self.params.xi * (day - p.day))
            p.ip *= f
            p.fip *= f
            p.ra *= f
        p.day = max(p.day, day)
        return p

    def value(self, athlete_id: str | None, day: int) -> tuple[float, float]:
        """(v_fip, v_ra): runs per nine above average, shrunk toward the newcomer prior."""
        prm = self.params
        p = self.pitchers.get(str(athlete_id)) if athlete_id else None
        if p is None:
            return prm.newcomer, prm.newcomer
        self._decay(p, day)
        v_fip = (p.fip + prm.shrink_fip * prm.newcomer) / (p.ip + prm.shrink_fip)
        v_ra = (p.ra + prm.shrink_ra * prm.newcomer) / (p.ip + prm.shrink_ra)
        return v_fip, v_ra

    def expected_outs(self, athlete_id: str | None, day: int) -> float:
        prm = self.params
        league = self.league_outs(day)
        p = self.pitchers.get(str(athlete_id)) if athlete_id else None
        if p is None or (p.outs_avg is None and p.relief_outs_avg is None):
            return league * 0.9
        if p.outs_avg is None:  # never started: a reliever making a start (an opener)
            return max(3.0, min(league, (p.relief_outs_avg or 3.0) * 1.5))
        n = min(p.starts, 10)
        return (n * p.outs_avg + prm.outs_prior_starts * league) / (n + prm.outs_prior_starts)

    # --- rotation -----------------------------------------------------------------------

    def _rotation_weight(self, entry: list, day: int, season: int) -> float:
        w, last_day, last_season = entry
        if day > last_day:
            w *= math.exp(-self.rating_xi * (day - last_day))
        if season != last_season:
            w *= self.season_carry ** max(1, season - last_season)
        entry[0], entry[1], entry[2] = w, max(day, last_day), season
        return w

    def rotation_value(self, team_id: str, day: int, season: int) -> tuple[float, float]:
        total, fip, ra = 0.0, 0.0, 0.0
        for athlete_id, entry in list(self.rotation[team_id].items()):
            w = self._rotation_weight(entry, day, season)
            if w < 1e-4:
                del self.rotation[team_id][athlete_id]
                continue
            v_fip, v_ra = self.value(athlete_id, day)
            total += w
            fip += w * v_fip
            ra += w * v_ra
        if total <= 0:
            return self.params.newcomer / 2, self.params.newcomer / 2
        return fip / total, ra / total

    def view(self, team_id: str, athlete_id: str | None, name: str | None, day: int, season: int) -> StarterView:
        rot_fip, rot_ra = self.rotation_value(team_id, day, season)
        known = bool(athlete_id)
        v_fip, v_ra = self.value(athlete_id, day) if known else (rot_fip, rot_ra)
        p = self.pitchers.get(str(athlete_id)) if known else None
        return StarterView(
            athlete_id=str(athlete_id) if known else None,
            name=name or (p.name if p else None),
            throws=p.throws if p else None,
            v_fip=v_fip, v_ra=v_ra,
            exp_outs=self.expected_outs(athlete_id, day) if known else self.league_outs(day),
            starts=p.starts if p else 0,
            rotation_fip=rot_fip, rotation_ra=rot_ra,
            known=known,
        )

    def adjustment(self, view: StarterView) -> float:
        """Runs this starter adds to what his team allows (negative = an ace)."""
        d_fip, d_ra = view.deltas()
        return self.params.k_fip * d_fip + self.params.k_ra * d_ra

    # --- learning from a finished game -------------------------------------------------

    def add_line(self, day: int, season: int, team_id: str, athlete_id: str, name: str, throws: str | None,
                 starter: bool, outs: float, runs: float, bb: float, k: float, hr: float, expected_ra9: float) -> None:
        """One pitcher's line. `expected_ra9`: runs per nine an average pitcher would allow to
        this opponent in this park (the ratings' number before the game)."""
        if not outs or outs <= 0:
            # faced batters without getting an out: still charge the runs, as a third of an inning
            outs = 1.0 if runs else 0.0
            if not outs:
                return
        prm = self.params
        ip = outs / 3.0
        lg = self._league(day)
        core = (13 * hr + 3 * bb - 2 * k) / ip
        league_core = lg["core"] / lg["ip"] if lg["ip"] > 0 else core
        ra9 = runs * 9.0 / ip
        gap = 0.0 if starter else prm.relief_gap
        weight = ip * (1.0 if starter else prm.relief_weight)
        p = self._decay(self.pitchers[str(athlete_id)], day)
        p.name, p.team = name or p.name, team_id
        p.throws = throws or p.throws
        p.ip += weight
        p.fip += weight * (core - league_core + gap)
        p.ra += weight * (ra9 - expected_ra9 + gap)
        p.total_ip += ip
        if starter:
            p.starts += 1
            a = prm.outs_alpha
            p.outs_avg = outs if p.outs_avg is None else (1 - a) * p.outs_avg + a * outs
            p.last_start = day
            lg["start_outs"] += outs
            lg["starts"] += 1
            entry = self.rotation[team_id].get(str(athlete_id))
            if entry is None:
                self.rotation[team_id][str(athlete_id)] = [outs / OUTS_PER_GAME * 3, day, season]
            else:
                self._rotation_weight(entry, day, season)
                entry[0] += outs / OUTS_PER_GAME * 3
        else:
            a = prm.outs_alpha
            p.relief_outs_avg = outs if p.relief_outs_avg is None else (1 - a) * p.relief_outs_avg + a * outs
        lg["core"] += ip * core
        lg["ip"] += ip

    def summary(self, athlete_id: str, day: int) -> dict:
        p = self.pitchers.get(str(athlete_id))
        v_fip, v_ra = self.value(athlete_id, day)
        return {"id": str(athlete_id), "name": p.name if p else None, "team_id": p.team if p else None,
                "throws": p.throws if p else None, "v_fip": v_fip, "v_ra": v_ra,
                "value": self.params.k_fip * v_fip + self.params.k_ra * v_ra,
                "starts": p.starts if p else 0, "exp_outs": self.expected_outs(athlete_id, day),
                "ip_weighted": p.ip if p else 0.0, "last_start": p.last_start if p else None}
