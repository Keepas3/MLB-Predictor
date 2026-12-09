"""End to end on a small synthetic league: replay -> forecasts -> locks -> grade -> export, no network."""

import datetime as dt
import json

import numpy as np
import pandas as pd
from test_model import TEAMS, synthetic

from mlb_predictor import config, store
from mlb_predictor.export import site
from mlb_predictor.ingest import espn
from mlb_predictor.live import Availability, forecast_upcoming
from mlb_predictor.model.engine import replay
from mlb_predictor.model.predict import ModelParams
from mlb_predictor.tracking import locks


def _upcoming(day: dt.date, gid: str, h: str, a: str, sp=(None, None), season_type=2, hour=23):
    row = {c: None for c in store.GAME_COLUMNS}
    row.update(game_id=gid, season=day.year, season_type=season_type, date=day.isoformat(),
               tip_utc=f"{day.isoformat()}T{hour}:05:00+00:00", time_valid=True, state="pre", completed=False,
               status="scheduled", home_id=h, away_id=a, neutral=False, venue_id=f"v{h}", venue=f"Park {h}",
               home_sp=sp[0], away_sp=sp[1], home_sp_name=sp[0] and f"Name {sp[0]}", away_sp_name=sp[1] and f"Name {sp[1]}",
               has_box=False)
    return row


def _leagues():
    abbr = {t: config.teams()[t].abbr for t in TEAMS}
    def row(t, w, l):
        return {"abbr": abbr[t], "name": config.teams()[t].name, "wins": str(w), "losses": str(l), "pct": "", "gb": "-"}
    al = {"name": "American League", "abbr": "AL", "divisions": [
        {"name": "American League East", "teams": [row(TEAMS[0], 30, 20), row(TEAMS[1], 28, 22), row(TEAMS[2], 20, 30)]},
        {"name": "American League West", "teams": [row(TEAMS[3], 26, 24), row(TEAMS[4], 27, 23)]}]}
    nl = {"name": "National League", "abbr": "NL", "divisions": [
        {"name": "National League East", "teams": [row(t, 25, 25) for t in TEAMS[5:]]}]}
    return [al, nl]


def test_replay_forecast_lock_export(monkeypatch, no_network):
    rng = np.random.default_rng(3)
    games, lines, _, _ = synthetic(rng, days=40)
    last = dt.date.fromisoformat(games["date"].max())
    nxt = last + dt.timedelta(days=1)
    ace = f"{TEAMS[0]}-sp0"
    extra = [
        _upcoming(nxt, "up0", TEAMS[0], TEAMS[1], (ace, None)),  # home ace, away starter not announced
        _upcoming(nxt, "up1", TEAMS[2], TEAMS[3], (f"{TEAMS[2]}-sp3", "brand-new")),
        _upcoming(nxt, "pp", TEAMS[4], TEAMS[5], hour=17),  # will be postponed after its lock
        _upcoming(nxt, "spring", TEAMS[6], TEAMS[7], season_type=1, hour=18),
    ]
    games = pd.concat([games, pd.DataFrame(extra)[store.GAME_COLUMNS]], ignore_index=True)

    params = ModelParams()
    history = {}
    state, records = replay(games, params.rating, params.pitcher, lines, history=history, history_season=2025,
                            collect_from=2025)
    assert len(history) == 40 and len(records) == 200
    ratings = state.ratings.solve()
    upcoming = games[games["state"] == "pre"]
    forecasts = forecast_upcoming(state, upcoming, params)
    f = forecasts["up0"]
    assert 0 < f["p_home"] < 1
    assert f["starters"]["home"]["known"] and f["starters"]["home"]["runs"] < 0  # the ace helps the home side
    assert not f["starters"]["away"]["known"] and f["starters"]["away"]["runs"] == 0
    assert abs(sum(s["margin"] for s in f["steps"]) - f["margin"]) < 0.05
    assert forecasts["up1"]["starters"]["away"]["value"] == params.pitcher.newcomer  # nobody knows him yet
    assert forecasts["spring"]["season_type"] == 1

    def summary(game_id, ttl_seconds=None):
        return {"header": {"competitions": [{"status": {"type": {"state": "pre", "name": "STATUS_SCHEDULED"}},
                                              "competitors": []}]},
                "pickcenter": [{"provider": {"name": "DraftKings"}, "overUnder": 8.5,
                                "homeTeamOdds": {"moneyLine": -150}, "awayTeamOdds": {"moneyLine": 130}}]}
    monkeypatch.setattr(espn, "summary", summary)
    tip = dt.datetime.fromisoformat(f["tip_utc"])
    now = tip - dt.timedelta(minutes=30)
    due = locks.due_locks(games, [], tip - dt.timedelta(hours=10))
    assert sorted(due) == [("pp", "early"), ("spring", "early"), ("up0", "early"), ("up1", "early")]
    assert locks.lock(due, forecasts, tip - dt.timedelta(hours=10)) == 4
    predictions = store.read_jsonl(locks.PREDICTIONS_FILE)
    rehearsal = store.read_jsonl(locks.REHEARSAL_FILE)
    assert len(predictions) == 3 and len(rehearsal) == 1
    assert predictions[0]["benchmarks"]["market_p_home"] is not None

    # the games are played: up0 home win (with a different away starter than forecast), pp postponed,
    # the spring game finished
    games.loc[games["game_id"] == "up0", ["state", "completed", "status", "home_pts", "away_pts", "has_box", "away_sp"]] = \
        ["post", True, "final", 5, 2, True, f"{TEAMS[1]}-sp2"]
    games.loc[games["game_id"] == "pp", ["state", "status"]] = ["post", "postponed"]
    games.loc[games["game_id"] == "spring", ["state", "completed", "status", "home_pts", "away_pts"]] = \
        ["post", True, "final", 3, 4]

    digest = site.export(games, state, forecasts, predictions, params, Availability({}, {}), history, now,
                         past_standings={2025: _leagues()}, season=2025, rehearsal=rehearsal,
                         backtest_records=records, pitching=lines, ratings=ratings)
    root = config.SITE_DATA_DIR
    assert len(digest) == 16
    meta = json.loads((root / "meta.json").read_text(encoding="utf-8"))
    assert meta["season"] == 2025 and meta["content_hash"] == digest

    day = json.loads((root / f"days/{nxt.isoformat()}.json").read_text(encoding="utf-8"))
    by_id = {g["id"]: g for g in day["games"]}
    assert by_id["up0"]["forecast"]["source"] == "locked-early" and by_id["up0"]["grade"]["correct"] is (f["p_home"] > 0.5)
    assert by_id["pp"]["postponed"] and by_id["pp"]["home_pts"] is None
    assert by_id["spring"]["label"] == "Spring training" and by_id["spring"]["forecast"]["source"] == "rehearsal-early"
    assert by_id["up1"]["forecast"]["source"] == "live"
    first = json.loads((root / f"days/{games['date'].min()}.json").read_text(encoding="utf-8"))
    assert first["games"][0]["forecast"]["source"] == "backtest" and "grade" in first["games"][0]

    track = json.loads((root / "track-record.json").read_text(encoding="utf-8"))
    assert track["summary"]["n"] == 1 and track["summary"]["void"] == 1 and track["summary"]["starter_changed"] == 1
    assert track["rehearsal"]["summary"]["n"] == 1
    assert (root / "predictions-2025.csv").exists()

    standings = json.loads((root / "standings.json").read_text(encoding="utf-8"))
    al = standings["leagues"][0]
    assert al["divisions"][0]["short"] == "East"
    assert [r["abbr"] for r in al["wild_card"]][:1] == [config.teams()[TEAMS[1]].abbr]

    starters = json.loads((root / "starters.json").read_text(encoding="utf-8"))["pitchers"]
    assert starters[0]["id"].endswith("sp0") and starters[0]["value"] < 0  # an ace on top
    team = json.loads((root / f"teams/{config.teams()[TEAMS[0]].abbr}.json").read_text(encoding="utf-8"))
    assert len(team["rotation"]) == 5 and team["park"]["venue"] == f"Park {TEAMS[0]}"
    ratings_json = json.loads((root / "ratings.json").read_text(encoding="utf-8"))
    assert len(ratings_json["teams"]) == 30 and ratings_json["teams"][0]["rank"] == 1
    game = json.loads((root / "games/up1.json").read_text(encoding="utf-8"))
    assert game["current"]["starters"]["home"]["name"] == f"Name {TEAMS[2]}-sp3"


