"""Write the JSON files the website reads (config.SITE_DATA_DIR).

    meta.json                 generated time, season shown, phase, model summary, backtest headline
    days/index.json           every date with games (the season shown, plus the next one as far as synced)
    days/YYYY-MM-DD.json      that day's games: status, score, starters, forecast / locked forecast, grade
    games/{id}.json           every game in days/: breakdown, starters, benchmarks, injuries, result
    teams/{ABBR}.json         one team: rating, rating history, park, rotation, roster, injured list, schedule
    ratings.json              power ratings, best first, with each team's park factor
    starters.json             every pitcher who started in the season shown: line and model value
    standings.json            standings by league and division (ESPN), wild-card race, form and next game
    track-record.json         graded locked forecasts vs benchmarks; the spring rehearsal apart
    predictions-{season}.csv  every locked forecast, for download
    seasons/index.json        every season on file, newest first, with its first and last game date
    seasons/{season}/         a finished season: games.json (every result) and standings.json
                              (final, with each team's postseason finish)

Finished games with no lock (everything before the site went live) carry the forecast the
model made for them walking forward through history, marked "backtest": it was computed
afterwards, from games before that day only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import math
import shutil
import time
from pathlib import Path

import pandas as pd

from mlb_predictor import config
from mlb_predictor.export.players import export_players
from mlb_predictor.ingest import espn, parse
from mlb_predictor.model.engine import ReplayState, record_text
from mlb_predictor.model.predict import ModelParams, record_forecast
from mlb_predictor.tracking import grade
from mlb_predictor.tracking import locks as lock_rules

log = logging.getLogger(__name__)

SPRING, REGULAR, POSTSEASON = 1, 2, 3
WILD_CARDS = 3  # per league since 2022 (2 in 2015-2019 and 2021; 2020 had an 8-team bracket)
FORM_GAMES = 10


def _abbr(team_id: str) -> str:
    t = config.teams().get(str(team_id))
    return t.abbr if t else str(team_id)


# per export folder: relative path -> sha256 of what was written, so the content hash needn't re-read
# thousands of files (slow on Windows)
_WRITTEN: dict[Path, dict[str, bytes]] = {}


def _write(root: Path, rel: str, data) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=_default).encode("utf-8")
    path.write_bytes(raw)
    _WRITTEN.setdefault(root, {})[Path(rel).as_posix()] = hashlib.sha256(raw).digest()


def _default(o):
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    raise TypeError(type(o))


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _int(v):
    f = _num(v)
    return None if f is None else int(round(f))


def _str(v) -> str | None:
    if v is None or (isinstance(v, float) and v != v) or v == "":
        return None
    text = str(v)
    return text[:-2] if text.endswith(".0") and text[:-2].isdigit() else text


def _r(v, digits: int = 2):
    f = _num(v)
    return None if f is None else round(f, digits)


def team_json(t: config.Team) -> dict:
    return {"id": t.id, "abbr": t.abbr, "name": t.name, "short": t.short_name, "location": t.location,
            "color": t.color, "alt_color": t.alt_color, "league": t.league, "division": t.division}


# --- which season the site shows, and what part of it we are in ---------------------------


def display_season(games: pd.DataFrame, today: dt.date) -> int:
    """The latest season whose regular season has started (the previous one until Opening Day)."""
    st = pd.to_numeric(games["season_type"], errors="coerce")
    started = games[st.isin([REGULAR, POSTSEASON]) & (games["date"] <= today.isoformat())]
    if started.empty:
        return config.season_of(today)
    return int(pd.to_numeric(started["season"]).max())


def phase(games: pd.DataFrame, today: dt.date) -> str:
    """'spring', 'regular', 'postseason', 'preseason' (Opening Day within 45 days) or 'offseason'."""
    st = pd.to_numeric(games["season_type"], errors="coerce")
    window = (games["date"] >= (today - dt.timedelta(days=3)).isoformat()) & (
        games["date"] <= (today + dt.timedelta(days=3)).isoformat())
    for kind, name in ((POSTSEASON, "postseason"), (REGULAR, "regular"), (SPRING, "spring")):
        if (window & (st == kind)).any():
            return name
    upcoming = games[(st == REGULAR) & (games["date"] > today.isoformat())]
    soon = (today + dt.timedelta(days=45)).isoformat()
    return "preseason" if not upcoming.empty and upcoming["date"].min() <= soon else "offseason"


def _label(g) -> str | None:
    """'Spring training', 'ALDS - Game 3', 'Doubleheader - Game 2', or None for an ordinary game."""
    if _int(g.season_type) == SPRING:
        return "Spring training"
    return g.note if isinstance(g.note, str) and g.note else None


def _postponed(g) -> bool:
    status = str(g.status or "")
    return any(w in status for w in ("postponed", "canceled", "cancelled", "suspended")) or (
        g.state == "post" and not bool(g.completed))


# --- the export ------------------------------------------------------------------------------


def export(
    games: pd.DataFrame,
    state: ReplayState,
    forecasts: dict[str, dict],
    predictions: list[dict],
    params: ModelParams,
    availability,
    history: dict[str, dict[str, float]],
    now: dt.datetime,
    out_dir: Path | None = None,
    past_standings: dict[int, list[dict]] | None = None,
    season: int | None = None,
    rehearsal: list[dict] | None = None,
    backtest_records: list[dict] | None = None,
    pitching: pd.DataFrame | None = None,
    ratings=None,
    spring_starts: str | None = None,
    batting: pd.DataFrame | None = None,
    all_pitching: pd.DataFrame | None = None,
) -> str:
    """Write every file; returns a hash of the content (ignoring generated_at).
    `ratings`: the team ratings to show (solved before forecasting moved the state forward)."""
    out_dir = out_dir or config.SITE_DATA_DIR
    tmp = out_dir.with_name(out_dir.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    _WRITTEN[tmp] = {}

    today = config.today_et(now)
    season = season or display_season(games, today)
    rehearsal = rehearsal or []
    season_num = pd.to_numeric(games["season"], errors="coerce")
    franchise = games["home_id"].map(config.is_franchise) & games["away_id"].map(config.is_franchise)
    # the season shown, and later games (spring, the next season) once they are a week away
    soon = (today + dt.timedelta(days=7)).isoformat()
    shown = games[franchise & ((season_num == season) | ((season_num > season) & (games["date"] <= soon)))].copy()
    season_games = games[(season_num == season) & franchise
                         & pd.to_numeric(games["season_type"], errors="coerce").isin([REGULAR, POSTSEASON])]

    locks: dict[str, dict[str, dict]] = {}
    for p in predictions + rehearsal:
        locks.setdefault(p["game_id"], {})[p["basis"]] = p
    graded = grade.graded_rows(predictions, games)
    graded_by_id = graded.set_index("game_id").to_dict("index") if not graded.empty else {}
    graded_rehearsal = grade.graded_rows(rehearsal, games)
    rehearsal_by_id = graded_rehearsal.set_index("game_id").to_dict("index") if not graded_rehearsal.empty else {}
    backtest = {r["game_id"]: r for r in backtest_records or []}

    ratings = ratings or state.ratings.solve()
    ranked = sorted(config.teams().values(), key=lambda t: ratings.team(t.id).net, reverse=True)
    rank = {t.id: i + 1 for i, t in enumerate(ranked)}
    day = (state.last_day or today).toordinal()
    parks = _team_parks(state, season_games if not season_games.empty else shown, day)

    def starter_names(g) -> dict:
        return {side: ({"id": _str(getattr(g, f"{side}_sp")), "name": _str(getattr(g, f"{side}_sp_name"))}
                       if _str(getattr(g, f"{side}_sp")) else None) for side in ("home", "away")}

    def game_summary(g) -> dict:
        lock = locks.get(g.game_id, {})
        locked = lock.get("final") or lock.get("early")
        live = forecasts.get(g.game_id)
        postponed = _postponed(g)
        out = {
            "id": g.game_id,
            "date": g.date,
            "tip": g.tip_utc if isinstance(g.tip_utc, str) else None,
            "time_valid": bool(g.time_valid),
            "state": g.state,
            "detail": g.status_detail if isinstance(g.status_detail, str) else None,
            "type": _int(g.season_type) or REGULAR,
            "label": _label(g),
            "home": _abbr(g.home_id),
            "away": _abbr(g.away_id),
            "home_pts": None if postponed else _num(g.home_pts),
            "away_pts": None if postponed else _num(g.away_pts),
            "innings": _int(g.innings),
            "postponed": postponed,
            "neutral": bool(g.neutral),
            "venue": g.venue if isinstance(g.venue, str) else None,
            "starters": starter_names(g),
            "lock": "final" if "final" in lock else ("early" if "early" in lock else None),
            "has_page": True,
        }
        shown_f, source = None, None
        if g.state == "pre" and live:
            shown_f, source = live, "live"
        elif locked:
            shown_f = locked
            source = ("rehearsal-" if _int(locked.get("season_type")) == SPRING else "locked-") + locked["basis"]
        elif g.game_id in backtest:
            shown_f, source = record_forecast(params, backtest[g.game_id]), "backtest"
        if shown_f:
            out["forecast"] = {k: _r(shown_f[k], 4 if k == "p_home" else 2) for k in ("p_home", "home_pts", "away_pts", "margin", "total")}
            out["forecast"]["source"] = source
        r = graded_by_id.get(g.game_id) or rehearsal_by_id.get(g.game_id)
        if r is not None:
            out["grade"] = {"correct": None if r["correct"] is None or r["correct"] != r["correct"] else bool(r["correct"]),
                            "basis": r["basis"], "rehearsal": g.game_id in rehearsal_by_id,
                            "margin_error": round(r["pred_margin"] - r["margin"], 1),
                            "total_error": round(r["pred_total"] - r["total"], 1)}
        elif source == "backtest" and g.state == "post" and not postponed and _num(g.home_pts) != _num(g.away_pts):
            p = out["forecast"]["p_home"]
            out["grade"] = {"correct": bool((p > 0.5) == (_num(g.home_pts) > _num(g.away_pts))), "basis": "backtest"}
        return out

    # days: every date with games in the season shown and after (spring and the next season)
    day_index = []
    for date_str, day_games in shown.groupby("date"):
        rows = [game_summary(g) for g in day_games.sort_values(["tip_utc", "game_id"]).itertuples(index=False)]
        _write(tmp, f"days/{date_str}.json", {"date": date_str, "games": rows})
        day_index.append({"date": date_str, "games": len(rows), "types": sorted({r["type"] for r in rows}),
                          "season": int(day_games["season"].astype(int).iloc[0])})
    _write(tmp, "days/index.json", {"season": season, "today": today.isoformat(), "days": day_index})

    def record(team_id: str) -> str:
        return record_text(*state.record_of(season, team_id))

    # games (detail)
    for g in shown.itertuples(index=False):
        lock = locks.get(g.game_id, {})
        live = forecasts.get(g.game_id)
        upcoming = g.state == "pre"
        detail = {
            **game_summary(g),
            "venue_city": g.venue_city if isinstance(g.venue_city, str) else None,
            "dh": _int(g.dh),
            "current": live if upcoming else None,
            "locks": lock,
            "teams": {"home": team_json(config.teams()[g.home_id]), "away": team_json(config.teams()[g.away_id])},
            "injuries": {side: _team_injuries(availability, tid) if upcoming else []
                         for side, tid in (("home", g.home_id), ("away", g.away_id))},
            "records": {side: record(tid) for side, tid in (("home", g.home_id), ("away", g.away_id))},
        }
        if g.game_id in backtest and not lock:
            rec = backtest[g.game_id]
            f = record_forecast(params, rec)
            detail["backtest"] = {
                **{k: _r(f[k], 4 if k == "p_home" else 2) for k in ("p_home", "home_pts", "away_pts", "margin", "total")},
                "park": _r(rec["park"], 3),
                "starter_runs": {k: _r(v) for k, v in f["starter_runs"].items()},
                "records": {"home": record_text(*rec["home_record"]), "away": record_text(*rec["away_record"])},
                "market_p_home": _r(rec.get("mkt_p_home"), 4),
                "espn_home": _r(rec.get("espn_home"), 4),
            }
        graded_row = graded_by_id.get(g.game_id) or rehearsal_by_id.get(g.game_id)
        if graded_row is not None:
            detail["graded"] = {k: (None if isinstance(v, float) and v != v else v) for k, v in graded_row.items()}
        _write(tmp, f"games/{g.game_id}.json", detail)

    # starters: every pitcher who started in the season shown
    starters = _starters(state, pitching, season, day, params)
    _write(tmp, "starters.json", {"season": season, "as_of": state.last_day, "pitchers": starters})

    # ratings
    rating_rows = []
    for t in ranked:
        r = ratings.team(t.id)
        w, l, ti = state.record_of(season, t.id)
        park = parks.get(t.id) or {}
        rating_rows.append({"rank": rank[t.id], "abbr": t.abbr, "name": t.name, "net": round(r.net, 2),
                            "off": round(r.off, 2), "def": round(r.deff, 2), "record": record_text(w, l, ti),
                            "win_share": round((w + ti / 2) / (w + l + ti), 3) if w + l + ti else None,
                            "league": t.league, "division": t.division,
                            "park": park.get("factor"), "venue": park.get("venue")})
    _write(tmp, "ratings.json", {"as_of": state.last_day, "season": season, "home_field": round(ratings.home, 2),
                                 "league_runs": round(ratings.mu, 2), "teams": rating_rows})

    # teams
    later = shown[pd.to_numeric(shown["season"], errors="coerce") > season]
    for t in config.teams().values():
        mine = pd.concat([season_games[(season_games["home_id"] == t.id) | (season_games["away_id"] == t.id)],
                          later[(later["home_id"] == t.id) | (later["away_id"] == t.id)]])
        _write(tmp, f"teams/{t.abbr}.json", {
            "team": team_json(t),
            "rank": rank[t.id],
            "rating": next(r for r in rating_rows if r["abbr"] == t.abbr),
            "park": parks.get(t.id),
            "history": [{"date": d, "net": round(v.get(t.id, 0.0), 2)} for d, v in sorted(history.items())],
            "rotation": [s for s in starters if s["team"] == t.abbr],
            "roster": _roster(availability, t.id),
            "injuries": _team_injuries(availability, t.id),
            "schedule": [game_summary(g) for g in mine.sort_values(["date", "tip_utc"]).itertuples(index=False)],
        })

    # finished seasons: results and final standings
    _archive(tmp, games, season, past_standings or {})

    # players: season totals, pages and game logs (batting from 2022 on)
    k_fip, k_ra = params.pitcher.k_fip, params.pitcher.k_ra
    scale = (k_fip + k_ra) or 1.0

    def pitcher_view(athlete_id: str) -> dict | None:
        p = state.pitchers.pitchers.get(str(athlete_id))
        if p is None:
            return None
        v_fip, v_ra = state.pitchers.value(athlete_id, day)
        return {"value": round((k_fip * v_fip + k_ra * v_ra) / scale, 2), "v_fip": round(v_fip, 2), "v_ra": round(v_ra, 2),
                "exp_ip": round(state.pitchers.expected_outs(athlete_id, day) / 3, 1), "starts": p.starts}

    export_players(tmp, _write, batting if batting is not None else pd.DataFrame(),
                   all_pitching if all_pitching is not None else (pitching if pitching is not None else pd.DataFrame()),
                   games, season, availability, pitcher_view)

    # standings, with each team's last ten results and next game
    extras = _form_and_next(season_games, shown, locks, forecasts, today)
    try:
        leagues = (past_standings or {}).get(season) or parse.parse_standings(espn.standings(season=season))
        for abbr, text in _postseason_finish(season_games).items():
            extras.setdefault(abbr, {})["postseason"] = text
        _write(tmp, "standings.json", {"season": season, **_standings(leagues, extras)})
    except Exception as exc:
        log.warning("standings failed: %s", exc)
        _write(tmp, "standings.json", {"season": season, "leagues": []})

    # track record (and the spring rehearsal, apart)
    def graded_list(df: pd.DataFrame) -> list[dict]:
        if df.empty:
            return []
        return [{k: (None if isinstance(v, float) and v != v else v) for k, v in row.items()}
                for row in df.assign(home=df["home_id"].map(_abbr), away=df["away_id"].map(_abbr))
                .drop(columns=["home_id", "away_id"]).to_dict("records")]

    _write(tmp, "track-record.json", {
        "summary": grade.summarize(graded, predictions, games),
        "games": graded_list(graded),
        "rehearsal": {"summary": grade.summarize(graded_rehearsal, rehearsal, games), "games": graded_list(graded_rehearsal),
                      "locked": len({p["game_id"] for p in rehearsal})},
    })
    for s in sorted({p.get("season") for p in predictions if p.get("season")}):
        _write_predictions_csv(tmp / f"predictions-{s}.csv", [p for p in predictions if p.get("season") == s], games)

    backtest_path = config.CONFIG_DIR / "backtest_summary.json"
    st = pd.to_numeric(games["season_type"], errors="coerce")
    next_regular = games[(st == REGULAR) & (games["date"] > today.isoformat())]["date"]
    next_spring = games[(st == SPRING) & (games["date"] >= today.isoformat())]["date"]
    meta = {
        "season": season,
        "season_label": config.season_label(season),
        "today": today.isoformat(),
        "phase": phase(games, today),
        "next_regular": next_regular.min() if not next_regular.empty else None,
        "next_spring": next_spring.min() if not next_spring.empty else spring_starts,
        "model_version": params.version,
        "sigma": params.rating.sigma,
        "total_offset": params.rating.total_offset,
        "half_life_days": round(math.log(2) / params.rating.xi) if params.rating.xi > 0 else None,
        "pitcher_half_life_days": round(math.log(2) / params.pitcher.xi) if params.pitcher.xi > 0 else None,
        "park_half_life_days": round(math.log(2) / params.rating.park_xi) if params.rating.park_xi > 0 else None,
        "season_carry": params.rating.season_carry,
        "k_fip": params.pitcher.k_fip,
        "k_ra": params.pitcher.k_ra,
        "home_field": round(ratings.home, 2),
        "league_runs": round(ratings.mu, 2),
        "lock_windows": {"early_hours": lock_rules.EARLY_LOCK_HOURS, "final_start_min": lock_rules.FINAL_WINDOW_START_MIN,
                         "final_end_min": lock_rules.FINAL_WINDOW_END_MIN},
        "ratings_as_of": state.last_day,
        "backtest": json.loads(backtest_path.read_text(encoding="utf-8")) if backtest_path.exists() else None,
        "teams": [team_json(t) for t in sorted(config.teams().values(), key=lambda t: t.abbr)],
    }
    _write(tmp, "meta.json", meta)
    digest = _hash_dir(tmp)
    meta["generated_at"] = now.astimezone(dt.UTC).isoformat(timespec="seconds")
    meta["content_hash"] = digest
    _write(tmp, "meta.json", meta)

    _WRITTEN.pop(tmp, None)
    _swap_in(tmp, out_dir)
    return digest


CSV_FIRST = ["date", "game_id", "away", "home", "basis", "locked_at", "tip_utc", "p_home", "away_pts", "home_pts",
             "margin", "total", "away_sp", "home_sp", "final_away", "final_home"]


def _write_predictions_csv(path: Path, predictions: list[dict], games: pd.DataFrame) -> None:
    """Every locked forecast, readable on its own: team abbreviations and the final score next to the numbers."""
    finals = games[(games["state"] == "post") & games["completed"]].set_index("game_id")[["home_pts", "away_pts"]]
    rows = []
    for p in predictions:
        row = {k: v for k, v in p.items() if k not in ("steps", "starters", "benchmarks")} | (p.get("benchmarks") or {})
        row["away"], row["home"] = _abbr(p["away_id"]), _abbr(p["home_id"])
        for side in ("home", "away"):
            row[f"{side}_sp"] = ((p.get("starters") or {}).get(side) or {}).get("name")
        if p["game_id"] in finals.index:
            final = finals.loc[p["game_id"]]
            row["final_home"], row["final_away"] = int(final["home_pts"]), int(final["away_pts"])
        rows.append(row)
    df = pd.DataFrame(rows)
    first = [c for c in CSV_FIRST if c in df.columns]
    df[first + [c for c in df.columns if c not in first]].to_csv(path, index=False, lineterminator="\n")


def _swap_in(tmp: Path, out_dir: Path) -> None:
    """Put the new export in place: a folder rename, so readers never see half of it.
    On Windows a file watcher (the Vite dev server) can hold the folders open and block
    the rename; then copy over the old export instead and remove what it no longer has."""
    for attempt in range(4):
        try:
            if out_dir.exists():
                shutil.rmtree(out_dir)
            tmp.replace(out_dir)
            return
        except PermissionError:
            time.sleep(0.25 * (attempt + 1))
    log.info("folder rename blocked (a file watcher?); copying the export into place instead")
    shutil.copytree(tmp, out_dir, dirs_exist_ok=True)
    fresh = {path.relative_to(tmp) for path in tmp.rglob("*") if path.is_file()}
    for path in [p for p in out_dir.rglob("*") if p.is_file()]:
        if path.relative_to(out_dir) not in fresh:
            path.unlink()
    shutil.rmtree(tmp, ignore_errors=True)


def _hash_dir(root: Path) -> str:
    """Hash of every file's path and content; files written by `_write` aren't read back."""
    known = _WRITTEN.get(root, {})
    h = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            h.update(rel.encode())
            h.update(known.get(rel) or hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()[:16]


# --- parks and starters ----------------------------------------------------------------------


def _team_parks(state: ReplayState, games: pd.DataFrame, day: int) -> dict[str, dict]:
    """Each team's main home park (where it played most home games) and its run factor."""
    out = {}
    home = games[~games["neutral"].astype(bool) & games["venue_id"].notna()]
    for team_id, tg in home.groupby("home_id"):
        venue_id = _str(tg["venue_id"].mode().iloc[0])
        names = tg[tg["venue_id"].map(_str) == venue_id]["venue"].dropna()
        out[team_id] = {"venue_id": venue_id, "venue": names.iloc[-1] if not names.empty else None,
                        "factor": round(state.parks.factor(venue_id, day), 3)}
    return out


