"""One pipeline run. Identical and idempotent every time, so a skipped or dropped run loses nothing.

    uv run python -m mlb_predictor.tick

1. Scoreboards for every day from a few days back (or the last run) to LOOKAHEAD_DAYS ahead,
   spring games included; box scores for newly finished regular-season and postseason games.
2. Replay all finished games through the model (ratings, parks, pitchers).
3. Forecasts for every game in the coming LOOKAHEAD_DAYS, with ESPN's probable starters;
   injured list and rosters.
4. Lock what is due (early: within 24 h; final: 60 to 5 minutes before first pitch; game 2 of
   a doubleheader once game 1 is over). Spring games lock into the rehearsal file.
5. Export the site JSON; write state.json for the next run's quick due-check.

Prints `changed=true|false` (also to $GITHUB_OUTPUT) telling the workflow whether the
site needs a new deploy.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import time

import pandas as pd

from mlb_predictor import config, store
from mlb_predictor.export import site
from mlb_predictor.ingest import sync
from mlb_predictor.live import forecast_upcoming, load_availability
from mlb_predictor.model.engine import replay
from mlb_predictor.model.predict import ModelParams
from mlb_predictor.tracking import locks

log = logging.getLogger("tick")
LOOKAHEAD_DAYS = 6  # probable starters are listed two to five days ahead
LOOKBACK_DAYS = 3  # re-read recent days: late finishes, suspended games, corrected scores
CATCH_UP_DAYS = 45  # after an outage, re-read at most this far back
BOX_RETRY_DAYS = 7  # keep asking ESPN for a missing box score this long after the game


def sync_window(games: pd.DataFrame, today: dt.date, previous: dict) -> pd.DataFrame:
    start = today - dt.timedelta(days=LOOKBACK_DAYS)
    last = previous.get("last_run")
    if last:
        start = min(start, config.today_et(dt.datetime.fromisoformat(last)) - dt.timedelta(days=1))
    start = max(start, today - dt.timedelta(days=CATCH_UP_DAYS))
    days = [start + dt.timedelta(days=i) for i in range((today + dt.timedelta(days=LOOKAHEAD_DAYS) - start).days + 1)]
    return sync.sync_days(games, days, today, season_types=(1, 2, 3))


def next_season(games: pd.DataFrame, season: int, today: dt.date) -> tuple[pd.DataFrame, str | None]:
    """Between seasons: the next season's regular-season schedule (fetched once, so the site
    knows Opening Day) and the first day of spring training (ESPN's calendar, one request a day)."""
    if site.phase(games, today) not in ("offseason", "preseason"):
        return games, None
    upcoming = season + 1
    try:
        days = sync.season_days(upcoming, today, include_spring=True)
    except Exception as exc:
        log.warning("calendar for %s unavailable: %s", upcoming, exc)
        return games, None
    regular = pd.to_numeric(games["season_type"], errors="coerce") == 2
    if not (regular & (pd.to_numeric(games["season"], errors="coerce") == upcoming)).any():
        days_regular = [d for d in days if (d.month, d.day) >= sync.EARLIEST_REGULAR]
        games = sync.sync_days(games, days_regular, today)
        log.info("schedule for %s: %d games", upcoming,
                 int((pd.to_numeric(games["season"], errors="coerce") == upcoming).sum()))
    return games, days[0].isoformat() if days else None


def run(now: dt.datetime | None = None) -> bool:
    started = time.time()
    now = now or dt.datetime.now(dt.UTC)
    today = config.today_et(now)
    params = ModelParams.load()
    previous = store.read_state()

    games = sync_window(store.load_games(), today, previous)
    filled = sync.fetch_missing_boxes(games, since=today - dt.timedelta(days=BOX_RETRY_DAYS))
    season = site.display_season(games, today)
    games, spring_starts = next_season(games, season, today)
    store.save_games(games)
    log.info("scoreboards synced, %d new box scores", filled)

    pitching = store.load_pitching()
    history: dict[str, dict[str, float]] = {}
    state, records = replay(games, params.rating, params.pitcher, pitching, history=history,
                            history_season=season, collect_from=season)
    ratings = state.ratings.solve()  # as of the last game, before forecasting moves the state forward
    log.info("replayed through %s", state.last_day)

    horizon = (today + dt.timedelta(days=LOOKAHEAD_DAYS)).isoformat()
    upcoming = games[(games["state"] == "pre") & (games["date"] >= today.isoformat()) & (games["date"] <= horizon)
                     & games["home_id"].map(config.is_franchise) & games["away_id"].map(config.is_franchise)
                     & ~games["status"].astype(str).str.contains("postponed|canceled")]
    forecasts = forecast_upcoming(state, upcoming, params)
    availability = load_availability(set(config.teams()))
    log.info("%d forecasts", len(forecasts))

    predictions = store.read_jsonl(locks.PREDICTIONS_FILE)
    rehearsal = store.read_jsonl(locks.REHEARSAL_FILE)
    due = locks.due_locks(games, predictions + rehearsal, now)
    if due:
        n = locks.lock(due, forecasts, now)
        log.info("locked %d forecasts: %s", n, due)
        predictions = store.read_jsonl(locks.PREDICTIONS_FILE)
        rehearsal = store.read_jsonl(locks.REHEARSAL_FILE)

    seasons = sorted({int(s) for s in games["season"].dropna().astype(int)})
    finished = [s for s in seasons if s < season or (s == season and today >= dt.date(s, 12, 1))]
    past = sync.sync_past_standings(finished)
    digest = site.export(games, state, forecasts, predictions, params, availability, history, now,
                         past_standings=past, season=season, rehearsal=rehearsal, backtest_records=records,
                         pitching=pitching[pitching["date"].astype(str).str[:4] == str(season)], ratings=ratings,
                         spring_starts=spring_starts, batting=store.load_batting(), all_pitching=pitching)
    changed = digest != previous.get("export_hash")
    store.write_state(_next_state(games, predictions + rehearsal, now, digest))
    log.info("export %s (%s) in %.0fs", digest, "changed" if changed else "unchanged", time.time() - started)
    _github_output("changed", "true" if changed else "false")
    return changed


def _next_state(games: pd.DataFrame, predictions: list[dict], now: dt.datetime, digest: str) -> dict:
    """What scripts/due_check.py needs: upcoming first pitches and their lock status, games awaiting results."""
    have = locks.locked_bases(predictions)
    game_one = locks.first_game_of(games)
    tips = dict(zip(games["game_id"], games["tip_utc"]))
    horizon = now + dt.timedelta(days=3)
    upcoming, awaiting = [], []
    for g in games.itertuples(index=False):
        if not isinstance(g.tip_utc, str) or not config.is_franchise(g.home_id) or not config.is_franchise(g.away_id):
            continue
        if "postponed" in str(g.status) or "canceled" in str(g.status):
            continue
        tip = dt.datetime.fromisoformat(g.tip_utc)
        bases = have.get(g.game_id, set())
        spring = locks.is_spring(g)
        first = game_one.get(g.game_id)
        if g.state == "pre" and now - dt.timedelta(hours=6) < tip <= horizon:
            upcoming.append({"id": g.game_id, "tip": g.tip_utc, "tv": bool(g.time_valid), "early": bool(bases),
                             "final": "final" in bases, "after": tips.get(first) if first else None})
        elif g.state == "in" or (g.state == "pre" and now - dt.timedelta(days=1) < tip <= now):
            awaiting.append({"id": g.game_id, "tip": g.tip_utc})  # live, or running late
        elif (g.state == "post" and g.completed and not g.has_box and not spring
              and tip >= now - dt.timedelta(days=2)):
            awaiting.append({"id": g.game_id, "tip": g.tip_utc})  # final, box score not out yet
    return {
        "last_run": now.astimezone(dt.UTC).isoformat(timespec="seconds"),
        "export_hash": digest,
        "upcoming": sorted(upcoming, key=lambda r: r["tip"]),
        "awaiting_results": sorted(awaiting, key=lambda r: r["tip"]),
    }


def _github_output(key: str, value: str) -> None:
    line = f"{key}={value}"
    print(line)
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run()


if __name__ == "__main__":
    main()
