"""Team ratings, park factors and the starter layer on synthetic data with known answers."""

import datetime as dt

import numpy as np
import pandas as pd

from mlb_predictor import config
from mlb_predictor.model.engine import ReplayState, new_state, replay
from mlb_predictor.model.pitchers import PitcherParams, PitcherState
from mlb_predictor.model.predict import ModelParams, combine, record_forecast
from mlb_predictor.model.ratings import ParkState, RatingParams, per_nine
from mlb_predictor.store import GAME_COLUMNS, PITCHING_COLUMNS

TEAMS = sorted(config.teams())[:10]


def synthetic(rng, days=120, hitter_park=None, aces=True):
    """Ten teams with known offense/defense, five starters each (starter 0 an ace if `aces`)."""
    off = dict(zip(TEAMS, rng.normal(0, 0.6, len(TEAMS))))
    deff = dict(zip(TEAMS, rng.normal(0, 0.6, len(TEAMS))))
    games, lines = [], []
    start = dt.date(2025, 4, 1)
    turn = dict.fromkeys(TEAMS, 0)
    for d in range(days):
        day = start + dt.timedelta(days=d)
        order = rng.permutation(TEAMS)
        for k in range(5):
            h, a = str(order[2 * k]), str(order[2 * k + 1])
            gid = f"g{d}-{k}"
            sp = {}
            for t in (h, a):
                sp[t] = turn[t] % 5
                turn[t] += 1
            park = 1.3 if hitter_park and h == hitter_park else 1.0
            lam_h = park * (4.4 + 0.12 + off[h] - deff[a] - (1.2 if aces and sp[a] == 0 else 0.0))
            lam_a = park * (4.4 - 0.12 + off[a] - deff[h] - (1.2 if aces and sp[h] == 0 else 0.0))
            hr, ar = int(rng.poisson(max(lam_h, 0.5))), int(rng.poisson(max(lam_a, 0.5)))
            if hr == ar:
                hr += 1  # no ties: an extra-inning run
            row = {c: None for c in GAME_COLUMNS}
            row.update(game_id=gid, season=2025, season_type=2, date=day.isoformat(),
                       tip_utc=f"{day.isoformat()}T23:05:00+00:00", time_valid=True, state="post", completed=True,
                       status="final", home_id=h, away_id=a, home_pts=hr, away_pts=ar, innings=9, sched_innings=9,
                       home_r9=hr, away_r9=ar, home_ib=9, away_ib=9, neutral=False, venue_id=f"v{h}",
                       venue=f"Park {h}", home_sp=f"{h}-sp{sp[h]}", away_sp=f"{a}-sp{sp[a]}",
                       home_sp_name=f"P{h}{sp[h]}", away_sp_name=f"P{a}{sp[a]}", has_box=True)
            games.append(row)
            for t, opp_runs in ((h, ar), (a, hr)):
                ace = aces and sp[t] == 0
                lines.append({"game_id": gid, "date": day.isoformat(), "team_id": t, "athlete_id": f"{t}-sp{sp[t]}",
                              "name": f"P{t}{sp[t]}", "throws": "R", "starter": True, "order": 0, "outs": 18,
                              "h": 6, "r": max(opp_runs - 1, 0), "er": max(opp_runs - 1, 0),
                              "bb": 1 if ace else 3, "k": 9 if ace else 4, "hr": 0 if ace else 1, "pc": 95, "st": 60})
                lines.append({"game_id": gid, "date": day.isoformat(), "team_id": t, "athlete_id": f"{t}-rp",
                              "name": f"R{t}", "throws": "L", "starter": False, "order": 1, "outs": 9,
                              "h": 2, "r": 1 if opp_runs else 0, "er": 1 if opp_runs else 0, "bb": 1, "k": 3, "hr": 0,
                              "pc": 40, "st": 25})
    return pd.DataFrame(games)[GAME_COLUMNS], pd.DataFrame(lines).reindex(columns=PITCHING_COLUMNS), off, deff


def test_per_nine_scales_short_games():
    assert per_nine(4, 9) == (4.0, 1.0)
    r, w = per_nine(3, 8)  # home team didn't bat in the ninth
    assert abs(r - 3.375) < 1e-9 and abs(w - 8 / 9) < 1e-9
    r, w = per_nine(2, 7)  # 2020-21 seven-inning doubleheader
    assert abs(r - 18 / 7) < 1e-9


def test_ratings_recover_known_teams():
    rng = np.random.default_rng(7)
    games, lines, off, deff = synthetic(rng, aces=False)
    state, records = replay(games, RatingParams(), PitcherParams(), lines)
    ratings = state.ratings.solve()
    true_net = np.array([off[t] + deff[t] for t in TEAMS])
    fit_net = np.array([ratings.team(t).net for t in TEAMS])
    assert np.corrcoef(true_net, fit_net)[0, 1] > 0.85
    assert 0.0 < ratings.home < 0.6
    assert len(records) == len(games)