def _starters(state: ReplayState, pitching: pd.DataFrame | None, season: int, day: int, params: ModelParams) -> list[dict]:
    """Every pitcher with a start in `season`: his season line and the model's current value."""
    if pitching is None or pitching.empty:
        return []
    lines = pitching[pitching["date"].astype(str).str[:4] == str(season)].copy()
    if lines.empty:
        return []
    for col in ("outs", "h", "r", "er", "bb", "k", "hr"):
        lines[col] = pd.to_numeric(lines[col], errors="coerce").fillna(0)
    lines["starter"] = lines["starter"].astype(str).str.lower().isin(["true", "1", "1.0"])
    starters = set(lines.loc[lines["starter"], "athlete_id"])
    k_fip, k_ra = params.pitcher.k_fip, params.pitcher.k_ra
    scale = (k_fip + k_ra) or 1.0
    out = []
    for athlete_id, pl in lines[lines["athlete_id"].isin(starters)].groupby("athlete_id"):
        gs = pl[pl["starter"]]
        last = pl.sort_values("date").iloc[-1]
        outs = float(pl["outs"].sum())
        ip = outs / 3
        v_fip, v_ra = state.pitchers.value(athlete_id, day)
        p = state.pitchers.pitchers.get(str(athlete_id))
        out.append({
            "id": str(athlete_id),
            "name": last["name"],
            "team": _abbr(last["team_id"]),
            "throws": p.throws if p else None,
            "gs": int(len(gs)),
            "g": int(len(pl)),
            "ip": f"{int(outs // 3)}.{int(outs % 3)}",
            "era": round(float(pl["er"].sum()) * 9 / ip, 2) if ip else None,
            "k9": round(float(pl["k"].sum()) * 9 / ip, 1) if ip else None,
            "bb9": round(float(pl["bb"].sum()) * 9 / ip, 1) if ip else None,
            "hr9": round(float(pl["hr"].sum()) * 9 / ip, 2) if ip else None,
            "ip_per_start": round(float(gs["outs"].sum()) / 3 / len(gs), 1) if len(gs) else None,
            "value": round((k_fip * v_fip + k_ra * v_ra) / scale, 2),
            "v_fip": round(v_fip, 2),
            "v_ra": round(v_ra, 2),
            "exp_ip": round(state.pitchers.expected_outs(athlete_id, day) / 3, 1),
            "last_start": gs["date"].max() if len(gs) else None,
        })
    out.sort(key=lambda r: (r["value"], -r["gs"]))
    return out


