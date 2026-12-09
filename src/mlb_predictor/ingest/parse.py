"""Turn (slimmed) ESPN JSON into flat rows. Tolerant: odd or missing fields become None.

Row shapes are the columns of the state files (see store.py). Runs are stored in the
`home_pts`/`away_pts` columns (the name the three forecasters and the hub share).
"""

from __future__ import annotations

import datetime as dt
import re
import statistics
from typing import Any

from mlb_predictor import config

REGULATION = 9
_DOUBLEHEADER = re.compile(r"doubleheader\s*-\s*game\s*(\d)", re.IGNORECASE)

PITCHING_STATS = ["outs", "h", "r", "er", "bb", "k", "hr", "pc", "st"]
BATTING_STATS = ["ab", "r", "h", "rbi", "hr", "bb", "k", "pitches"]
# ESPN's season-to-date rates as of each game (the last game of a season holds the season's figures,
# with what the per-game columns lack: hit by pitch, sacrifice flies, doubles and triples)
BATTING_SEASON = ["avg", "obp", "slg"]
PITCHING_SEASON = ["era"]
# the pitcher's decision in the game: W, L, S (save), H (hold), BS (blown save)
_DECISION = re.compile(r"^\s*(W|L|S|H|BS|SV|HLD)\b", re.IGNORECASE)

# ESPN pitching keys -> our columns ("fullInnings.partInnings" is "6.1" = 6 1/3 innings).
_PITCHING_KEYS = {
    "hits": "h", "runs": "r", "earnedRuns": "er", "walks": "bb", "strikeouts": "k", "homeRuns": "hr",
    "pitches": "pc",
}
_BATTING_KEYS = {
    "atBats": "ab", "runs": "r", "hits": "h", "RBIs": "rbi", "homeRuns": "hr", "walks": "bb", "strikeouts": "k",
    "pitches": "pitches",
}
_BATTING_SEASON_KEYS = {"avg": "avg", "onBasePct": "obp", "slugAvg": "slg"}


def decision(notes) -> str | None:
    """'W', 'L', 'S', 'H' or 'BS' from ESPN's pitcher notes ([{type: 'pitchingDecision', text: 'W, 4-2'}])."""
    for n in notes or []:
        if not isinstance(n, dict) or n.get("type") not in (None, "pitchingDecision"):
            continue
        match = _DECISION.match(n.get("text") or "")
        if match:
            code = match.group(1).upper()
            return {"SV": "S", "HLD": "H"}.get(code, code)
    return None


