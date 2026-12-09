"""One-off history download: every game of the given seasons, with box scores.

    uv run python scripts/backfill.py                   # 2015 through today, newest season first
    uv run python scripts/backfill.py 2025 2026         # just those seasons
    uv run python scripts/backfill.py --no-box          # scores only
    uv run python scripts/backfill.py --benchmarks 2026 # ESPN's projection + core odds for these seasons

About 200 scoreboard days and 2,470 box scores per season: for 2015 to today roughly
31,000 requests, at 90 a minute about six hours. Safe to stop and rerun: finished days and
box scores are cached in cache/ and already-stored games are skipped. Writes into STATE_DIR.
"""

from __future__ import annotations

import logging
import sys
import time

from mlb_predictor import config, store
from mlb_predictor.ingest import sync

HOLDOUT_SEASON = 2026  # keep in step with eval/backtest.py


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    with_box = "--no-box" not in sys.argv
    today = config.today_et()
    if "--benchmarks" in sys.argv:
        games = store.load_games()
        for season in [int(a) for a in args] or [HOLDOUT_SEASON]:
            total = 0
            while looked := sync.fetch_benchmarks(games, [season], limit=300):
                total += looked
                store.save_games(games)
                logging.info("season %s: benchmarks for %d games so far", season, total)
        return
    seasons = [int(a) for a in args] or list(range(config.season_of(today), config.FIRST_SEASON - 1, -1))
    games = store.load_games()
    for season in seasons:
        started = time.time()
        days = sync.season_days(season, today)
        days = [d for d in days if d <= today]
        logging.info("season %s: %d game days", season, len(days))
        games = sync.sync_days(games, days, today)
        store.save_games(games)
        if with_box:
            # Box scores in chunks, saving as we go so an interrupted run keeps its progress.
            total = 0
            while filled := sync.fetch_missing_boxes(games, seasons=[season], limit=200):
                total += filled
                store.save_games(games)
                logging.info("season %s: %d box scores so far", season, total)
        logging.info("season %s done in %.0fs", season, time.time() - started)


if __name__ == "__main__":
    main()