# --- injuries and roster ----------------------------------------------------------------------

# ESPN keeps players on its injury list as "Active" once they are cleared: not news, so not shown.
CLEARED = {"active"}


def _listed(injury: dict | None) -> bool:
    return bool(injury) and (injury.get("status") or "").strip().lower() not in CLEARED


def _team_injuries(availability, team_id: str) -> list[dict]:
    if availability is None:
        return []
    rows = [i for i in availability.injuries.values() if i.get("team_id") == team_id and _listed(i)]
    return [{"id": i.get("athlete_id"), **{k: i.get(k) for k in ("name", "pos", "status", "injury", "return_date", "comment", "updated")}}
            for i in rows]


UNIT_ORDER = {"Pitchers": 0, "Catchers": 1, "Infielders": 2, "Outfielders": 3, "Designated Hitter": 4}


def _roster(availability, team_id: str) -> list[dict]:
    if availability is None:
        return []
    out = []
    for a in availability.rosters.get(team_id, []):
        athlete_id = str(a.get("id"))
        injury = availability.injury_for(team_id, athlete_id, a.get("displayName"))
        injury = injury if _listed(injury) else None
        out.append({
            "id": athlete_id,
            "name": a.get("displayName"),
            "pos": (a.get("position") or {}).get("abbreviation"),
            "jersey": a.get("jersey"),
            "unit": a.get("unit"),
            "throws": a.get("throws"),
            "bats": a.get("bats"),
            "age": a.get("age"),
            "height": a.get("height"),
            "weight": a.get("weight"),
            "experience": a.get("experience"),
            "status": injury.get("status") if injury else None,
            "injury": injury.get("injury") if injury else None,
        })
    out.sort(key=lambda r: (UNIT_ORDER.get(r["unit"], 9), r["pos"] or "",
                            int(r["jersey"]) if str(r["jersey"] or "").isdigit() else 999))
    return out


