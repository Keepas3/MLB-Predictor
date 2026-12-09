"""Rate-limited, disk-cached client for ESPN's public MLB API (site.api.espn.com).

Undocumented and keyless. Checked 2026-12-07 (PLAN.md, section 1):
- /scoreboard?dates=YYYYMMDD: one ET day of games. Date ranges return HTTP 400, and a
  whole-year query caps at 1,000 events and mixes in spring training, so history is
  fetched day by day. `leagues[0].calendar` lists the season's game days.
  Each competitor carries `probables` (the probable starting pitcher), `linescores`
  (runs by inning), hits and errors. `timeValid: false` marks a start time not set yet.
- /summary?event=ID: box score (batting and pitching per player, with the starting
  pitcher flagged), injuries, and in 2026 DraftKings lines in `pickcenter`.
- /injuries: league-wide injured list. /teams/{id}/roster: grouped into pitchers,
  catchers, infielders, outfielders and designated hitters.
- apis/v2/.../standings?level=3: standings by league and division.
- sports.core.api.espn.com .../predictor: ESPN's own win projection (2021 on);
  .../odds: lines from several books (2019 on).
- Site API responses carry `Access-Control-Allow-Origin: *`, which is why the website can
  poll live scores straight from the browser.

Summaries are slimmed before caching (play-by-play, at-bats and the win-probability
series are most of a 1 MB response and nothing here reads them).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from mlb_predictor import config
from mlb_predictor.ingest import http_session

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb"
STANDINGS_URL = "https://site.api.espn.com/apis/v2/sports/baseball/mlb"
CORE_URL = "https://sports.core.api.espn.com/v2/sports/baseball/leagues/mlb"
DEFAULT_MAX_PER_MINUTE = 90  # self-imposed courtesy limit; ESPN publishes none
HARD_MAX_PER_MINUTE = 150

# Cache lifetimes by game state: a finished game's box score never changes.
FOREVER = None
SUMMARY_TTL = {"post": FOREVER, "in": 30, "pre": 300}


def _max_per_minute() -> int:
    try:
        value = int(os.environ.get("ESPN_MAX_REQUESTS_PER_MINUTE", DEFAULT_MAX_PER_MINUTE))
    except ValueError:
        return DEFAULT_MAX_PER_MINUTE
    return max(1, min(HARD_MAX_PER_MINUTE, value))


class RateLimiter:
    """Blocks just long enough to stay under N requests per rolling minute (thread-safe)."""

    def __init__(self, max_per_minute: int):
        self.max_per_minute = max_per_minute
        self._stamps: deque[float] = deque()
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            while self._stamps and now - self._stamps[0] > 60:
                self._stamps.popleft()
            if len(self._stamps) >= self.max_per_minute:
                time.sleep(max(60 - (now - self._stamps[0]) + 0.05, 0))
            self._stamps.append(time.monotonic())


_limiter = RateLimiter(_max_per_minute())


def _cache_file(url: str, params: dict, tag: str) -> Path:
    key = hashlib.sha256(f"{url}?{sorted(params.items())}|{tag}".encode()).hexdigest()[:40]
    return config.CACHE_DIR / "espn" / key[:2] / f"{key}.json"


def get(
    url: str,
    params: dict | None = None,
    ttl_seconds: float | None = 300,
    transform: Callable[[dict], dict] | None = None,
    tag: str = "",
) -> dict:
    """GET `url` as JSON, served from disk while younger than `ttl_seconds` (None = forever).

    `transform` slims the response before it is cached and returned; `tag` must
    change whenever the transform does, so old slim copies are not reused.
    """
    params = params or {}
    path = _cache_file(url, params, tag)
    if path.exists() and (ttl_seconds is None or time.time() - path.stat().st_mtime < ttl_seconds):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass  # a half-written file from an interrupted run: fetch again
    _limiter.wait()
    response = http_session.get(url, params=params, timeout=20)
    response.raise_for_status()
    data = response.json()
    if transform is not None:
        data = transform(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return data


def scoreboard(day: dt.date, ttl_seconds: float | None = 300) -> dict:
    return get(f"{BASE_URL}/scoreboard", {"dates": day.strftime("%Y%m%d")}, ttl_seconds, _slim_scoreboard, "sb1")


def summary(event_id: str, ttl_seconds: float | None = 300) -> dict:
    return get(f"{BASE_URL}/summary", {"event": str(event_id)}, ttl_seconds, slim_summary, "sum1")


def injuries(ttl_seconds: float = 600) -> dict:
    return get(f"{BASE_URL}/injuries", None, ttl_seconds, _slim_injuries, "inj1")


def roster(team_id: str, ttl_seconds: float = 6 * 3600) -> dict:
    return get(f"{BASE_URL}/teams/{team_id}/roster", None, ttl_seconds, _slim_roster, "ros1")


def standings(ttl_seconds: float | None = 1800, season: int | None = None) -> dict:
    """This season's standings by division, or a past season's final ones."""
    params = {"level": "3", **({"season": str(season)} if season else {})}
    return get(f"{STANDINGS_URL}/standings", params, ttl_seconds, None, "st1")


def core_predictor(event_id: str, ttl_seconds: float | None = 300) -> dict:
    """ESPN's win projection for one game (an `error` object for seasons before 2021)."""
    url = f"{CORE_URL}/events/{event_id}/competitions/{event_id}/predictor"
    return get(url, None, ttl_seconds, _slim_predictor, "pred1")


