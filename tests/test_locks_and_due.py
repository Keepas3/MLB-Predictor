"""Lock timing rules (tracking.locks) and the workflow's due check (scripts/due_check.py)."""

import datetime as dt
import importlib.util
from pathlib import Path

import pandas as pd

from mlb_predictor import config, store
from mlb_predictor.ingest import espn
from mlb_predictor.store import GAME_COLUMNS
from mlb_predictor.tracking import locks

_spec = importlib.util.spec_from_file_location("due_check", Path(__file__).parents[1] / "scripts" / "due_check.py")
due_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(due_check)

T = sorted(config.teams())
TIP = dt.datetime(2027, 4, 10, 23, 5, tzinfo=dt.UTC)


def game(gid, tip=TIP, state="pre", time_valid=True, dh=None, home=T[0], away=T[1], season_type=2, status="scheduled"):
    row = {c: None for c in GAME_COLUMNS}
    row.update(game_id=gid, season=2027, season_type=season_type, date=config.today_et(tip).isoformat(),
               tip_utc=tip.isoformat(), time_valid=time_valid, state=state, completed=state == "post",
               status=status, home_id=home, away_id=away, dh=dh, neutral=False, has_box=False)
    return row


def frame(*rows):
    return pd.DataFrame(list(rows))[GAME_COLUMNS]


def test_early_then_final_window():
    games = frame(game("a"))
    assert locks.due_locks(games, [], TIP - dt.timedelta(hours=30)) == []
    assert locks.due_locks(games, [], TIP - dt.timedelta(hours=20)) == [("a", "early")]
    early = [{"game_id": "a", "basis": "early"}]
    assert locks.due_locks(games, early, TIP - dt.timedelta(hours=2)) == []
    assert locks.due_locks(games, early, TIP - dt.timedelta(minutes=59)) == [("a", "final")]
    assert locks.due_locks(games, early, TIP - dt.timedelta(minutes=4)) == []  # too close: early lock stands
    assert locks.due_locks(games, early, TIP + dt.timedelta(minutes=1)) == []
    # a tick that only lands in the final window takes the final lock (the early one is moot)
    assert locks.due_locks(games, [], TIP - dt.timedelta(minutes=30)) == [("a", "final")]


def test_placeholder_time_gets_an_early_lock_only():
    games = frame(game("tbd", time_valid=False))
    assert locks.due_locks(games, [], TIP - dt.timedelta(minutes=30)) == [("tbd", "early")]
    assert locks.due_locks(games, [{"game_id": "tbd", "basis": "early"}], TIP - dt.timedelta(minutes=30)) == []


def test_doubleheader_game_two_locks_when_game_one_is_over():
    g1 = game("g1", dh=1)
    g2 = game("g2", tip=TIP + dt.timedelta(hours=3, minutes=30), dh=2, time_valid=False)
    early = [{"game_id": "g1", "basis": "final"}, {"game_id": "g2", "basis": "early"}]
    during = TIP + dt.timedelta(hours=2)
    assert locks.due_locks(frame(g1, g2), early, during) == []  # game 1 still going
    g1_done = {**g1, "state": "post", "completed": True}
    assert locks.due_locks(frame(g1_done, g2), early, during) == [("g2", "final")]
    # game 1 ran long: game 2's listed time has passed but it hasn't started
    late = TIP + dt.timedelta(hours=3, minutes=45)
    assert locks.due_locks(frame(g1_done, g2), early, late) == [("g2", "final")]
    assert locks.due_locks(frame(g1_done, g2), early + [{"game_id": "g2", "basis": "final"}], late) == []
    # a day-night doubleheader with a real evening time waits for its own window
    g2_night = {**g2, "time_valid": True, "tip_utc": (TIP + dt.timedelta(hours=6)).isoformat()}
    assert locks.due_locks(frame(g1_done, g2_night), early, during) == []


