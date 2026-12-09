"""Replay history in date order, keeping the model's state current.

`replay` walks finished games day by day. Before each day's games it records what the
model knew (team ratings, park factor, both starters' values against their teams' usual
rotations, and both teams' records); after them it feeds the results in: runs to the
ratings and the park factors, every pitcher's line to the pitcher values. The backtest
scores those records; the live forecasts start from the final state.

The backtest uses the starters who actually started (from the box score). Live forecasts
use ESPN's probable starters, which are the same pitcher in nearly every game.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

import pandas as pd

from mlb_predictor import config
from mlb_predictor.model.pitchers import PitcherParams, PitcherState, StarterView
from mlb_predictor.model.ratings import ParkState, RatingParams, Ratings, RatingState, per_nine


@dataclass
class ReplayState:
    ratings: RatingState
    parks: ParkState
    pitchers: PitcherState
    records: dict[tuple[int, str], list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0, 0]))
    last_day: dt.date | None = None
    last_season: int | None = None

    def ratings_on(self, day: dt.date, season: int) -> Ratings:
        """Ratings as of the morning of `day` (decays the state forward; never backward)."""
        self.ratings.advance(day.toordinal(), season)
        return self.ratings.solve()

    def record_of(self, season: int, team_id: str) -> tuple[int, int, int]:
        w, l, t = self.records[(season, team_id)]
        return w, l, t

    def matchup(self, g, day: dt.date, season: int, ratings: Ratings) -> dict:
        """Everything the forecast needs for one game: the base prediction and both starters."""
        ordinal = day.toordinal()
        neutral = bool(g.neutral)
        park = self.parks.factor(_str(g.venue_id), ordinal, neutral)
        base = ratings.predict(g.home_id, g.away_id, neutral, park)
        home_sp = self.pitchers.view(g.home_id, _str(g.home_sp), _str(g.home_sp_name), ordinal, season)
        away_sp = self.pitchers.view(g.away_id, _str(g.away_sp), _str(g.away_sp_name), ordinal, season)
        return {"base": base, "park": park, "home_sp": home_sp, "away_sp": away_sp}


def _str(value) -> str | None:
    if value is None or (isinstance(value, float) and value != value):
        return None
    text = str(value)
    return text[:-2] if text.endswith(".0") and text[:-2].isdigit() else text


def record_text(w: int, l: int, t: int = 0) -> str:
    """'9-4', or '9-4-1' in the rare season with a tie."""
    return f"{w}-{l}-{t}" if t else f"{w}-{l}"


def finished_games(games: pd.DataFrame) -> pd.DataFrame:
    # regular season and postseason only: spring games are forecast for the rehearsal but never learned from
    real = pd.to_numeric(games["season_type"], errors="coerce").fillna(2).isin([2, 3])
    done = games[real & (games["state"] == "post") & games["completed"] & games["home_pts"].notna()
                 & games["away_pts"].notna()].copy()
    done = done[done["home_id"].isin(list(config.teams())) & done["away_id"].isin(list(config.teams()))]
    done["season"] = done["season"].astype(int)
    return done.sort_values(["date", "tip_utc", "game_id"])


def new_state(rating_params: RatingParams, pitcher_params: PitcherParams) -> ReplayState:
    return ReplayState(
        ratings=RatingState(sorted(config.teams()), rating_params),
        parks=ParkState(rating_params),
        pitchers=PitcherState(pitcher_params, rating_params.xi, rating_params.season_carry),
    )


def _regulation(g) -> tuple[float, float, float, float]:
    """(home runs/9, home weight, away runs/9, away weight) from the regulation innings."""
    hr9 = g.home_r9 if g.home_r9 == g.home_r9 and g.home_r9 is not None else g.home_pts
    ar9 = g.away_r9 if g.away_r9 == g.away_r9 and g.away_r9 is not None else g.away_pts
    sched = g.sched_innings if g.sched_innings == g.sched_innings and g.sched_innings else 9
    hib = g.home_ib if g.home_ib == g.home_ib and g.home_ib else sched
    aib = g.away_ib if g.away_ib == g.away_ib and g.away_ib else sched
    h, hw = per_nine(float(hr9), float(hib))
    a, aw = per_nine(float(ar9), float(aib))
    return h, hw, a, aw


def replay(
    games: pd.DataFrame,
    rating_params: RatingParams,
    pitcher_params: PitcherParams,
    pitching: pd.DataFrame | None = None,
    collect: bool = True,
    history: dict[str, dict[str, float]] | None = None,
    history_season: int | None = None,
    collect_from: int | None = None,
) -> tuple[ReplayState, list[dict]]:
    """Run every finished game through the model.

    `pitching`: every pitcher line (store.load_pitching()); without it the starter layer
    knows nobody and adds nothing. `history`, if given, is filled with each game day's
    morning net ratings ({date: {team_id: net}}) for game days of `history_season`.
    `collect_from`: only collect pregame records from this season on."""
    state = new_state(rating_params, pitcher_params)
    done = finished_games(games)
    lines: dict[str, list] = defaultdict(list)
    if pitching is not None and len(pitching):
        for row in pitching.itertuples(index=False):
            lines[row.game_id].append(row)
    out: list[dict] = []
    for date_str, day_games in done.groupby("date", sort=True):
        day = dt.date.fromisoformat(date_str)
        ordinal = day.toordinal()
        season = int(day_games["season"].iloc[0])
        ratings = state.ratings_on(day, season)
        if history is not None and season == history_season:
            history[date_str] = {t: r.net for t, r in ratings.teams.items()}
        rows = list(day_games.itertuples(index=False))
        matchups = [state.matchup(g, day, season, ratings) for g in rows]
        if collect and (collect_from is None or season >= collect_from):
            out.extend(_pregame_record(state, m, g, season) for g, m in zip(rows, matchups))
        for g, m in zip(rows, matchups):
            neutral = bool(g.neutral)
            park = m["park"]
            h9, hw, a9, aw = _regulation(g)
            state.ratings.add_game(g.home_id, g.away_id, h9 / park, a9 / park, hw, aw, neutral)
            state.parks.add_game(ordinal, _str(g.venue_id), g.home_id, g.away_id, h9 + a9, (hw + aw) / 2, neutral)
            h = 0.0 if neutral else ratings.home
            # what an average pitcher would allow each lineup here, before the game
            expected = {
                g.home_id: park * (ratings.mu - h / 2 + ratings.team(g.away_id).off),  # home pitchers face the visitors
                g.away_id: park * (ratings.mu + h / 2 + ratings.team(g.home_id).off),
            }
            for p in lines.get(g.game_id, []):
                if p.team_id not in expected:
                    continue
                state.pitchers.add_line(
                    ordinal, season, p.team_id, p.athlete_id, p.name, p.throws if isinstance(p.throws, str) else None,
                    bool(p.starter), _f(p.outs), _f(p.r), _f(p.bb), _f(p.k), _f(p.hr), expected[p.team_id])
            hp, ap = float(g.home_pts), float(g.away_pts)
            if g.season_type == g.season_type and int(g.season_type) != 2:
                continue  # records are regular-season records
            if hp == ap:
                state.records[(season, g.home_id)][2] += 1
                state.records[(season, g.away_id)][2] += 1
            else:
                winner, loser = (g.home_id, g.away_id) if hp > ap else (g.away_id, g.home_id)
                state.records[(season, winner)][0] += 1
                state.records[(season, loser)][1] += 1
        state.last_day, state.last_season = day, season
    return state, out


def _f(value) -> float:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if f != f else f


def _starter_fields(prefix: str, v: StarterView) -> dict:
    d_fip, d_ra = v.deltas()
    return {f"{prefix}_fip": d_fip, f"{prefix}_ra": d_ra, f"{prefix}_known": v.known, f"{prefix}_outs": v.exp_outs}


def _pregame_record(state: ReplayState, m: dict, g, season: int) -> dict:
    base = m["base"]
    h9, hw, a9, aw = _regulation(g)
    return {
        "game_id": g.game_id,
        "date": g.date,
        "season": season,
        "season_type": int(g.season_type) if g.season_type == g.season_type else 2,
        "home_id": g.home_id,
        "away_id": g.away_id,
        "neutral": bool(g.neutral),
        "home_pts": float(g.home_pts),
        "away_pts": float(g.away_pts),
        "margin": float(g.home_pts) - float(g.away_pts),
        "total": float(g.home_pts) + float(g.away_pts),
        "home_r9": h9, "away_r9": a9, "home_w": hw, "away_w": aw,
        "park": m["park"],
        "base_home": base["home_pts"],
        "base_away": base["away_pts"],
        "base_margin": base["margin"],
        "base_total": base["total"],
        # the home starter changes what the visitors score, and the other way round
        **_starter_fields("hsp", m["home_sp"]),
        **_starter_fields("asp", m["away_sp"]),
        "home_record": state.record_of(season, g.home_id),
        "away_record": state.record_of(season, g.away_id),
        "mkt_p_home": _f(g.mkt_p_home) if g.mkt_p_home == g.mkt_p_home and g.mkt_p_home is not None else None,
        "mkt_total": _f(g.mkt_total) if g.mkt_total == g.mkt_total and g.mkt_total is not None else None,
        "espn_home": _f(g.espn_home) if g.espn_home == g.espn_home and g.espn_home is not None and _f(g.espn_home) >= 0 else None,
    }