def core_odds(event_id: str, ttl_seconds: float | None = 300) -> dict:
    """Every book's line for one game: open, close and current moneylines, and the total."""
    url = f"{CORE_URL}/events/{event_id}/competitions/{event_id}/odds"
    return get(url, None, ttl_seconds, _slim_odds, "odds1")


# --- slimming ---------------------------------------------------------------------------


_LINK_ID = re.compile(r"/id/(\d+)")
_UID_ID = re.compile(r"(?<![A-Za-z])a:(\d+)")  # the athlete part of "s:1~l:10~a:4873201"


def athlete_id(a: dict | None) -> str | None:
    """ESPN's athlete id. The league-wide injury list leaves out `id`; there it is only in
    the player-card links (`.../player/_/id/4873201/...`) and sometimes the `uid` (`a:4873201`)."""
    a = a or {}
    if a.get("id"):
        return str(a["id"])
    match = _UID_ID.search(a.get("uid") or "")
    if match:
        return match.group(1)
    for link in a.get("links") or []:
        match = _LINK_ID.search(link.get("href") or "") or _UID_ID.search(link.get("href") or "")
        if match:
            return match.group(1)
    return None


def _hand(value) -> str | None:
    """'L', 'R' or 'S' (switch) from ESPN's {type, abbreviation, displayValue} or a bare string."""
    if isinstance(value, dict):
        value = value.get("abbreviation") or value.get("type")
    if not value:
        return None
    text = str(value).strip().upper()
    return text[0] if text and text[0] in "LRS" else None


def _position(value) -> str | None:
    """A position abbreviation from {abbreviation: 'SP'} or a bare 'SP' (probables send the latter)."""
    if isinstance(value, dict):
        return value.get("abbreviation")
    return value if isinstance(value, str) else None


def _athlete(a: dict | None) -> dict:
    a = a or {}
    out = {
        "id": athlete_id(a),
        "displayName": a.get("displayName"),
        "shortName": a.get("shortName"),
        "position": {"abbreviation": _position(a.get("position"))},
        "jersey": a.get("jersey"),
    }
    if a.get("throws") is not None:
        out["throws"] = _hand(a.get("throws"))
    return out


def _probables(t: dict) -> list[dict]:
    out = []
    for p in t.get("probables") or []:
        athlete = p.get("athlete") or {}
        pid = athlete_id(athlete) or (str(p["playerId"]) if p.get("playerId") else None)
        out.append({
            "name": p.get("name"),
            "athlete": {**_athlete(athlete), "id": pid},
            "record": p.get("record"),
            # a list of {abbreviation, displayValue} on scoreboards; summaries send other shapes
            "statistics": [{"abbreviation": s.get("abbreviation"), "displayValue": s.get("displayValue")}
                           for s in (p.get("statistics") if isinstance(p.get("statistics"), list) else [])
                           if isinstance(s, dict)],
        })
    return out


