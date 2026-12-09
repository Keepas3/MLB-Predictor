"""Player stats for the site, added up from the per-game box-score lines (store: batting/ and pitching/).

    players.json                   this season: every batter's and pitcher's regular-season totals, each
                                   team's games played (for the qualifying minimums), and the ids with a page
    players/{id}.json              one player: bio, injury, the model's view of him (pitchers), every
                                   season's totals and this season's game log
    seasons/{season}/players.json  a finished season's totals, the same shape as players.json

Batting rates (AVG, OBP, SLG) are ESPN's own season-to-date figures from the player's last box score of
the regular season: the per-game lines have no doubles, triples, hit-by-pitches or sacrifice flies, which
OBP and SLG need. Pitching rates (ERA, WHIP, K/9) are computed from the summed lines, so they are exact.
Postseason lines are kept apart (`post`), with only the rates the sums allow.

Built in whole-table passes (grouped sums, one pass over the log lines): player by player would take
minutes over several seasons of 160-game logs.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pandas as pd

from mlb_predictor import config

Write = Callable[[Path, str, object], None]

BAT_SUM = ["ab", "r", "h", "rbi", "hr", "bb", "k"]
PIT_SUM = ["outs", "h", "r", "er", "bb", "k", "hr", "pc"]
BATTING_FROM = 2022  # store.BATTING_FROM: batting lines are kept from the universal-DH era on


def _abbr(team_id) -> str:
    t = config.teams().get(str(team_id))
    return t.abbr if t else str(team_id)


def _clean(v, digits: int = 1):
    """A number for the JSON: None for missing or zero (left out), ints where whole."""
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f == 0:
        return None
    return int(f) if f.is_integer() else round(f, digits)


def _rate(v, digits: int = 3):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else round(f, digits)


def _ip_text(outs: float) -> str:
    outs = int(outs or 0)
    return f"{outs // 3}.{outs % 3}"


def team_games(games: pd.DataFrame) -> dict[int, dict[str, int]]:
    """Regular-season games each team has finished, by season (the base of the qualifying minimums)."""
    st = pd.to_numeric(games["season_type"], errors="coerce")
    done = games[(games["state"] == "post") & games["completed"].astype(bool) & (st == 2)]
    out: dict[int, dict[str, int]] = {}
    for side in ("home_id", "away_id"):
        for (season, team_id), n in done.groupby([done["season"].astype(int), done[side]]).size().items():
            if config.is_franchise(team_id):
                by_team = out.setdefault(int(season), {})
                by_team[_abbr(team_id)] = by_team.get(_abbr(team_id), 0) + int(n)
    return out


def _with_games(lines: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    if lines is None or lines.empty:
        return pd.DataFrame()
    meta = games.reindex(columns=["game_id", "season", "season_type", "home_id", "away_id", "home_pts", "away_pts"])
    out = lines.merge(meta, on="game_id", how="inner")
    teams = set(config.teams())
    out = out[out["home_id"].isin(teams) & out["away_id"].isin(teams)].copy()
    out["season"] = pd.to_numeric(out["season"], errors="coerce").astype(int)
    out["season_type"] = pd.to_numeric(out["season_type"], errors="coerce").fillna(2).astype(int)
    out = out[out["season_type"].isin([2, 3])]
    out["athlete_id"] = out["athlete_id"].astype(str)
    for c in ("ab", "r", "h", "rbi", "hr", "bb", "k", "outs", "er", "pc"):
        if c in out:
            out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0.0)
    return out.sort_values(["athlete_id", "date", "game_id"], kind="stable").reset_index(drop=True)


def batting_totals(b: pd.DataFrame) -> dict[tuple[str, int, int], dict]:
    """(athlete, season, season type) -> totals. Rates: ESPN's season-to-date as of his last game
    (regular season), or AVG and an OBP without hit-by-pitches from the sums (postseason)."""
    if b.empty:
        return {}
    keys = ["athlete_id", "season", "season_type"]
    grouped = b.groupby(keys, sort=False)
    sums = grouped[BAT_SUM].sum()
    sums["g"] = grouped.size()
    last = grouped[["avg", "obp", "slg"]].last() if "avg" in b else None
    out = {}
    for key, row in sums.to_dict("index").items():
        k = (key[0], int(key[1]), int(key[2]))
        tot = {"g": int(row["g"]), **{c: _clean(row[c]) for c in BAT_SUM}}
        ab, h, bb = row["ab"], row["h"], row["bb"]
        if k[2] == 2 and last is not None:
            rates = last.loc[key]
            tot["avg"], tot["obp"], tot["slg"] = (_rate(rates["avg"]), _rate(rates["obp"]), _rate(rates["slg"]))
        else:
            tot["avg"] = round(h / ab, 3) if ab else None
            tot["obp"] = round((h + bb) / (ab + bb), 3) if ab + bb else None
            tot["slg"] = None
        if tot.get("obp") is not None and tot.get("slg") is not None:
            tot["ops"] = round(tot["obp"] + tot["slg"], 3)
        tot["pa"] = int(ab + bb)  # at bats plus walks: the qualifying count (no HBP or sacrifices in the lines)
        out[k] = {kk: v for kk, v in tot.items() if v is not None}
    return out


def pitching_totals(p: pd.DataFrame) -> dict[tuple[str, int, int], dict]:
    if p.empty:
        return {}
    keys = ["athlete_id", "season", "season_type"]
    p = p.assign(gs=p["starter"].astype(str).str.lower().isin(["true", "1", "1.0"]).astype(int))
    dec = p["dec"].astype(str) if "dec" in p else pd.Series("", index=p.index)
    for code, col in (("W", "w"), ("L", "l"), ("S", "sv"), ("H", "hld"), ("BS", "bs")):
        p[col] = (dec == code).astype(int)
    grouped = p.groupby(keys, sort=False)
    sums = grouped[[*PIT_SUM, "gs", "w", "l", "sv", "hld", "bs"]].sum()
    sums["g"] = grouped.size()
    out = {}
    for key, row in sums.to_dict("index").items():
        outs = row["outs"]
        ip = outs / 3
        tot = {"g": int(row["g"]), "gs": int(row["gs"]), "outs": int(outs), "ip": _ip_text(outs),
               **{c: _clean(row[c]) for c in ("h", "r", "er", "bb", "k", "hr", "w", "l", "sv", "hld", "bs")},
               "era": round(row["er"] * 9 / ip, 2) if ip else None,
               "whip": round((row["h"] + row["bb"]) / ip, 2) if ip else None,
               "k9": round(row["k"] * 9 / ip, 1) if ip else None,
               "bb9": round(row["bb"] * 9 / ip, 1) if ip else None}
        out[(key[0], int(key[1]), int(key[2]))] = {kk: v for kk, v in tot.items() if v is not None}
    return out


def export_players(tmp: Path, write: Write, batting: pd.DataFrame, pitching: pd.DataFrame, games: pd.DataFrame,
                   season: int, availability, pitcher_view: Callable[[str], dict | None]) -> None:
    """Write players.json, every player page and every finished season's players.json.
    `pitcher_view(athlete_id)`: the model's current numbers for a pitcher (value, expected innings)."""
    tg = team_games(games)
    on_roster: dict[str, tuple[str, dict]] = {}
    if availability is not None:
        for team_id, athletes in availability.rosters.items():
            for a in athletes:
                if a.get("id"):
                    on_roster[str(a["id"])] = (team_id, a)

    b = _with_games(batting, games)
    p = _with_games(pitching, games)
    bat = batting_totals(b)
    pit = pitching_totals(p)

    teams_of: dict[tuple[str, int, int], list[str]] = {}
    for df in (b, p):
        if df.empty:
            continue
        for key, ids in df.groupby(["athlete_id", "season", "season_type"], sort=False)["team_id"]:
            k = (key[0], int(key[1]), int(key[2]))
            teams_of[k] = list(dict.fromkeys([*teams_of.get(k, []), *(_abbr(x) for x in ids)]))
    names: dict[str, str] = {}
    last_pos: dict[str, str] = {}
    throws: dict[str, str] = {}
    for df in (p, b):  # batting last: its name and position win
        if df.empty:
            continue
        names.update(dict(zip(df["athlete_id"], df["name"])))
        if "pos" in df:
            last_pos.update({a: pos for a, pos in zip(df["athlete_id"], df["pos"]) if isinstance(pos, str) and pos})
        if "throws" in df:
            throws.update({a: t for a, t in zip(df["athlete_id"], df["throws"]) if isinstance(t, str) and t})
    for aid in set(p["athlete_id"]) if not p.empty else set():
        last_pos.setdefault(aid, "P")

    def identity(aid: str) -> tuple[str | None, str | None, str | None]:
        """Name, position and current team: the roster's when he's on one, else the box score's."""
        team_id, a = on_roster.get(aid, (None, {}))
        pos = (a.get("position") or {}).get("abbreviation") if isinstance(a.get("position"), dict) else a.get("position")
        return a.get("displayName") or names.get(aid), pos or last_pos.get(aid), _abbr(team_id) if team_id else None

    def injury_of(aid: str) -> dict | None:
        if availability is None or aid not in on_roster:
            return None
        team_id, a = on_roster[aid]
        injury = availability.injury_for(team_id, aid, a.get("displayName"))
        if not injury or (injury.get("status") or "").strip().lower() in ("active", ""):
            return None
        return {k: injury.get(k) for k in ("status", "injury", "return_date", "comment")}

    def rows(totals: dict, s: int, season_type: int, current: bool, extra: Callable[[str], dict] | None = None) -> list[dict]:
        out = []
        for (aid, ss, t), tot in totals.items():
            if ss != s or t != season_type:
                continue
            name, pos, team_now = identity(aid) if current else (names.get(aid), last_pos.get(aid), None)
            played = teams_of.get((aid, ss, t), [])
            row = {"id": aid, "name": name, "team": team_now or (played[-1] if played else None), "pos": pos, **tot}
            if len(played) > 1:
                row["teams"] = played
            if aid in throws:
                row["throws"] = throws[aid]
            if current:
                injury = injury_of(aid)
                if injury and injury.get("status"):
                    row["status"] = injury["status"]
                if extra:
                    row.update(extra(aid))
            out.append(row)
        return out

    def model_of(aid: str) -> dict:
        view = pitcher_view(aid)
        return {"value": view["value"], "exp_ip": view["exp_ip"]} if view else {}

    seasons = sorted({k[1] for k in (*bat, *pit)})
    for s in seasons:
        if s > season:
            continue
        current = s == season
        doc = {
            "season": s,
            "season_label": config.season_label(s),
            "team_games": tg.get(s, {}),
            "batters": rows(bat, s, 2, current) if s >= BATTING_FROM else [],
            "pitchers": rows(pit, s, 2, current, model_of),
            "post_batters": rows(bat, s, 3, current),
            "post_pitchers": rows(pit, s, 3, current),
        }
        if current:
            doc["page_ids"] = sorted({k[0] for k in (*bat, *pit) if k[1] == s} | set(on_roster))
            write(tmp, "players.json", doc)
        else:
            write(tmp, f"seasons/{s}/players.json", doc)

    # player pages: everyone who played this season or is on a roster now
    page_ids = sorted({k[0] for k in (*bat, *pit) if k[1] == season} | set(on_roster))
    logs = _season_logs(b, p, season)
    for aid in page_ids:
        name, pos, team_now = identity(aid)
        team_id, a = on_roster.get(aid, (None, {}))
        lines_b = [{"season": s, "label": config.season_label(s), "type": t, "teams": teams_of.get((aid, s, t), []), **tot}
                   for (x, s, t), tot in sorted(bat.items(), key=lambda kv: (kv[0][1], kv[0][2])) if x == aid]
        lines_p = [{"season": s, "label": config.season_label(s), "type": t, "teams": teams_of.get((aid, s, t), []), **tot}
                   for (x, s, t), tot in sorted(pit.items(), key=lambda kv: (kv[0][1], kv[0][2])) if x == aid]
        write(tmp, f"players/{aid}.json", {
            "id": aid,
            "name": name,
            "pos": pos,
            "team": team_now or next((ln["teams"][-1] for ln in reversed(lines_b + lines_p) if ln["season"] == season and ln["teams"]), None),
            "on_roster": aid in on_roster,
            "jersey": a.get("jersey"),
            "bats": a.get("bats"),
            "throws": a.get("throws") or throws.get(aid),
            "age": a.get("age"),
            "height": a.get("height"),
            "weight": a.get("weight"),
            "experience": a.get("experience"),
            "headshot": bool(a.get("headshot")),
            "injury": injury_of(aid),
            "model": pitcher_view(aid) if lines_p else None,
            "season": season,
            "season_label": config.season_label(season),
            "batting": lines_b,
            "pitching": lines_p,
            "log": logs.get(aid, []),
        })


