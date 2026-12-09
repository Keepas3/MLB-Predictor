"""Rebuild pitching/{season}.csv and batting/{season}.csv from the cached box scores, without asking ESPN.

    uv run python scripts/reparse_box.py            # every season with stored box scores
    uv run python scripts/reparse_box.py 2025 2026  # just these

For when the parser learns a new column (as it did for ESPN's season-to-date AVG/OBP/SLG and ERA):
the slimmed summaries in cache/ keep every box-score field, so the lines can be parsed again. A game
whose summary isn't in the cache keeps its old lines. Reads the cache only; never downloads.
"""

from __future__ import annotations

import logging
import sys
import time

import pandas as pd

from mlb_predictor import config, store
from mlb_predictor.ingest import espn, parse


def cached_summary(game_id: str) -> dict | None:
    path = espn._cache_file(f"{espn.BASE_URL}/summary", {"event": str(game_id)}, "sum1")
    if not path.exists():
        return None
    try:
        import json

        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    games = store.load_games()
    boxed = games[games["has_box"].astype(bool)]
    seasons = [int(a) for a in sys.argv[1:]] or sorted({int(s) for s in boxed["season"].dropna()})
    for season in seasons:
        started = time.time()
        sg = boxed[pd.to_numeric(boxed["season"], errors="coerce") == season]
        pitching, batting, missing = [], [], 0
        for g in sg.itertuples(index=False):
            summary = cached_summary(g.game_id)
            if summary is None:
                missing += 1
                continue
            pitching.extend(parse.parse_pitching(summary, g.game_id, g.date))
            batting.extend(parse.parse_batting(summary, g.game_id, g.date))
        store.append_pitching(season, pitching)  # replaces those games' lines, keeps the rest
        store.append_batting(season, batting)
        logging.info("season %s: %d games re-parsed, %d not in the cache (kept as they were), %.0fs",
                     season, len(sg) - missing, missing, time.time() - started)
    print("state:", config.STATE_DIR)


if __name__ == "__main__":
    main()