def _slim_scoreboard(data: dict) -> dict:
    leagues = data.get("leagues") or [{}]
    league = leagues[0]
    events = []
    for e in data.get("events", []):
        comps = []
        for c in e.get("competitions", []):
            venue = c.get("venue") or {}
            comps.append(
                {
                    "id": c.get("id"),
                    "date": c.get("date"),
                    "timeValid": c.get("timeValid"),
                    "type": c.get("type"),
                    "neutralSite": c.get("neutralSite"),
                    "wasSuspended": c.get("wasSuspended"),
                    "venue": {"id": venue.get("id"), "fullName": venue.get("fullName"), "address": venue.get("address"),
                              "indoor": venue.get("indoor")},
                    "notes": c.get("notes"),
                    "status": c.get("status"),
                    "series": c.get("series"),
                    "competitors": [
                        {
                            "id": t.get("id"),
                            "homeAway": t.get("homeAway"),
                            "winner": t.get("winner"),
                            "score": t.get("score"),
                            "hits": t.get("hits"),
                            "errors": t.get("errors"),
                            "team": {k: (t.get("team") or {}).get(k) for k in ("id", "abbreviation", "displayName")},
                            "records": t.get("records"),
                            "linescores": [{"value": ls.get("value")} for ls in t.get("linescores") or []],
                            "probables": _probables(t),
                        }
                        for t in c.get("competitors", [])
                    ],
                }
            )
        events.append(
            {
                "id": e.get("id"),
                "date": e.get("date"),
                "name": e.get("name"),
                "shortName": e.get("shortName"),
                "season": e.get("season"),
                "status": e.get("status"),
                "competitions": comps,
            }
        )
    return {
        "leagues": [{"season": league.get("season"), "calendar": league.get("calendar")}],
        "day": data.get("day"),
        "events": events,
    }


def slim_summary(data: dict) -> dict:
    box = data.get("boxscore") or {}
    teams = [
        {"team": {"id": (t.get("team") or {}).get("id")}, "statistics": t.get("statistics", [])}
        for t in box.get("teams", [])
    ]
    players = []
    for side in box.get("players", []):
        groups = []
        for g in side.get("statistics", []):
            groups.append(
                {
                    "type": g.get("type") or g.get("name"),
                    "keys": g.get("keys"),
                    "labels": g.get("labels"),
                    "athletes": [
                        {
                            "athlete": _athlete(a.get("athlete")),
                            "position": _position(a.get("position")),
                            "starter": a.get("starter"),
                            "batOrder": a.get("batOrder"),
                            "active": a.get("active"),
                            "notes": a.get("notes"),
                            "stats": a.get("stats"),
                        }
                        for a in g.get("athletes", [])
                    ],
                }
            )
        players.append({"team": {"id": (side.get("team") or {}).get("id")}, "statistics": groups})
    injuries = [
        {
            "team": {"id": (t.get("team") or {}).get("id")},
            "injuries": [
                {
                    "status": i.get("status"),
                    "date": i.get("date"),
                    "athlete": _athlete(i.get("athlete")),
                    "type": i.get("type"),
                    "details": i.get("details"),
                }
                for i in t.get("injuries", [])
            ],
        }
        for t in data.get("injuries", []) or []
    ]
    header = data.get("header") or {}
    comps = header.get("competitions") or [{}]
    info = data.get("gameInfo") or {}
    return {
        "header": {
            "id": header.get("id"),
            "season": header.get("season"),
            "competitions": [
                {
                    "date": comps[0].get("date"),
                    "neutralSite": comps[0].get("neutralSite"),
                    "status": comps[0].get("status"),
                    "competitors": [
                        {
                            "id": c.get("id"),
                            "homeAway": c.get("homeAway"),
                            "score": c.get("score"),
                            "winner": c.get("winner"),
                            "hits": c.get("hits"),
                            "errors": c.get("errors"),
                            "linescores": [{"value": ls.get("value")} for ls in c.get("linescores") or []],
                            "record": c.get("record"),
                            "probables": _probables(c),
                        }
                        for c in comps[0].get("competitors", [])
                    ],
                }
            ],
        },
        "boxscore": {"teams": teams, "players": players},
        "injuries": injuries,
        "predictor": data.get("predictor"),
        "pickcenter": [
            {
                k: p.get(k)
                for k in ("provider", "details", "overUnder", "spread", "homeTeamOdds", "awayTeamOdds", "moneyline")
            }
            for p in (data.get("pickcenter") or [])
        ],
        "gameInfo": {"venue": (info.get("venue") or {}).get("fullName"), "venue_id": (info.get("venue") or {}).get("id")},
    }