def _season_logs(b: pd.DataFrame, p: pd.DataFrame, season: int) -> dict[str, list[dict]]:
    """This season's game lines per player, newest first: the game, and his batting and pitching line."""
    out: dict[str, dict[str, dict]] = {}

    def base(r) -> dict:
        home = str(r.team_id) == str(r.home_id)
        us, them = (r.home_pts, r.away_pts) if home else (r.away_pts, r.home_pts)
        try:
            result = "W" if float(us) > float(them) else "L"
            score = f"{int(us)}-{int(them)}"
        except (TypeError, ValueError):
            result, score = None, None
        return {"id": r.game_id, "date": r.date, "type": int(r.season_type), "team": _abbr(r.team_id),
                "opp": _abbr(r.away_id if home else r.home_id), "home": home, "result": result, "score": score}

    if not b.empty:
        for r in b[b["season"] == season].itertuples(index=False):
            entry = out.setdefault(r.athlete_id, {}).setdefault(r.game_id, base(r))
            entry["bat"] = {k: v for k, v in (("pos", r.pos if isinstance(r.pos, str) else None),
                                               *((c, _clean(getattr(r, c))) for c in BAT_SUM),
                                               ("avg", _rate(getattr(r, "avg", None)))) if v is not None}
    if not p.empty:
        for r in p[p["season"] == season].itertuples(index=False):
            entry = out.setdefault(r.athlete_id, {}).setdefault(r.game_id, base(r))
            starter = str(r.starter).lower() in ("true", "1", "1.0")
            entry["pit"] = {k: v for k, v in (("gs", 1 if starter else None), ("ip", _ip_text(r.outs)),
                                               *((c, _clean(getattr(r, c))) for c in ("h", "r", "er", "bb", "k", "hr", "pc")),
                                               ("dec", r.dec if isinstance(getattr(r, "dec", None), str) else None))
                            if v is not None}
    return {aid: sorted(games.values(), key=lambda g: (g["date"], g["id"]), reverse=True) for aid, games in out.items()}