def _num(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).replace("+", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def outs_from_ip(value: Any) -> int | None:
    """'6.1' innings pitched -> 19 outs ('.1' and '.2' are thirds, not tenths)."""
    text = str(value or "").strip()
    if not text:
        return None
    whole, _, part = text.partition(".")
    try:
        return int(whole or 0) * 3 + (int(part[:1]) if part else 0)
    except ValueError:
        return None


def _iso(value: str | None) -> str | None:
    """ESPN writes '2026-12-04T00:30Z'; normalise to '2026-12-04T00:30:00+00:00'."""
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(dt.UTC).isoformat()


def et_date(first_pitch_iso: str | None) -> str | None:
    if not first_pitch_iso:
        return None
    return dt.datetime.fromisoformat(first_pitch_iso).astimezone(config.ET).date().isoformat()


def doubleheader_game(notes: list[str]) -> int | None:
    for note in notes:
        match = _DOUBLEHEADER.search(note or "")
        if match:
            return int(match.group(1))
    return None


def scheduled_innings(season: int | None, dh_game: int | None) -> int:
    """Seven-inning doubleheaders were the rule in 2020 and 2021 (ESPN's format field still says 9)."""
    return 7 if dh_game and season in (2020, 2021) else REGULATION


def _linescore(team: dict) -> list[float]:
    return [(_num(ls.get("value")) or 0.0) for ls in team.get("linescores") or []]


def _probable(team: dict) -> tuple[str | None, str | None]:
    for p in team.get("probables") or []:
        athlete = p.get("athlete") or {}
        if athlete.get("id"):
            return str(athlete["id"]), athlete.get("displayName")
    return None, None


def parse_scoreboard(data: dict, season_types: tuple[int, ...] = (2, 3)) -> list[dict]:
    """One row per game between two of the 30 franchises (no All-Star Game; spring training
    only when asked for). `date` is the US Eastern date of first pitch."""
    rows = []
    for e in data.get("events", []):
        season = e.get("season") or {}
        season_type = season.get("type")
        comps = e.get("competitions") or []
        if not comps or season_type not in season_types:
            continue
        c = comps[0]
        teams = {t.get("homeAway"): t for t in c.get("competitors", [])}
        home, away = teams.get("home"), teams.get("away")
        if not home or not away:
            continue
        home_id, away_id = str(home.get("id")), str(away.get("id"))
        if not (config.is_franchise(home_id) and config.is_franchise(away_id)):
            continue
        first_pitch = _iso(c.get("date") or e.get("date"))
        if not first_pitch:
            continue
        status = (c.get("status") or e.get("status") or {}).get("type") or {}
        state = status.get("state") or "pre"
        name = status.get("name") or ""
        played = state == "post" and bool(status.get("completed"))
        venue = c.get("venue") or {}
        notes = [n.get("headline") for n in (c.get("notes") or []) if n.get("headline")]
        dh = doubleheader_game(notes)
        year = season.get("year")
        sched = scheduled_innings(year, dh)
        h_ls, a_ls = _linescore(home), _linescore(away)
        home_sp, home_sp_name = _probable(home)
        away_sp, away_sp_name = _probable(away)
        row = {
            "game_id": str(e.get("id")),
            "season": year,
            "season_type": season_type,
            "date": et_date(first_pitch),
            "tip_utc": first_pitch,
            "time_valid": c.get("timeValid") is not False,
            "state": state,
            "completed": played,
            "status": name.replace("STATUS_", "").lower() or None,
            "status_detail": status.get("shortDetail") or status.get("detail"),
            "home_id": home_id,
            "away_id": away_id,
            "home_pts": _num(home.get("score")) if played or state == "in" else None,
            "away_pts": _num(away.get("score")) if played or state == "in" else None,
            "home_hits": _num(home.get("hits")) if played else None,
            "away_hits": _num(away.get("hits")) if played else None,
            "home_errors": _num(home.get("errors")) if played else None,
            "away_errors": _num(away.get("errors")) if played else None,
            "innings": max(len(h_ls), len(a_ls)) if played else None,
            "sched_innings": sched,
            # runs and innings batted within regulation, for the ratings (extra innings left out)
            "home_r9": sum(h_ls[:sched]) if played and h_ls else None,
            "away_r9": sum(a_ls[:sched]) if played and a_ls else None,
            "home_ib": min(len(h_ls), sched) if played and h_ls else None,
            "away_ib": min(len(a_ls), sched) if played and a_ls else None,
            "neutral": bool(c.get("neutralSite")),
            "venue_id": str(venue["id"]) if venue.get("id") else None,
            "venue": venue.get("fullName"),
            "venue_city": (venue.get("address") or {}).get("city"),
            "dh": dh,
            "suspended": bool(c.get("wasSuspended")),
            "note": "; ".join(notes) or None,
            "home_sp": home_sp,
            "away_sp": away_sp,
            "home_sp_name": home_sp_name,
            "away_sp_name": away_sp_name,
        }
        rows.append(row)
    return rows


def game_days(data: dict, today: dt.date | None = None) -> list[dt.date]:
    """The season's possible game days: ESPN's scoreboard calendar is a range plus a list of
    days *without* games (calendarIsWhitelist false)."""
    leagues = data.get("leagues") or [{}]
    league = leagues[0]
    calendar = league.get("calendar") or []
    season = league.get("season") or {}
    start = _day(season.get("startDate"))
    end = _day(season.get("endDate"))
    if start is None or end is None:
        return []
    off = {d for d in (_day(x) for x in calendar if isinstance(x, str)) if d}
    if today is not None:
        end = min(end, today)
    out = []
    day = start
    while day <= end:
        if day not in off:
            out.append(day)
        day += dt.timedelta(days=1)
    return out


def _day(value) -> dt.date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


# --- box scores --------------------------------------------------------------------------


def _groups(summary: dict):
    for side in (summary.get("boxscore") or {}).get("players", []):
        team_id = str((side.get("team") or {}).get("id"))
        for group in side.get("statistics", []):
            yield team_id, (group.get("type") or group.get("name") or "").lower(), group


def parse_pitching(summary: dict, game_id: str, date: str) -> list[dict]:
    """One row per pitcher who appeared, in order of appearance, the starter flagged."""
    rows = []
    for team_id, kind, group in _groups(summary):
        if kind != "pitching":
            continue
        keys = group.get("keys") or []
        for order, a in enumerate(group.get("athletes", [])):
            athlete = a.get("athlete") or {}
            if not athlete.get("id"):
                continue
            stats = dict(zip(keys, a.get("stats") or []))
            row = {
                "game_id": str(game_id), "date": date, "team_id": team_id, "athlete_id": str(athlete["id"]),
                "name": athlete.get("displayName"), "throws": athlete.get("throws"),
                "starter": bool(a.get("starter")) if a.get("starter") is not None else order == 0,
                "order": order,
                "outs": outs_from_ip(stats.get("fullInnings.partInnings")),
                **{col: _num(stats.get(key)) for key, col in _PITCHING_KEYS.items()},
                "st": None,
                "era": _num(stats.get("ERA")),
                "dec": decision(a.get("notes")),
            }
            pc_st = stats.get("pitches-strikes")
            if isinstance(pc_st, str) and "-" in pc_st:
                pc, _, st = pc_st.partition("-")
                row["pc"] = row["pc"] if row["pc"] is not None else _num(pc)
                row["st"] = _num(st)
            rows.append(row)
    # Exactly one starter per team: some old box scores flag none; the first pitcher listed started.
    for team_id in {r["team_id"] for r in rows}:
        mine = [r for r in rows if r["team_id"] == team_id]
        if sum(r["starter"] for r in mine) != 1:
            for r in mine:
                r["starter"] = r["order"] == 0
    return rows


def parse_batting(summary: dict, game_id: str, date: str) -> list[dict]:
    """One row per batter who appeared: lineup slot, position, and the counting stats."""
    rows = []
    for team_id, kind, group in _groups(summary):
        if kind != "batting":
            continue
        keys = group.get("keys") or []
        for a in group.get("athletes", []):
            athlete = a.get("athlete") or {}
            if not athlete.get("id"):
                continue
            stats = dict(zip(keys, a.get("stats") or []))
            rows.append({
                "game_id": str(game_id), "date": date, "team_id": team_id, "athlete_id": str(athlete["id"]),
                "name": athlete.get("displayName"),
                "pos": a.get("position") if isinstance(a.get("position"), str)
                else (athlete.get("position") or {}).get("abbreviation"),
                "bat_order": _num(a.get("batOrder")), "starter": bool(a.get("starter")),
                **{col: _num(stats.get(key)) for key, col in _BATTING_KEYS.items()},
                **{col: _num(stats.get(key)) for key, col in _BATTING_SEASON_KEYS.items()},
            })
    return rows


# --- benchmarks: the market and ESPN's projection ----------------------------------------


def american_to_prob(ml: float | None) -> float | None:
    if ml is None or ml != ml or ml == 0:
        return None
    return 100 / (ml + 100) if ml > 0 else -ml / (-ml + 100)


def no_vig(ml_home: float | None, ml_away: float | None) -> float | None:
    """Home win chance implied by two moneylines with the bookmaker margin removed.
    None for missing prices or a pair that can't be a pre-game line (in-play feeds, typos)."""
    ph, pa = american_to_prob(ml_home), american_to_prob(ml_away)
    if ph is None or pa is None:
        return None
    if not (0.98 <= ph + pa <= 1.15) or abs(ml_home) > 1500 or abs(ml_away) > 1500:
        return None
    return ph / (ph + pa)


def market_from_pickcenter(summary: dict) -> dict:
    """The line ESPN shows with a game: the closing moneyline where given (2026), else the
    single moneyline (2015-2023 consensus). {} when there is none (2024-2025)."""
    from mlb_predictor.ingest.espn import american

    for p in summary.get("pickcenter") or []:
        moneyline = p.get("moneyline") or {}
        home = american(((moneyline.get("home") or {}).get("close") or {}).get("odds"))
        away = american(((moneyline.get("away") or {}).get("close") or {}).get("odds"))
        if home is None or away is None:
            home = _num((p.get("homeTeamOdds") or {}).get("moneyLine"))
            away = _num((p.get("awayTeamOdds") or {}).get("moneyLine"))
        p_home = no_vig(home, away)
        if p_home is None:
            continue
        return {"market_p_home": round(p_home, 4), "market_total": _num(p.get("overUnder")),
                "ml_home": home, "ml_away": away, "market_provider": (p.get("provider") or {}).get("name")}
    return {}


def market_from_core_odds(odds: dict) -> dict:
    """The median no-vig home chance across books from ESPN's core odds (live feeds dropped;
    each book's closing price where it has one)."""
    probs, totals, names = [], [], []
    for i in odds.get("items") or []:
        name = i.get("provider") or ""
        if "live" in name.lower():
            continue
        home, away = i.get("home_close"), i.get("away_close")
        if home is None or away is None:
            home, away = i.get("home_ml"), i.get("away_ml")
        p = no_vig(home, away)
        if p is None:
            continue
        probs.append(p)
        names.append(name)
        if _num(i.get("overUnder")) and _num(i.get("overUnder")) > 4:
            totals.append(_num(i.get("overUnder")))
    if not probs:
        return {}
    return {"market_p_home": round(statistics.median(probs), 4),
            "market_total": statistics.median(totals) if totals else None,
            "market_provider": names[0] if len(names) == 1 else f"median of {len(names)} books"}


def espn_projection(predictor: dict | None, home_id: str) -> float | None:
    """ESPN's pre-game home win chance (0..1) from a core-API or summary predictor."""
    if not predictor or predictor.get("error"):
        return None

    def projection(team: dict) -> float | None:
        stats = team.get("statistics")
        if isinstance(stats, dict):
            return _num(stats.get("gameProjection"))
        return _num(team.get("gameProjection"))

    home, away = predictor.get("homeTeam") or {}, predictor.get("awayTeam") or {}
    if home.get("id") and str(home["id"]) != str(home_id) and str(away.get("id")) == str(home_id):
        home, away = away, home  # labelled the other way round
    value = projection(home)
    if value is not None:
        return round(value / 100, 4)
    value = projection(away)
    return round(1 - value / 100, 4) if value is not None else None


def parse_pregame(summary: dict) -> dict:
    """Benchmarks from a summary taken before first pitch: ESPN's projection (if the summary has
    one) and the sportsbook line."""
    comps = ((summary.get("header") or {}).get("competitions") or [{}])[0]
    home_id = next((str(c.get("id")) for c in comps.get("competitors", []) if c.get("homeAway") == "home"), None)
    out: dict[str, Any] = {"espn_home": espn_projection(summary.get("predictor"), home_id or ""),
                           "market_p_home": None, "market_total": None, "market_provider": None,
                           "ml_home": None, "ml_away": None}
    out.update(market_from_pickcenter(summary))
    return out


def summary_probables(summary: dict) -> dict[str, str | None]:
    """{'home': athlete_id, 'away': athlete_id} of the listed probable starters in a summary."""
    comps = ((summary.get("header") or {}).get("competitions") or [{}])[0]
    out: dict[str, str | None] = {"home": None, "away": None}
    for c in comps.get("competitors", []):
        out[c.get("homeAway")] = _probable(c)[0]
    return out


# --- injuries and standings ----------------------------------------------------------------


def parse_injury_list(data: dict) -> list[dict]:
    """League-wide /injuries -> one row per player."""
    rows = []
    for team in data.get("injuries", []):
        team_id = str(team.get("id"))
        for i in team.get("injuries", []):
            rows.append(_injury_row(team_id, i))
    return rows


def parse_game_injuries(summary: dict) -> list[dict]:
    rows = []
    for team in summary.get("injuries", []) or []:
        team_id = str((team.get("team") or {}).get("id"))
        for i in team.get("injuries", []):
            rows.append(_injury_row(team_id, i))
    return rows


def _injury_row(team_id: str, i: dict) -> dict:
    athlete = i.get("athlete") or {}
    details = i.get("details") or {}
    fantasy = (details.get("fantasyStatus") or {}).get("description")
    injury = " ".join(x for x in (details.get("side") if details.get("side") not in (None, "Not Specified") else None,
                                  details.get("type"), details.get("detail")) if x) or None
    return {
        "team_id": team_id,
        "athlete_id": str(athlete["id"]) if athlete.get("id") else None,
        "name": athlete.get("displayName"),
        "pos": (athlete.get("position") or {}).get("abbreviation"),
        "status": i.get("status"),
        "fantasy_status": fantasy,
        "injury": injury,
        "return_date": details.get("returnDate"),
        "comment": i.get("shortComment"),
        "updated": i.get("date"),
    }


def parse_standings(data: dict) -> list[dict]:
    """ESPN's standings feed (level=3) as divisions of rows, best first, under the two leagues:
    [{name: 'American League', abbr: 'AL', divisions: [{name: 'American League East', teams: [...]}]}]."""
    leagues = []
    for league in data.get("children", []):
        divisions = []
        for div in league.get("children", []) or [league]:
            entries = []
            for e in (div.get("standings") or {}).get("entries", []):
                stats = {}
                for s in e.get("stats", []):
                    key = s.get("name") or s.get("type") or s.get("abbreviation")
                    if key:
                        stats[key] = s.get("displayValue") if s.get("displayValue") is not None else s.get("summary")
                entries.append({
                    "abbr": (e.get("team") or {}).get("abbreviation"),
                    "name": (e.get("team") or {}).get("displayName"),
                    "wins": stats.get("wins"), "losses": stats.get("losses"),
                    "pct": stats.get("winPercent"), "gb": stats.get("divisionGamesBehind") or stats.get("gamesBehind"),
                    "seed": stats.get("playoffSeed"), "streak": stats.get("streak"),
                    "home": stats.get("Home") or stats.get("home"), "road": stats.get("Road") or stats.get("road"),
                    "last10": stats.get("Last Ten Games") or stats.get("lasttengames"),
                    "rf": stats.get("pointsFor"), "ra": stats.get("pointsAgainst"),
                    "diff": stats.get("pointDifferential") or stats.get("differential"),
                    "clincher": stats.get("clincher"),
                    "extra": stats.get("OTWins") and f"{stats.get('OTWins')}-{stats.get('OTLosses')}",
                })
            entries.sort(key=lambda r: (-_win_share(r), int(r["seed"]) if (r["seed"] or "").isdigit() else 99))
            divisions.append({"name": div.get("name"), "abbr": div.get("abbreviation"), "teams": entries})
        leagues.append({"name": league.get("name"), "abbr": league.get("abbreviation"), "divisions": divisions})
    return leagues


def _win_share(row: dict) -> float:
    w, l = (_num(row.get(k)) or 0.0 for k in ("wins", "losses"))
    games = w + l
    return w / games if games else 0.0
