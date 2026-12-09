"""The state files on the `data` branch (config.STATE_DIR). Plain text, append-mostly.

- games.csv: one row per ESPN event (scheduled, live, final, postponed), with the
  market line ESPN showed and ESPN's projection once known.
- pitching/{season}.csv: one row per pitcher per finished game (the model's input).
- batting/{season}.csv: one row per batter per finished game, from BATTING_FROM on
  (kept for a later lineup layer; the site shows box scores live from ESPN).
- snapshots.jsonl: what we saw before each lock (probables, injuries, ESPN, market).
- predictions.jsonl: locked forecasts. Append-only: a line is never rewritten.
- rehearsal.jsonl: spring-training locks, never graded or shown.
- state.json: what the next tick needs to decide quickly whether anything is due.

Text instead of SQLite so that git diffs stay small and readable, and nothing has to
be merged as a binary blob.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from mlb_predictor import config
from mlb_predictor.ingest.parse import BATTING_SEASON, BATTING_STATS, PITCHING_SEASON, PITCHING_STATS

BATTING_FROM = 2022  # universal DH era; older batting lines add size and no current use

GAME_COLUMNS = [
    "game_id", "season", "season_type", "date", "tip_utc", "time_valid", "state", "completed", "status",
    "status_detail", "home_id", "away_id", "home_pts", "away_pts", "home_hits", "away_hits", "home_errors",
    "away_errors", "innings", "sched_innings", "home_r9", "away_r9", "home_ib", "away_ib", "neutral", "venue_id",
    "venue", "venue_city", "dh", "suspended", "note", "home_sp", "away_sp", "home_sp_name", "away_sp_name",
    "has_box",
    # benchmarks for the backtest: the line ESPN shows with the box score, and ESPN's projection
    "mkt_p_home", "mkt_total", "mkt_provider", "espn_home",
]
PITCHING_COLUMNS = ["game_id", "date", "team_id", "athlete_id", "name", "throws", "starter", "order", *PITCHING_STATS,
                    *PITCHING_SEASON, "dec"]
BATTING_COLUMNS = ["game_id", "date", "team_id", "athlete_id", "name", "pos", "bat_order", "starter", *BATTING_STATS,
                   *BATTING_SEASON]
_ID_COLUMNS = {"game_id": str, "home_id": str, "away_id": str, "team_id": str, "athlete_id": str, "venue_id": str,
               "home_sp": str, "away_sp": str}
_BOOL_COLUMNS = ("completed", "neutral", "has_box", "time_valid", "suspended")
_KEEP_ON_UPSERT = ("has_box", "mkt_p_home", "mkt_total", "mkt_provider", "espn_home")


def state_dir() -> Path:
    return config.STATE_DIR


def _read_csv(path: Path, columns: list[str]) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=columns)
    df = pd.read_csv(path, dtype={c: t for c, t in _ID_COLUMNS.items() if c in columns}, low_memory=False)
    for column in columns:
        if column not in df.columns:
            df[column] = None
    return df[columns]


def _write_csv(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, index=False, lineterminator="\n")
    tmp.replace(path)


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "1.0"}


# --- games -----------------------------------------------------------------------------


def load_games() -> pd.DataFrame:
    df = _read_csv(state_dir() / "games.csv", GAME_COLUMNS)
    for column in _BOOL_COLUMNS:
        df[column] = df[column].map(_to_bool) if column != "time_valid" else df[column].map(
            lambda v: True if v is None or (isinstance(v, float) and v != v) else _to_bool(v))
    return df


def save_games(df: pd.DataFrame) -> None:
    df = df.sort_values(["date", "tip_utc", "game_id"], na_position="last")
    _write_csv(df[GAME_COLUMNS], state_dir() / "games.csv")


def upsert_games(games: pd.DataFrame, rows: Iterable[dict]) -> pd.DataFrame:
    """Merge scoreboard rows into `games`, keeping what was stored from the box score
    (and the benchmarks) for a game. A starter already known from a finished game is kept
    if a later scoreboard leaves the probables out."""
    rows = list(rows)
    if not rows:
        return games
    new = pd.DataFrame(rows).drop_duplicates("game_id", keep="last")
    for column in GAME_COLUMNS:
        if column not in new.columns:
            new[column] = None
    if len(games):
        old = games.set_index("game_id")
        keep = old[list(_KEEP_ON_UPSERT)]
        new = new.drop(columns=list(_KEEP_ON_UPSERT)).join(keep, on="game_id")
        for side in ("home", "away"):
            for col in (f"{side}_sp", f"{side}_sp_name"):
                prior = new["game_id"].map(old[col])
                new[col] = new[col].where(new[col].notna(), prior)
    new["has_box"] = new["has_box"].map(_to_bool)
    # A game can move date (a new start time): the newest scoreboard row wins.
    rest = games[~games["game_id"].isin(new["game_id"])] if len(games) else games
    frames = [f for f in (rest, new[GAME_COLUMNS]) if len(f)]
    return pd.concat(frames, ignore_index=True) if frames else new[GAME_COLUMNS]


def set_box(games: pd.DataFrame, game_id: str, starters: dict[str, tuple[str, str]], market: dict | None = None) -> None:
    """Mark a game's box score stored; the actual starters replace the probables."""
    index = games.index[games["game_id"] == game_id]
    if len(index) == 0:
        return
    row = games.loc[index[0]]
    for side, team_id in (("home", row["home_id"]), ("away", row["away_id"])):
        if team_id in starters:
            games.loc[index, f"{side}_sp"], games.loc[index, f"{side}_sp_name"] = starters[team_id]
    market = market or {}
    if market.get("market_p_home") is not None:
        games.loc[index, "mkt_p_home"] = market.get("market_p_home")
        games.loc[index, "mkt_total"] = market.get("market_total")
        games.loc[index, "mkt_provider"] = market.get("market_provider")
    games.loc[index, "has_box"] = True


