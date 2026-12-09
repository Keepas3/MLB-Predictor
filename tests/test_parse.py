"""Parsers against recorded MLB responses (tests/fixtures, slimmed the way espn.py caches them)."""

import datetime as dt

from conftest import load_fixture

from mlb_predictor.ingest import parse


def test_scoreboard_row_extra_innings():
    rows = parse.parse_scoreboard(load_fixture("scoreboard_20260328.json"))
    assert len(rows) == 15 and all(r["season"] == 2026 and r["season_type"] == 2 for r in rows)
    g = next(r for r in rows if r["game_id"] == "401814716")  # TB at STL, won in the 10th
    assert (g["home_id"], g["away_id"]) == ("24", "30")
    assert (g["home_pts"], g["away_pts"]) == (6, 5) and g["innings"] == 10 and g["status"] == "final"
    # the ratings use the nine regulation innings only: tied 4-4 after nine
    assert (g["home_r9"], g["away_r9"], g["home_ib"], g["away_ib"]) == (4, 4, 9, 9)
    assert (g["home_sp_name"], g["away_sp_name"]) == ("Michael McGreevy", "Joe Boyle")
    assert g["venue_id"] == "87" and not g["neutral"] and g["time_valid"]
    assert g["date"] == "2026-03-28" and g["tip_utc"] == "2026-03-28T18:15:00+00:00"


def test_home_team_not_batting_in_the_ninth():
    rows = parse.parse_scoreboard(load_fixture("scoreboard_20260328.json"))
    g = next(r for r in rows if r["game_id"] == "401814717")  # WSH at CHC, 10-2
    assert g["home_ib"] == 8 and g["away_ib"] == 9 and g["home_r9"] == 10


def test_doubleheader_and_postponement():
    rows = {r["game_id"]: r for r in parse.parse_scoreboard(load_fixture("scoreboard_20250406.json"))}
    postponed = rows["401695039"]
    assert postponed["status"] == "postponed" and not postponed["completed"] and postponed["home_pts"] is None
    # the makeup of April 5 is a new event, game 1 of a doubleheader
    assert rows["401766602"]["dh"] == 1 and rows["401695041"]["dh"] == 2
    assert rows["401766602"]["completed"] and rows["401695041"]["home_ib"] == 8


def test_seven_inning_doubleheaders_of_2020():
    rows = {r["game_id"]: r for r in parse.parse_scoreboard(load_fixture("scoreboard_20200808.json"))}
    g1, g2 = rows["401225896"], rows["401233576"]
    assert g1["sched_innings"] == g2["sched_innings"] == 7
    assert (g1["home_ib"], g1["away_ib"]) == (7, 7) and (g2["home_ib"], g2["away_ib"]) == (6, 7)
    assert all(r["sched_innings"] == 9 for r in rows.values() if not r["dh"])


def test_neutral_site_and_utc_date():
    rows = parse.parse_scoreboard(load_fixture("scoreboard_20250318.json"))
    tokyo = next(r for r in rows if r["game_id"] == "401694907")
    assert tokyo["neutral"] and tokyo["venue"] == "Tokyo Dome"
    assert tokyo["date"] == "2025-03-18"  # 6:10 a.m. Eastern


def test_unset_start_times_and_missing_probables():
    rows = {r["game_id"]: r for r in parse.parse_scoreboard(load_fixture("scoreboard_20270401.json"))}
    assert all(r["state"] == "pre" and r["home_sp"] is None for r in rows.values())
    unset = rows["401893857"]  # no start time yet: a placeholder at midnight Eastern
    assert not unset["time_valid"] and unset["tip_utc"] == "2027-04-01T04:00:00+00:00"
    assert rows["401893862"]["time_valid"] and rows["401893862"]["tip_utc"] == "2027-04-01T17:35:00+00:00"


