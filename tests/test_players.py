"""Box-score fields behind the player pages (decisions, season rates) and the totals export/players.py builds."""

import pandas as pd
from conftest import load_fixture

from mlb_predictor.export import players
from mlb_predictor.ingest import parse


def test_pitching_decisions_from_notes():
    note = lambda text: [{"type": "pitchingDecision", "text": text}]  # noqa: E731
    assert [parse.decision(note(t)) for t in ("W, 4-2", "L, 2-1", "S, 31", "H, 12", "BS, 3", "SV, 9", "HLD, 1")] == [
        "W", "L", "S", "H", "BS", "S", "H"]
    assert parse.decision(None) is None and parse.decision([]) is None
    assert parse.decision([{"type": "other", "text": "W, 1-0"}]) is None
    assert parse.decision(note("Wild pitch")) is None  # a word starting with W is not a win


def test_box_score_lines_carry_decisions_and_season_rates():
    summary = load_fixture("summary_401815289.json")
    pitching = {r["name"]: r for r in parse.parse_pitching(summary, "401815289", "2026-05-10")}
    assert {n: r["dec"] for n, r in pitching.items() if r["dec"]} == {
        "Gus Varland": "L", "Calvin Faucher": "W", "Andrew Nardi": "H", "Josh Ekness": "S"}
    assert pitching["Cade Cavalli"]["era"] == 4.02  # ESPN's season ERA through this game
    wood = parse.parse_batting(summary, "401815289", "2026-05-10")[0]
    assert (wood["avg"], wood["obp"], wood["slg"]) == (0.244, 0.392, 0.526)


def _bat(aid, season, st, ab, h, bb, avg=None, obp=None, slg=None, **kw):
    return {"athlete_id": aid, "season": season, "season_type": st, "ab": ab, "r": kw.get("r", 0), "h": h,
            "rbi": kw.get("rbi", 0), "hr": kw.get("hr", 0), "bb": bb, "k": kw.get("k", 0), "avg": avg, "obp": obp, "slg": slg}


def test_batting_totals_take_espns_season_rates_and_work_out_the_postseason():
    lines = pd.DataFrame([
        _bat("1", 2026, 2, 4, 1, 0, 0.250, 0.250, 0.500, hr=1),
        _bat("1", 2026, 2, 3, 2, 1, 0.429, 0.500, 0.714),  # his last regular-season game: the rates to show
        _bat("1", 2026, 3, 4, 2, 0),
        _bat("1", 2026, 3, 3, 0, 1),
    ])
    tot = players.batting_totals(lines)
    reg, post = tot[("1", 2026, 2)], tot[("1", 2026, 3)]
    assert reg["g"] == 2 and reg["ab"] == 7 and reg["h"] == 3 and reg["hr"] == 1 and reg["pa"] == 8
    assert (reg["avg"], reg["obp"], reg["slg"], reg["ops"]) == (0.429, 0.5, 0.714, 1.214)
    assert post["avg"] == round(2 / 7, 3) and post["obp"] == round(3 / 8, 3)
    assert "slg" not in post and "ops" not in post  # no doubles or triples in the lines: SLG can't be worked out
    assert "rbi" not in reg  # zero counts are left out of the JSON


def test_pitching_totals_add_up_innings_decisions_and_rates():
    def line(outs, er, h, bb, k, starter, dec):
        return {"athlete_id": "9", "season": 2026, "season_type": 2, "outs": outs, "h": h, "r": er, "er": er, "bb": bb,
                "k": k, "hr": 0, "pc": 90, "starter": starter, "dec": dec}
    lines = pd.DataFrame([line(19, 2, 5, 1, 7, True, "W"), line(18, 3, 6, 2, 5, True, "L"), line(3, 0, 0, 0, 2, False, None)])
    t = players.pitching_totals(lines)[("9", 2026, 2)]
    assert (t["g"], t["gs"], t["outs"], t["ip"]) == (3, 2, 40, "13.1")
    assert (t["w"], t["l"]) == (1, 1) and "sv" not in t
    assert t["era"] == round(5 * 9 / (40 / 3), 2) and t["whip"] == round(14 / (40 / 3), 2) and t["k9"] == round(14 * 9 / (40 / 3), 1)


def test_innings_text():
    assert players._ip_text(19) == "6.1" and players._ip_text(0) == "0.0" and players._ip_text(27) == "9.0"