# --- standings, form, postseason ------------------------------------------------------------------


def _result(us: float, them: float) -> str:
    return "W" if us > them else ("L" if us < them else "T")


ROUNDS = [("World Series", 4, "World Series"), ("CS", 3, "Championship Series"), ("Championship", 3, "Championship Series"),
          ("DS", 2, "Division Series"), ("Division Series", 2, "Division Series"), ("WC", 1, "Wild Card"),
          ("Wild Card", 1, "Wild Card")]


def postseason_round(note: str | None) -> tuple[int, str] | None:
    """(depth, name) of a postseason game from ESPN's note, e.g. 'ALDS - Game 3' -> (2, 'Division Series')."""
    if not isinstance(note, str) or not note:
        return None
    head = note.split(" - ")[0]
    for key, depth, name in ROUNDS:
        if key in head:
            return depth, name
    return None


def _postseason_finish(season_games: pd.DataFrame) -> dict[str, str]:
    """Per team abbreviation: "Won World Series", "Lost World Series", "Lost Championship Series",
    "Lost Division Series", "Lost Wild Card". Teams that missed the postseason are absent.
    Only once the World Series has a winner, so a postseason in progress shows nothing."""
    done = season_games[(season_games["state"] == "post") & season_games["completed"]
                        & (pd.to_numeric(season_games["season_type"], errors="coerce") == POSTSEASON)]
    if done.empty:
        return {}
    last: dict[str, tuple] = {}
    ws_wins: dict[str, int] = {}
    for g in done.sort_values(["date", "tip_utc"]).itertuples(index=False):
        rnd = postseason_round(g.note) or (0, "postseason")
        home_won = float(g.home_pts) > float(g.away_pts)
        for tid, won in ((g.home_id, home_won), (g.away_id, not home_won)):
            last[_abbr(tid)] = (rnd, won)
            if rnd[0] == 4 and won:
                ws_wins[_abbr(tid)] = ws_wins.get(_abbr(tid), 0) + 1
    if max(ws_wins.values(), default=0) < 4:
        return {}
    out = {}
    for abbr, ((depth, name), won) in last.items():
        if depth == 4:
            out[abbr] = "Won World Series" if ws_wins.get(abbr, 0) >= 4 else "Lost World Series"
        elif not won:
            out[abbr] = f"Lost {name}"
    return out