def set_benchmarks(games: pd.DataFrame, game_id: str, market: dict | None, espn_home: float | None) -> None:
    index = games.index[games["game_id"] == game_id]
    if market and market.get("market_p_home") is not None:
        games.loc[index, "mkt_p_home"] = market["market_p_home"]
        games.loc[index, "mkt_total"] = market.get("market_total")
        games.loc[index, "mkt_provider"] = market.get("market_provider")
    if espn_home is not None:
        games.loc[index, "espn_home"] = espn_home


# --- pitching and batting lines ------------------------------------------------------------


def _lines_path(kind: str, season: int) -> Path:
    return state_dir() / kind / f"{season}.csv"


def _load_lines(kind: str, columns: list[str], seasons: Iterable[int] | None) -> pd.DataFrame:
    folder = state_dir() / kind
    if seasons is None:
        paths = sorted(folder.glob("*.csv")) if folder.exists() else []
    else:
        paths = [_lines_path(kind, s) for s in seasons]
    frames = [_read_csv(p, columns) for p in paths if p.exists()]
    frames = [f for f in frames if len(f)]
    if not frames:
        return pd.DataFrame(columns=columns)
    df = pd.concat(frames, ignore_index=True)
    if "starter" in df:
        df["starter"] = df["starter"].map(_to_bool)
    return df


def _append_lines(kind: str, columns: list[str], season: int, rows: list[dict]) -> None:
    if not rows:
        return
    path = _lines_path(kind, season)
    existing = _read_csv(path, columns)
    game_ids = {r["game_id"] for r in rows}
    existing = existing[~existing["game_id"].isin(game_ids)]
    new = pd.DataFrame(rows)[columns]
    frames = [f for f in (existing, new) if len(f)]
    combined = pd.concat(frames, ignore_index=True)
    sort = ["date", "game_id", "team_id", "order"] if "order" in columns else ["date", "game_id", "team_id", "bat_order"]
    combined = combined.sort_values(sort, kind="stable")
    _write_csv(combined, path)


def load_pitching(seasons: Iterable[int] | None = None) -> pd.DataFrame:
    return _load_lines("pitching", PITCHING_COLUMNS, seasons)


def append_pitching(season: int, rows: list[dict]) -> None:
    _append_lines("pitching", PITCHING_COLUMNS, season, rows)


def load_batting(seasons: Iterable[int] | None = None) -> pd.DataFrame:
    return _load_lines("batting", BATTING_COLUMNS, seasons)


def append_batting(season: int, rows: list[dict]) -> None:
    if season >= BATTING_FROM:
        _append_lines("batting", BATTING_COLUMNS, season, rows)


# --- json lines / state ----------------------------------------------------------------


def read_jsonl(name: str) -> list[dict]:
    path = state_dir() / name
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def append_jsonl(name: str, records: Iterable[dict]) -> int:
    records = list(records)
    if not records:
        return 0
    path = state_dir() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n")
    return len(records)


# --- past seasons' final standings (fetched once; they never change) ---------------------


def standings_path(season: int) -> Path:
    return state_dir() / "standings" / f"{season}.json"


def load_past_standings(season: int) -> list[dict] | None:
    path = standings_path(season)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def save_past_standings(season: int, leagues: list[dict]) -> None:
    path = standings_path(season)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(leagues, indent=1) + "\n", encoding="utf-8", newline="\n")


def read_state() -> dict:
    path = state_dir() / "state.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_state(state: dict) -> None:
    path = state_dir() / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
