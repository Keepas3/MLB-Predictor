"""Paths, team table and tuned parameters.

Everything the pipeline reads or writes lives under four folders, each overridable
by an environment variable so GitHub Actions (and tests) can point them elsewhere:

- STATE_DIR: the `data` branch, checked out as a worktree. Append-only text files
  (games, pitching and batting lines, snapshots, locked predictions). The record of truth.
- CACHE_DIR: raw/slimmed ESPN responses. Disposable; speeds up local backfills.
- SITE_DATA_DIR: JSON the website reads. Regenerated on every export.
- CONFIG_DIR: hand-written tables (teams) and tuned model parameters.
"""

from __future__ import annotations

import datetime as dt
import json
import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
STATE_DIR = Path(os.environ.get("MLB_STATE_DIR", ROOT / "state"))
CACHE_DIR = Path(os.environ.get("MLB_CACHE_DIR", ROOT / "cache"))
SITE_DATA_DIR = Path(os.environ.get("MLB_SITE_DATA_DIR", ROOT / "web" / "public" / "data"))

# Games are filed under their US Eastern date of first pitch, as ESPN and MLB do.
ET = ZoneInfo("America/New_York")

# A season is one calendar year: spring training in February and March, the regular
# season from late March, the postseason in October (sometimes into early November).
# History starts in 2015 (about 2,470 games a season).
FIRST_SEASON = 2015


def season_label(season: int) -> str:
    return str(season)


def season_of(day: dt.date) -> int:
    return day.year


def today_et(now: dt.datetime | None = None) -> dt.date:
    now = now or dt.datetime.now(dt.UTC)
    return now.astimezone(ET).date()


@dataclass(frozen=True)
class Team:
    id: str
    abbr: str
    name: str
    short_name: str
    location: str
    color: str | None
    alt_color: str | None
    league: str  # "AL" or "NL"
    division: str  # "East", "Central" or "West"
    tz: str


@cache
def _teams_doc() -> dict:
    return json.loads((CONFIG_DIR / "teams.json").read_text(encoding="utf-8"))


@cache
def teams() -> dict[str, Team]:
    """The 30 franchises keyed by ESPN team id (a string, as ESPN sends it)."""
    return {t["id"]: Team(**t) for t in _teams_doc()["teams"]}


@cache
def team_by_abbr() -> dict[str, Team]:
    return {t.abbr: t for t in teams().values()}


def is_franchise(team_id: str | int | None) -> bool:
    """False for All-Star teams, split-squad oddities and anything else that isn't one of the 30."""
    return team_id is not None and str(team_id) in teams()


@cache
def params() -> dict:
    """Tuned model parameters (written by scripts/tune.py, reviewed by hand)."""
    path = CONFIG_DIR / "params.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
