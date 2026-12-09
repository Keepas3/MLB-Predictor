"""Lock forecasts before first pitch; the Track Record grades only locked forecasts.

Two locks per game (rules carried over from soccer-predictor's prediction/tracking.py:
never after the start, idempotent, append-only):
- early: the first tick within EARLY_LOCK_HOURS of first pitch.
- final: a tick within [first pitch - FINAL_WINDOW_START_MIN, first pitch - FINAL_WINDOW_END_MIN].
  Probable starters are confirmed by then and lineups are usually out. If no tick lands
  in it, the early lock stands and the game counts as a missed final lock.
Special cases:
- ESPN shows a placeholder time (time_valid false) for games whose time isn't set: no
  final lock from that time. The early lock is still safe, since the placeholder is
  midnight Eastern at the start of the game day.
- Game 2 of a doubleheader often has no real time ("following game 1"): its final lock is
  due as soon as game 1 is over and game 2 hasn't started.
- Every lock re-reads the game from ESPN first and skips it if it has started.
- Spring games are locked the same way into REHEARSAL_FILE, to exercise the pipeline before
  Opening Day; they never count in the track record.

At each lock we also snapshot the sportsbook line, ESPN's projection and the probable
starters: they can't be recovered later.
"""

from __future__ import annotations

import datetime as dt
import logging

import pandas as pd

from mlb_predictor import store
from mlb_predictor.ingest import espn, parse

log = logging.getLogger(__name__)

EARLY_LOCK_HOURS = 24
FINAL_WINDOW_START_MIN = 60
FINAL_WINDOW_END_MIN = 5
PREDICTIONS_FILE = "predictions.jsonl"
REHEARSAL_FILE = "rehearsal.jsonl"
SNAPSHOTS_FILE = "snapshots.jsonl"
SPRING = 1


def _tip(value) -> dt.datetime | None:
    if not isinstance(value, str) or not value:
        return None
    return dt.datetime.fromisoformat(value)


def locked_bases(predictions: list[dict]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for p in predictions:
        out.setdefault(p["game_id"], set()).add(p["basis"])
    return out


def is_spring(g) -> bool:
    st = getattr(g, "season_type", None)
    try:
        return int(float(st)) == SPRING
    except (TypeError, ValueError):
        return False


def first_game_of(games: pd.DataFrame) -> dict[str, str]:
    """game 2 id -> game 1 id for every doubleheader (same teams, same day)."""
    out = {}
    dh = games[pd.to_numeric(games["dh"], errors="coerce").isin([1, 2])]
    for _, pair in dh.groupby(["date", "home_id", "away_id"]):
        firsts = pair[pd.to_numeric(pair["dh"], errors="coerce") == 1]
        seconds = pair[pd.to_numeric(pair["dh"], errors="coerce") == 2]
        if len(firsts) == 1:
            for gid in seconds["game_id"]:
                out[gid] = firsts["game_id"].iloc[0]
    return out


def due_locks(games: pd.DataFrame, predictions: list[dict], now: dt.datetime) -> list[tuple[str, str]]:
    """(game_id, basis) pairs to lock now. Only games ESPN still shows as not started.
    `predictions` should hold both the real and the rehearsal locks."""
    locked = locked_bases(predictions)
    state_of = dict(zip(games["game_id"], games["state"]))
    game_one = first_game_of(games)
    due = []
    for g in games[games["state"] == "pre"].itertuples(index=False):
        tip = _tip(g.tip_utc)
        if tip is None:
            continue
        have = locked.get(g.game_id, set())
        minutes_left = (tip - now).total_seconds() / 60
        first = game_one.get(g.game_id)
        game_one_over = first is not None and state_of.get(first) == "post"
        # doubleheader game 2: once game 1 is over (a day-night pair with a real time waits for its window)
        if "final" not in have and game_one_over and (not bool(g.time_valid) or minutes_left <= FINAL_WINDOW_START_MIN):
            due.append((g.game_id, "final"))
        elif now >= tip:
            continue
        elif (bool(g.time_valid) and FINAL_WINDOW_END_MIN <= minutes_left <= FINAL_WINDOW_START_MIN
              and "final" not in have):
            due.append((g.game_id, "final"))
        elif minutes_left <= EARLY_LOCK_HOURS * 60 and not have:
            due.append((g.game_id, "early"))
    return due


def lock(due: list[tuple[str, str]], forecasts: dict[str, dict], now: dt.datetime) -> int:
    """Append locked records (and benchmark snapshots) for the due games we have forecasts for.
    Spring games go to the rehearsal file. Returns how many were locked."""
    real, rehearsal, snapshots = [], [], []
    stamp = now.astimezone(dt.UTC).isoformat(timespec="seconds")
    for game_id, basis in due:
        f = forecasts.get(game_id)
        if f is None:
            log.warning("no forecast for due game %s", game_id)
            continue
        pregame, probables = {}, {}
        try:
            summary = espn.summary(game_id, ttl_seconds=0 if basis == "final" else 300)
            status = (((summary.get("header") or {}).get("competitions") or [{}])[0].get("status") or {}).get("type", {})
            if status.get("state") and status.get("state") != "pre":
                log.info("game %s already started per ESPN; not locking", game_id)
                continue
            if "POSTPONED" in str(status.get("name", "")).upper() or "CANCEL" in str(status.get("name", "")).upper():
                log.info("game %s is %s; not locking", game_id, status.get("name"))
                continue
            pregame = parse.parse_pregame(summary)
            probables = parse.summary_probables(summary)
        except Exception as exc:  # benchmarks are nice to have; the lock itself must happen
            log.warning("summary for %s failed: %s", game_id, exc)
        starters = f.get("starters") or {}
        record = {
            "game_id": game_id,
            "basis": basis,
            "locked_at": stamp,
            "tip_utc": f["tip_utc"],
            "date": f["date"],
            "season": f["season"],
            "season_type": f.get("season_type", 2),
            "home_id": f["home_id"],
            "away_id": f["away_id"],
            "p_home": f["p_home"],
            "home_pts": f["home_pts"],
            "away_pts": f["away_pts"],
            "margin": f["margin"],
            "total": f["total"],
            "steps": f["steps"],
            "starters": {side: {k: (starters.get(side) or {}).get(k) for k in ("id", "name", "known", "runs")}
                         for side in ("home", "away")},
            "benchmarks": pregame,
            "model_version": f["model_version"],
        }
        for side in ("home", "away"):
            listed = probables.get(side)
            if listed and listed != record["starters"][side]["id"]:
                log.info("game %s: ESPN now lists %s as the %s starter (forecast used %s)",
                         game_id, listed, side, record["starters"][side]["id"])
        (rehearsal if f.get("season_type") == SPRING else real).append(record)
        snapshots.append({"game_id": game_id, "basis": basis, "taken_at": stamp, "pregame": pregame,
                          "probables": probables})
    store.append_jsonl(SNAPSHOTS_FILE, snapshots)
    return store.append_jsonl(PREDICTIONS_FILE, real) + store.append_jsonl(REHEARSAL_FILE, rehearsal)