def _form_and_next(season_games: pd.DataFrame, shown: pd.DataFrame, locks: dict, forecasts: dict,
                   today: dt.date) -> dict[str, dict]:
    """Per team abbreviation: its last FORM_GAMES results (oldest first) and its next game."""
    done = season_games[(season_games["state"] == "post") & season_games["completed"]].sort_values(["date", "tip_utc"])
    upcoming = shown[(shown["state"] == "pre") & (shown["date"] >= today.isoformat())
                     & ~shown["status"].astype(str).str.contains("postponed|canceled")]
    upcoming = upcoming.sort_values(["date", "tip_utc"])
    out: dict[str, dict] = {}
    for t in config.teams().values():
        form = []
        for g in done[(done["home_id"] == t.id) | (done["away_id"] == t.id)].tail(FORM_GAMES).itertuples(index=False):
            home = g.home_id == t.id
            us, them = (g.home_pts, g.away_pts) if home else (g.away_pts, g.home_pts)
            form.append({"id": g.game_id, "date": g.date, "opp": _abbr(g.away_id if home else g.home_id), "home": home,
                         "result": _result(us, them), "score": f"{int(us)}-{int(them)}", "has_page": True})
        nxt = None
        mine = upcoming[(upcoming["home_id"] == t.id) | (upcoming["away_id"] == t.id)]
        if not mine.empty:
            g = next(mine.itertuples(index=False))
            home = g.home_id == t.id
            f = forecasts.get(g.game_id) or ((locks.get(g.game_id) or {}).get("final") or (locks.get(g.game_id) or {}).get("early"))
            nxt = {"id": g.game_id, "date": g.date, "tip": g.tip_utc, "state": g.state, "opp": _abbr(g.away_id if home else g.home_id),
                   "home": home, "p_win": (round(f["p_home"] if home else 1 - f["p_home"], 3) if f else None),
                   "spring": _int(g.season_type) == SPRING, "has_page": True}
        out[t.abbr] = {"form": form, "next": nxt}
    return out