def test_hitter_park_gets_a_factor_above_one():
    rng = np.random.default_rng(11)
    games, lines, _, _ = synthetic(rng, days=160, hitter_park=TEAMS[0], aces=False)
    state, _ = replay(games, RatingParams(), PitcherParams(), lines)
    day = dt.date(2025, 9, 10).toordinal()
    assert state.parks.factor(f"v{TEAMS[0]}", day) > 1.08
    others = [state.parks.factor(f"v{t}", day) for t in TEAMS[1:]]
    assert all(0.9 < f < 1.08 for f in others)
    assert state.parks.factor(f"v{TEAMS[0]}", day, neutral=True) == 1.0
    assert ParkState(RatingParams()).factor("unknown", day) == 1.0


def test_aces_are_found_and_lower_the_other_teams_runs():
    rng = np.random.default_rng(5)
    games, lines, _, _ = synthetic(rng, days=150)
    state, records = replay(games, RatingParams(), PitcherParams(), lines)
    day = dt.date(2025, 9, 1).toordinal()
    team = TEAMS[0]
    ace = state.pitchers.view(team, f"{team}-sp0", None, day, 2025)
    other = state.pitchers.view(team, f"{team}-sp3", None, day, 2025)
    assert ace.v_fip < other.v_fip and ace.v_ra < other.v_ra
    assert ace.deltas()[0] < 0 < other.deltas()[0]  # better / worse than his rotation's average
    assert 15 < ace.exp_outs < 21
    unknown = state.pitchers.view(team, None, None, day, 2025)
    assert unknown.deltas() == (0.0, 0.0) and not unknown.known  # no starter listed: the usual rotation
    newcomer = state.pitchers.view(team, "nobody", "Call Up", day, 2025)
    assert newcomer.known and newcomer.v_fip == PitcherParams().newcomer
    # the backtest's regression finds the starter effect
    from mlb_predictor.eval import backtest
    df = backtest.frame(records)
    late = df[df["date"] >= "2025-06-01"]
    fit = backtest.fit_starter(late, resamples=20)
    # (in this toy league the two features are nearly collinear, so judge the fitted effect, not each k)
    effect = fit["k_fip"] * late["asp_fip"] + fit["k_ra"] * late["asp_ra"]
    away_ace = late["game_id"].isin(games[games["away_sp"].str.endswith("sp0")]["game_id"])
    assert effect[away_ace].mean() < -0.4
    assert abs(effect[~away_ace].mean()) < 0.3


def test_combine_breakdown_adds_up_and_matches_record_forecast():
    rng = np.random.default_rng(2)
    games, lines, _, _ = synthetic(rng, days=60)
    params = ModelParams()
    state, records = replay(games, params.rating, params.pitcher, lines)
    g = games.iloc[-1]
    day = dt.date.fromisoformat(g["date"])
    fresh: ReplayState = new_state(params.rating, params.pitcher)
    assert fresh.ratings.solve().mu > 0  # an empty state still forecasts
    # rebuild the morning of the last day and compare with the replay's record of that game
    state2, _ = replay(games[games["date"] < g["date"]], params.rating, params.pitcher, lines)
    ratings = state2.ratings_on(day, 2025)
    m = state2.matchup(next(games.iloc[[-1]].itertuples(index=False)), day, 2025, ratings)
    result = combine(params, m)
    assert abs(sum(s["margin"] for s in result["steps"]) - result["margin"]) < 1e-6
    assert abs(sum(s["total"] for s in result["steps"]) - result["total"]) < 1e-6
    rec = next(r for r in records if r["game_id"] == g["game_id"])
    same = record_forecast(params, rec)
    assert abs(same["p_home"] - result["p_home"]) < 1e-9 and abs(same["total"] - result["total"]) < 1e-9


def test_records_count_regular_season_only():
    rng = np.random.default_rng(1)
    games, lines, _, _ = synthetic(rng, days=20, aces=False)
    post = games.iloc[[0]].copy()
    post["game_id"], post["season_type"], post["date"] = "post1", 3, "2025-10-05"
    games = pd.concat([games, post])
    spring = games.iloc[[1]].copy()
    spring["game_id"], spring["season_type"], spring["date"] = "spring1", 1, "2025-03-01"
    games = pd.concat([games, spring])
    state, records = replay(games, RatingParams(), PitcherParams(), lines)
    total = sum(sum(state.record_of(2025, t)[:2]) for t in TEAMS)
    assert total == 2 * 100  # 20 days x 5 games, both teams; the postseason game isn't in it
    assert "post1" in {r["game_id"] for r in records} and "spring1" not in {r["game_id"] for r in records}


def test_pitcher_state_decays_toward_the_prior():
    ps = PitcherState(PitcherParams(), rating_xi=0.004, season_carry=0.5)
    day = dt.date(2024, 6, 1).toordinal()
    for i in range(10):
        ps.add_line(day + 5 * i, 2024, "1", "ace", "Ace", "R", True, 21, 0, 1, 10, 0, 4.5)
    early = ps.value("ace", day + 50)
    later = ps.value("ace", day + 50 + 3 * 365)
    prior = PitcherParams().newcomer
    assert early[0] < later[0] < prior + 1e-9
