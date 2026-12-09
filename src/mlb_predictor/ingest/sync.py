"""Bring the state files up to date from ESPN: day scoreboards, then box scores of finished games."""

from __future__ import annotations

import datetime as dt
import logging
import os
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from mlb_predictor import config, store
from mlb_predictor.ingest import espn, parse

log = logging.getLogger(__name__)
WORKERS = int(os.environ.get("ESPN_WORKERS", 8))  # requests in flight; the rate limiter still caps the total
EARLIEST_REGULAR = (3, 15)  # no regular-season game has started before March 18 (Tokyo, 2025)


def _day_ttl(day: dt.date, today: dt.date) -> float | None:
    if day < today - dt.timedelta(days=2):
        return espn.FOREVER  # long finished (postponements are already marked)
    if day <= today + dt.timedelta(days=1):
        return 90  # live, or about to be: probables and start times still move
    return 6 * 3600  # later days: start times and probables get filled in


def season_days(season: int, today: dt.date, include_spring: bool = False) -> list[dt.date]:
    """The season's game days up to today (ESPN's calendar lists the days without games)."""
    probe = min(dt.date(season, 7, 1), today) if season == today.year else dt.date(season, 7, 1)
    ttl = espn.FOREVER if season < today.year else 86400
    data = espn.scoreboard(probe, ttl_seconds=ttl)
    days = parse.game_days(data)
    if not include_spring:
        days = [d for d in days if (d.month, d.day) >= EARLIEST_REGULAR]
    return days


def sync_days(games: pd.DataFrame, days: Iterable[dt.date], today: dt.date | None = None,
              season_types: tuple[int, ...] = (2, 3)) -> pd.DataFrame:
    """Fetch these days' scoreboards (one request each) and merge the games into `games`."""
    today = today or config.today_et()
    days = list(days)

    def fetch(day: dt.date) -> list[dict]:
        try:
            return parse.parse_scoreboard(espn.scoreboard(day, _day_ttl(day, today)), season_types)
        except Exception as exc:  # one bad day must not stop the rest
            log.warning("scoreboard %s failed: %s", day, exc)
            return []

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(fetch, days))
    return store.upsert_games(games, [r for day_rows in results for r in day_rows])


def fetch_missing_boxes(games: pd.DataFrame, seasons: Iterable[int] | None = None, limit: int | None = None,
                        since: dt.date | None = None) -> int:
    """Download box scores for finished games that don't have one yet, updating `games`
    in place and appending to pitching/ and batting/. Returns the number of games filled.
    `since` skips older games: a few historical games never get a box score from ESPN,
    and the tick shouldn't ask for them again on every run."""
    spring = pd.to_numeric(games["season_type"], errors="coerce") == 1  # spring lines never feed the model
    todo = games[(games["state"] == "post") & games["completed"] & ~games["has_box"] & ~spring]
    if since is not None:
        todo = todo[todo["date"] >= since.isoformat()]
    if seasons is not None:
        todo = todo[todo["season"].astype(int).isin(list(seasons))]
    todo = todo.sort_values("date")
    if limit is not None:
        todo = todo.head(limit)
    if todo.empty:
        return 0

    def fetch(row) -> tuple[str, dict | None]:
        try:
            return row.game_id, espn.summary(row.game_id, ttl_seconds=espn.SUMMARY_TTL["post"])
        except Exception as exc:
            log.warning("summary %s failed: %s", row.game_id, exc)
            return row.game_id, None

    pitching: dict[int, list[dict]] = defaultdict(list)
    batting: dict[int, list[dict]] = defaultdict(list)
    filled = 0
    rows = list(todo.itertuples(index=False))
    with ThreadPoolExecutor(WORKERS) as pool:
        for (game_id, summary), row in zip(pool.map(fetch, rows), rows):
            if not summary:
                continue
            arms = parse.parse_pitching(summary, game_id, row.date)
            teams = {r["team_id"] for r in arms}
            if not {str(row.home_id), str(row.away_id)} <= teams:
                log.warning("summary %s has no box score yet", game_id)
                continue
            starters = {r["team_id"]: (r["athlete_id"], r["name"]) for r in arms if r["starter"]}
            store.set_box(games, game_id, starters, parse.market_from_pickcenter(summary))
            season = int(row.season)
            pitching[season].extend(arms)
            batting[season].extend(parse.parse_batting(summary, game_id, row.date))
            filled += 1
    for season, season_rows in pitching.items():
        store.append_pitching(season, season_rows)
    for season, season_rows in batting.items():
        store.append_batting(season, season_rows)
    return filled


def fetch_benchmarks(games: pd.DataFrame, seasons: Iterable[int], limit: int | None = None) -> int:
    """ESPN's projection and the core-API market for finished games that lack them (for the
    backtest's comparison rows). Returns the number of games looked up."""
    seasons = list(seasons)
    done = games[(games["state"] == "post") & games["completed"] & games["season"].astype(int).isin(seasons)]
    todo = done[done["espn_home"].isna()]
    todo = todo.sort_values("date")
    if limit is not None:
        todo = todo.head(limit)
    if todo.empty:
        return 0

    def fetch(row) -> tuple[str, dict, dict]:
        pred, odds = {}, {}
        try:
            pred = espn.core_predictor(row.game_id, ttl_seconds=espn.FOREVER)
        except Exception as exc:
            log.warning("predictor %s failed: %s", row.game_id, exc)
        if row.mkt_p_home != row.mkt_p_home or row.mkt_p_home is None:  # no market from the summary
            try:
                odds = espn.core_odds(row.game_id, ttl_seconds=espn.FOREVER)
            except Exception as exc:
                log.warning("odds %s failed: %s", row.game_id, exc)
        return row.game_id, pred, odds

    rows = list(todo.itertuples(index=False))
    with ThreadPoolExecutor(WORKERS) as pool:
        for (game_id, pred, odds), row in zip(pool.map(fetch, rows), rows):
            espn_home = parse.espn_projection(pred, str(row.home_id))
            market = parse.market_from_core_odds(odds) if odds else None
            # -1 marks "looked up, nothing there", so the game isn't asked for again
            store.set_benchmarks(games, game_id, market, espn_home if espn_home is not None else -1.0)
    return len(rows)


def sync_past_standings(seasons: Iterable[int]) -> dict[int, list[dict]]:
    """Final standings of finished seasons: stored after the first fetch, so ESPN is asked once per season."""
    out = {}
    for season in seasons:
        stored = store.load_past_standings(season)
        if stored is None:
            try:
                stored = parse.parse_standings(espn.standings(ttl_seconds=None, season=season))
            except Exception as exc:  # a missing table must not stop the tick
                log.warning("standings for %s failed: %s", season, exc)
                continue
            if sum(len(d["teams"]) for lg in stored for d in lg["divisions"]) != 30:
                log.warning("standings for %s look incomplete; not stored", season)
                continue
            store.save_past_standings(season, stored)
        out[season] = stored
    return out