def _slim_injuries(data: dict) -> dict:
    return {
        "timestamp": data.get("timestamp"),
        "injuries": [
            {
                "id": t.get("id"),
                "displayName": t.get("displayName"),
                "injuries": [
                    {
                        "id": i.get("id"),
                        "status": i.get("status"),
                        "date": i.get("date"),
                        "shortComment": i.get("shortComment"),
                        "athlete": _athlete(i.get("athlete")),
                        "type": i.get("type"),
                        "details": i.get("details"),
                    }
                    for i in t.get("injuries", [])
                ],
            }
            for t in data.get("injuries", [])
        ],
    }


def _slim_roster(data: dict) -> dict:
    """MLB rosters come grouped (Pitchers, Catchers, Infielders, Outfielders, Designated Hitter);
    flattened here with the group kept on each player."""
    athletes = []
    for group in data.get("athletes", []):
        items = group.get("items") if isinstance(group, dict) and "items" in group else [group]
        unit = group.get("position") if isinstance(group, dict) and "items" in group else None
        for a in items or []:
            athletes.append({
                **_athlete(a),
                "throws": _hand(a.get("throws")),
                "bats": _hand(a.get("bats")),
                "unit": unit,
                "age": a.get("age"),
                "height": a.get("displayHeight"),
                "weight": a.get("displayWeight"),
                "experience": (a.get("experience") or {}).get("years"),
                "headshot": bool((a.get("headshot") or {}).get("href")),
                "status": (a.get("status") or {}).get("type"),
                "injuries": [{"status": i.get("status"), "date": i.get("date")} for i in a.get("injuries", [])],
            })
    return {"team": {"id": (data.get("team") or {}).get("id")}, "athletes": athletes}


def _slim_predictor(data: dict) -> dict:
    if data.get("error"):
        return {"error": data["error"]}

    def side(team: dict | None) -> dict:
        team = team or {}
        ref = (team.get("team") or {}).get("$ref") or ""
        match = re.search(r"/teams/(\d+)", ref)
        stats = {s.get("name"): s.get("value", s.get("displayValue")) for s in team.get("statistics", [])}
        return {"id": match.group(1) if match else None, "statistics": stats}

    return {"lastModified": data.get("lastModified"), "homeTeam": side(data.get("homeTeam")),
            "awayTeam": side(data.get("awayTeam"))}


def american(value) -> float | None:
    """An American price from ESPN's odds shapes: {american: '-137'}, {odds: '+114'}, 'EVEN' or a number."""
    if isinstance(value, dict):
        value = value.get("american") or value.get("alternateDisplayValue") or value.get("odds")
    if value is None or value == "":
        return None
    text = str(value).strip().replace("+", "")
    if text.lower() == "even":
        return 100.0
    try:
        return float(text)
    except ValueError:
        return None


def _slim_odds(data: dict) -> dict:
    items = []
    for i in data.get("items", []) or []:
        provider = i.get("provider") or {}
        row = {"provider": provider.get("name"), "provider_id": provider.get("id"), "details": i.get("details"),
               "overUnder": i.get("overUnder")}
        for side in ("home", "away"):
            odds = i.get(f"{side}TeamOdds") or {}
            row[f"{side}_ml"] = american(odds.get("moneyLine"))
            row[f"{side}_open"] = american((odds.get("open") or {}).get("moneyLine"))
            row[f"{side}_close"] = american((odds.get("close") or {}).get("moneyLine"))
        items.append(row)
    return {"items": items}
