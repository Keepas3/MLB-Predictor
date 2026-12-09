"""Grid-search the model's decay and shrinkage settings on the tuning seasons (backtest.TUNE_SEASONS: 2023-2025).

    uv run python scripts/tune.py            # print the tables
    uv run python scripts/tune.py --write    # put the best into config/params.json

Three stages, each keeping the best of the one before:
  1. team ratings (decay, season carry, ridge), scored without the starter layer
  2. park factors (decay, shrinkage), scored on runs error rather than log loss: a park
     moves both teams' runs alike, so it matters for the total far more than for the winner
  3. pitcher values (decay, shrinkage of each flavour), scored with the starter
     coefficients refitted for every setting
Stages 1 and 3 score log loss on 2023-2025, with sigma fitted there. The 2026 holdout is never
looked at here. Then run scripts/backtest.py --write-params to fit the starter
coefficients, sigma and the total offset.
"""

from __future__ import annotations

import dataclasses
import json
import sys
import time

from mlb_predictor import config, store
from mlb_predictor.eval import backtest
from mlb_predictor.model.engine import replay
from mlb_predictor.model.pitchers import PitcherParams
from mlb_predictor.model.predict import ModelParams


def _line(label: str, score: dict) -> str:
    return (f"{label:58s} log_loss={score['log_loss']:.5f} runs_rmse={score['runs_rmse']:.4f} "
            f"sigma={score['sigma']:.2f} k_fip={score['k_fip']:+.2f} k_ra={score['k_ra']:+.2f}")


def main() -> None:
    games = store.load_games()
    pitching = store.load_pitching()
    current = ModelParams.load()
    started = time.time()

    print("== stage 1: team ratings ==")
    rows = []
    for rp in backtest.rating_params_grid():
        _, records = replay(games, rp, current.pitcher)
        score = backtest.grid_score(records, with_starters=False)
        rows.append((score["log_loss"], rp))
        print(_line(f"xi={rp.xi} carry={rp.season_carry} ridge={rp.ridge}", score), flush=True)
    best_rating = min(rows, key=lambda r: r[0])[1]

    print("\n== stage 2: park factors ==")
    rows = []
    for rp in backtest.park_params_grid(best_rating):
        _, records = replay(games, rp, current.pitcher)
        score = backtest.grid_score(records, with_starters=False)
        rows.append((score["runs_rmse"], rp))
        print(_line(f"park_xi={rp.park_xi} park_games={rp.park_games}", score), flush=True)
    best_rating = min(rows, key=lambda r: r[0])[1]

    print("\n== stage 3: pitcher values ==")
    rows = []
    for pp in backtest.pitcher_params_grid():
        _, records = replay(games, best_rating, pp, pitching)
        score = backtest.grid_score(records, with_starters=True)
        rows.append((score["log_loss"], pp))
        print(_line(f"xi={pp.xi} shrink_fip={pp.shrink_fip} shrink_ra={pp.shrink_ra}", score), flush=True)
    best_pitcher: PitcherParams = min(rows, key=lambda r: r[0])[1]

    print(f"\nbest rating: {best_rating}\nbest pitcher: {best_pitcher}  ({time.time() - started:.0f}s)")
    if "--write" in sys.argv:
        path = config.CONFIG_DIR / "params.json"
        raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        rating = raw.get("rating", {})
        rating.update({k: v for k, v in dataclasses.asdict(best_rating).items()
                       if k in ("xi", "season_carry", "ridge", "park_xi", "park_games")})
        pitcher = raw.get("pitcher", {})
        pitcher.update({k: v for k, v in dataclasses.asdict(best_pitcher).items()
                        if k in ("xi", "shrink_fip", "shrink_ra")})
        raw["rating"], raw["pitcher"] = rating, pitcher
        path.write_text(json.dumps(raw, indent=1) + "\n", encoding="utf-8")
        print("wrote", path)


if __name__ == "__main__":
    main()