def test_spring_training_only_on_request():
    data = load_fixture("scoreboard_20250318.json")
    assert all(r["season_type"] in (2, 3) for r in parse.parse_scoreboard(data))
    assert all(r["season_type"] == 1 for r in parse.parse_scoreboard(data, season_types=(1,)))


def test_game_days_skip_listed_off_days():
    days = parse.game_days(load_fixture("scoreboard_20260328.json"))
    assert dt.date(2026, 7, 13) not in days and dt.date(2026, 7, 14) in days  # All-Star break
    assert days[0] > dt.date(2026, 2, 19) and dt.date(2026, 3, 28) in days


def test_outs_from_innings_pitched():
    assert parse.outs_from_ip("6.1") == 19 and parse.outs_from_ip("0.2") == 2 and parse.outs_from_ip("9.0") == 27
    assert parse.outs_from_ip("") is None


def test_pitching_lines():
    rows = parse.parse_pitching(load_fixture("summary_401815289.json"), "401815289", "2026-05-10")
    starters = [r for r in rows if r["starter"]]
    assert [(r["team_id"], r["name"]) for r in starters] == [("20", "Cade Cavalli"), ("28", "Sandy Alcantara")]
    cavalli = starters[0]
    assert (cavalli["outs"], cavalli["er"], cavalli["pc"], cavalli["st"], cavalli["throws"]) == (17, 2, 95, 58, "R")
    assert sum(r["team_id"] == "20" for r in rows) == 5


def test_batting_lines():
    rows = parse.parse_batting(load_fixture("summary_401815289.json"), "401815289", "2026-05-10")
    first = rows[0]
    assert (first["name"], first["pos"], first["bat_order"], first["starter"]) == ("James Wood", "RF", 1, True)
    assert (first["ab"], first["h"]) == (4, 1)


def test_market_and_espn():
    summary = load_fixture("summary_401815289.json")
    m = parse.market_from_pickcenter(summary)  # DraftKings close: MIA -137, WSH +114
    assert m["market_provider"] == "DraftKings" and (m["ml_home"], m["ml_away"]) == (-137, 114)
    assert abs(m["market_p_home"] - 0.553) < 1e-3 and m["market_total"] == 8.5
    old = parse.market_from_pickcenter(load_fixture("summary_401225922.json"))
    assert old["market_provider"] == "consensus" and 0.5 < old["market_p_home"] < 0.65
    books = parse.market_from_core_odds(load_fixture("odds_401568712.json"))
    assert books["market_provider"] == "median of 10 books"  # live feeds dropped
    assert 0.55 < books["market_p_home"] < 0.63
    assert parse.espn_projection(load_fixture("predictor_401815289.json"), "28") == 0.5285
    assert parse.espn_projection(load_fixture("predictor_401075716.json"), "30") is None  # 2019: not supported
    assert parse.summary_probables(summary) == {"home": "35241", "away": "4308037"}


def test_no_vig_rejects_in_play_prices():
    assert parse.no_vig(-150, 130) is not None
    assert parse.no_vig(1600, -150) is None and parse.no_vig(None, 120) is None


def test_injuries_and_standings():
    injuries = parse.parse_injury_list(load_fixture("injuries.json"))
    assert len(injuries) == 148 and all(i["athlete_id"] for i in injuries)
    lawlar = next(i for i in injuries if i["name"] == "Jordan Lawlar")
    assert lawlar["injury"] == "Right Elbow Surgery" and lawlar["status"] == "Out"
    leagues = parse.parse_standings(load_fixture("standings.json"))
    assert [lg["abbr"] for lg in leagues] == ["AL", "NL"]
    assert sum(len(d["teams"]) for lg in leagues for d in lg["divisions"]) == 30
    east = leagues[0]["divisions"][0]
    assert east["teams"][0]["abbr"] == "TB" and east["teams"][0]["gb"] == "-"
    assert all(int(a["wins"]) >= int(b["wins"]) for a, b in zip(east["teams"], east["teams"][1:]))