def _wins(r: dict) -> tuple[int, int]:
    return int(_num(r.get("wins")) or 0), int(_num(r.get("losses")) or 0)


def wild_card(league: dict, spots: int = WILD_CARDS) -> list[dict]:
    """The league's wild-card race: division leaders out, everyone else by games over .500,
    with games behind the last wild-card spot (negative = ahead of the first team out)."""
    leaders = set()
    for d in league["divisions"]:
        if d["teams"]:
            leaders.add(max(d["teams"], key=lambda r: (_wins(r)[0] - _wins(r)[1], _wins(r)[0]))["abbr"])
    rows = [r for d in league["divisions"] for r in d["teams"] if r["abbr"] not in leaders]
    race = sorted(rows, key=lambda r: (-(_wins(r)[0] - _wins(r)[1]), -_wins(r)[0]))
    if len(race) <= spots:
        return [{"abbr": r["abbr"], "wc_gb": None, "in": True} for r in race]
    cut_w, cut_l = _wins(race[spots - 1])
    out_w, out_l = _wins(race[spots])
    result = []
    for i, r in enumerate(race):
        w, l = _wins(r)
        gb = -(((w - out_w) + (out_l - l)) / 2) if i < spots else ((cut_w - w) + (l - cut_l)) / 2
        result.append({"abbr": r["abbr"], "wc_gb": gb, "in": i < spots})
    return result


