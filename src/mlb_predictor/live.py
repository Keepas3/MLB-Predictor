"""Forecasts for upcoming games from the replayed model state; the injured list and rosters for the site.

Upcoming games use ESPN's probable starters (listed a few days ahead). A game whose
starter isn't announced yet is forecast with the team's usual rotation, and the forecast
says so; it changes once ESPN lists him.
"""

from __future__ import annotations

import datetime as dt
import logging
import unicodedata
from dataclasses import dataclass

import pandas as pd

from mlb_predictor import config
from mlb_predictor.ingest import espn, parse
from mlb_predictor.model.engine import ReplayState, record_text
from mlb_predictor.model.predict import ModelParams, combine

log = logging.getLogger(__name__)


@dataclass
class Availability:
    injuries: dict[str, dict]  # athlete_id (or "name:<team>:<folded name>" when ESPN gives no id) -> injury row
    rosters: dict[str, list[dict]]  # team_id -> roster athletes

    def injury_for(self, team_id: str, athlete_id: str, name: str | None = None) -> dict | None:
        """The injury report entry for one player on one team: by ESPN id, else by name within
        the team. An entry filed under another team is stale (he was traded) and is ignored."""
        injury = self.injuries.get(str(athlete_id))
        if injury is None and name:
            injury = self.injuries.get(name_key(team_id, name))
        if injury and injury.get("team_id") not in (None, team_id):
            return None
        return injury


def name_key(team_id: str, name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return f"name:{team_id}:{' '.join(folded.replace('.', ' ').replace('-', ' ').split())}"


def load_availability(team_ids: set[str]) -> Availability:
    injuries = {}
    try:
        for row in parse.parse_injury_list(espn.injuries()):
            if row["athlete_id"]:
                injuries[row["athlete_id"]] = row
            elif row.get("name"):
                injuries[name_key(row["team_id"], row["name"])] = row
                log.info("injury entry without an id, matching by name: %s", row["name"])
    except Exception as exc:
        log.warning("injury list failed: %s", exc)
    rosters = {}
    for team_id in sorted(team_ids):
        try:
            rosters[team_id] = espn.roster(team_id).get("athletes", [])
        except Exception as exc:
            log.warning("roster %s failed: %s", team_id, exc)
    return Availability(injuries=injuries, rosters=rosters)


def forecast_upcoming(state: ReplayState, upcoming: pd.DataFrame, params: ModelParams) -> dict[str, dict]:
    """Forecast every game in `upcoming` (not started), in date order. Decays `state` forward."""
    out: dict[str, dict] = {}
    upcoming = upcoming.sort_values(["date", "tip_utc", "game_id"])
    for date_str, day_games in upcoming.groupby("date", sort=True):
        day = dt.date.fromisoformat(date_str)
        season = config.season_of(day)
        if state.ratings.day is not None and day.toordinal() < state.ratings.day:
            continue  # never rewind the model
        ratings = state.ratings_on(day, season)
        for g in day_games.itertuples(index=False):
            matchup = state.matchup(g, day, season, ratings)
            result = combine(params, matchup)
            out[g.game_id] = _forecast_record(g, season, result, params, ratings, state)
    return out


def _forecast_record(g, season: int, result: dict, params: ModelParams, ratings, state: ReplayState) -> dict:
    teams = {}
    for side, team_id in (("home", g.home_id), ("away", g.away_id)):
        r = ratings.team(team_id)
        teams[side] = {
            "team_id": team_id,
            "off": round(r.off, 2),
            "def": round(r.deff, 2),
            "net": round(r.net, 2),
            "record": record_text(*state.record_of(season, team_id)),
        }
    season_type = int(g.season_type) if g.season_type == g.season_type and g.season_type is not None else 2
    return {
        "game_id": g.game_id,
        "date": g.date,
        "tip_utc": g.tip_utc,
        "time_valid": bool(g.time_valid),
        "season": season,
        "season_type": season_type,
        "home_id": g.home_id,
        "away_id": g.away_id,
        "p_home": round(result["p_home"], 4),
        "home_pts": round(result["home_pts"], 2),
        "away_pts": round(result["away_pts"], 2),
        "margin": round(result["margin"], 2),
        "total": round(result["total"], 2),
        "park": round(result["park"], 3),
        "steps": [{"label": s["label"], "margin": round(s["margin"], 2), "total": round(s["total"], 2)}
                  for s in result["steps"]],
        "starters": result["starters"],
        "teams": teams,
        "model_version": params.version,
    }