def test_wild_card_and_postseason_helpers():
    league = {"divisions": [
        {"teams": [{"abbr": "A", "wins": 95, "losses": 67}, {"abbr": "B", "wins": 90, "losses": 72}]},
        {"teams": [{"abbr": "C", "wins": 88, "losses": 74}, {"abbr": "D", "wins": 87, "losses": 75}]},
        {"teams": [{"abbr": "E", "wins": 80, "losses": 82}, {"abbr": "F", "wins": 85, "losses": 77}]},
    ]}
    race = site.wild_card(league, spots=2)
    assert [r["abbr"] for r in race] == ["B", "D", "E"]
    assert race[0]["wc_gb"] == -10 and race[1]["wc_gb"] == -7 and race[2]["wc_gb"] == 7

    assert site.postseason_round("ALDS - Game 3") == (2, "Division Series")
    assert site.postseason_round("NLWC - Game 1") == (1, "Wild Card")
    assert site.postseason_round("World Series - Game 7") == (4, "World Series")
    assert site.postseason_round("ALCS - Game 4 Rain - Makeup on Oct 18") == (3, "Championship Series")
    assert site.postseason_round("AL Wild Card Game") == (1, "Wild Card")
    assert site.postseason_round(None) is None


def test_display_season_and_phase():
    rows = []
    for gid, season, st, date in (("a", 2026, 2, "2026-09-27"), ("b", 2026, 3, "2026-10-28"),
                                  ("c", 2027, 1, "2027-02-19"), ("d", 2027, 2, "2027-03-24")):
        row = {c: None for c in store.GAME_COLUMNS}
        row.update(game_id=gid, season=season, season_type=st, date=date)
        rows.append(row)
    games = pd.DataFrame(rows)
    assert site.display_season(games, dt.date(2026, 12, 7)) == 2026
    assert site.display_season(games, dt.date(2027, 3, 1)) == 2026  # spring: last season until Opening Day
    assert site.display_season(games, dt.date(2027, 3, 24)) == 2027
    assert site.phase(games, dt.date(2026, 12, 7)) == "offseason"
    assert site.phase(games, dt.date(2027, 2, 20)) == "spring"
    assert site.phase(games, dt.date(2027, 3, 10)) == "preseason"
    assert site.phase(games, dt.date(2026, 10, 27)) == "postseason"