def _standings(leagues: list[dict], extras: dict[str, dict] | None = None, spots: int = WILD_CARDS) -> dict:
    """Standings by league and division, each row with its extras; each league with its wild-card race."""
    extras = extras or {}
    return {"leagues": [{
        "name": lg["name"], "abbr": lg.get("abbr"),
        "divisions": [{"name": d["name"], "short": d["name"].replace(lg["name"], "").strip() or d["name"],
                       "teams": [{**r, **extras.get(r["abbr"], {})} for r in d["teams"]]}
                      for d in lg["divisions"]],
        "wild_card": wild_card(lg, spots) if spots else [],
    } for lg in leagues]}


def _archive(tmp: Path, games: pd.DataFrame, current: int, past_standings: dict[int, list[dict]]) -> None:
    """seasons/index.json; for each finished season its games and final standings."""
    st = pd.to_numeric(games["season_type"], errors="coerce")
    franchise = games[games["home_id"].map(config.is_franchise) & games["away_id"].map(config.is_franchise)
                      & st.isin([REGULAR, POSTSEASON])]
    index = []
    for season, sg in sorted(franchise.groupby(franchise["season"].astype(int)), key=lambda kv: -int(kv[0])):
        season = int(season)
        if season > current:
            continue  # next season: on the day pages until it starts
        index.append({"season": season, "label": config.season_label(season), "first": sg["date"].min(), "last": sg["date"].max()})
        if season >= current:
            continue
        sg = sg[(sg["state"] == "post") & sg["completed"]].sort_values(["date", "tip_utc", "game_id"])
        rows = [{"id": g.game_id, "date": g.date, "tip": g.tip_utc if isinstance(g.tip_utc, str) else None,
                 "type": _int(g.season_type), "label": _label(g), "away": _abbr(g.away_id), "home": _abbr(g.home_id),
                 "away_pts": _int(g.away_pts), "home_pts": _int(g.home_pts), "innings": _int(g.innings),
                 "sched": _int(g.sched_innings)}
                for g in sg.itertuples(index=False)]
        _write(tmp, f"seasons/{season}/games.json", {"season": season, "games": rows})

        leagues = past_standings.get(season)
        if leagues:
            regular = sg[pd.to_numeric(sg["season_type"], errors="coerce") == REGULAR]
            extras = _form_and_next(regular, regular.iloc[0:0], {}, {}, dt.date.max)
            for abbr, finish in _postseason_finish(sg).items():
                extras.setdefault(abbr, {})["postseason"] = finish
            spots = 0 if season == 2020 else (2 if season < 2022 else WILD_CARDS)
            _write(tmp, f"seasons/{season}/standings.json", {"season": season, **_standings(leagues, extras, spots)})
    _write(tmp, "seasons/index.json", {"current": current, "seasons": index})