def test_lock_rechecks_espn_and_routes_spring_games_to_rehearsal(monkeypatch):
    def summary(game_id, ttl_seconds=None):
        state = "in" if game_id == "started" else "pre"
        return {"header": {"competitions": [{"status": {"type": {"state": state, "name": "STATUS_SCHEDULED"}},
                                              "competitors": []}]}}
    monkeypatch.setattr(espn, "summary", summary)
    base = {"tip_utc": TIP.isoformat(), "date": "2027-04-10", "season": 2027, "home_id": T[0], "away_id": T[1],
            "p_home": 0.55, "home_pts": 4.6, "away_pts": 4.1, "margin": 0.5, "total": 8.7, "steps": [],
            "starters": {"home": {"id": "1", "name": "A", "known": True, "runs": -0.2}, "away": None},
            "model_version": "t"}
    forecasts = {"real": {**base, "game_id": "real", "season_type": 2},
                 "spring": {**base, "game_id": "spring", "season_type": 1},
                 "started": {**base, "game_id": "started", "season_type": 2}}
    n = locks.lock([("real", "early"), ("spring", "final"), ("started", "final"), ("missing", "early")],
                   forecasts, TIP - dt.timedelta(hours=1))
    assert n == 2
    real = store.read_jsonl(locks.PREDICTIONS_FILE)
    rehearsal = store.read_jsonl(locks.REHEARSAL_FILE)
    assert [r["game_id"] for r in real] == ["real"] and [r["game_id"] for r in rehearsal] == ["spring"]
    assert real[0]["starters"]["home"]["id"] == "1" and real[0]["starters"]["away"]["id"] is None


def test_due_check_covers_the_lock_window():
    assert due_check.FINAL_CHECK_MINUTES >= locks.FINAL_WINDOW_START_MIN
    assert due_check.EARLY_HOURS == locks.EARLY_LOCK_HOURS


def _state(last, upcoming=(), awaiting=()):
    return {"last_run": last.isoformat(), "upcoming": list(upcoming), "awaiting_results": list(awaiting)}


def test_due_check_rules():
    now = TIP - dt.timedelta(hours=10)
    assert due_check.is_due(None, now)[0]
    assert due_check.is_due(_state(now - dt.timedelta(hours=4)), now)[1] == "periodic refresh"
    up = {"id": "a", "tip": TIP.isoformat(), "tv": True, "early": False, "final": False, "after": None}
    assert due_check.is_due(_state(now - dt.timedelta(minutes=10), [up]), now)[0]  # early lock
    locked = {**up, "early": True}
    assert not due_check.is_due(_state(now - dt.timedelta(minutes=10), [locked]), now)[0]
    soon = TIP - dt.timedelta(minutes=62)
    assert due_check.is_due(_state(soon - dt.timedelta(minutes=10), [locked]), soon)[0]  # final window
    assert not due_check.is_due(_state(soon - dt.timedelta(minutes=10), [{**locked, "tv": False}]), soon)[0]


def test_due_check_doubleheader_and_results():
    g2 = {"id": "g2", "tip": (TIP + dt.timedelta(hours=4)).isoformat(), "tv": False, "early": True, "final": False,
          "after": TIP.isoformat()}
    at = TIP + dt.timedelta(hours=2, minutes=40)
    assert due_check.is_due(_state(at - dt.timedelta(minutes=10), [g2]), at)[0]
    assert not due_check.is_due(_state(at - dt.timedelta(minutes=5), [g2]), at)[0]  # just ran
    assert not due_check.is_due(_state(TIP, [g2]), TIP + dt.timedelta(hours=1))[0]  # game 1 just started

    waiting = [{"id": "x", "tip": TIP.isoformat()}]
    before = TIP + dt.timedelta(hours=2)
    assert not due_check.is_due(_state(before - dt.timedelta(minutes=10), awaiting=waiting), before)[0]
    after = TIP + dt.timedelta(hours=3, minutes=5)
    assert due_check.is_due(_state(TIP + dt.timedelta(hours=2), awaiting=waiting), after)[0]
    assert not due_check.is_due(_state(after - dt.timedelta(minutes=5), awaiting=waiting), after)[0]  # retry later
    assert due_check.is_due(_state(after - dt.timedelta(minutes=25), awaiting=waiting), after)[0]
    gone = TIP + dt.timedelta(hours=10)  # past the back-off: the periodic refresh picks it up
    assert not due_check.is_due(_state(gone - dt.timedelta(minutes=30), awaiting=waiting), gone)[0]
