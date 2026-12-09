"""Walk-forward backtest: tune on some seasons, judge on a held-out one.

Every record comes from `engine.replay`, so each game is predicted only from games
before its date (ratings, park factors and pitcher values as of that morning). The
holdout season is never used to choose anything.

Seasons: whatever is on file before 2023 warms the state up (in the draft that is 2022 only;
with a backfill from 2015, 2020's 60 games and 7-inning doubleheaders only feed it); 2023-2025
fit the starter coefficients, sigma and the total offset and choose the decay/ridge settings
(scripts/tune.py); 2026 is the holdout. With 2015-2021 backfilled, 2022 can join the tuning
seasons.

The starter coefficients come from a regression of each side's regulation runs per nine,
minus what team ratings and park predicted, on the opposing starter's two features
(fip and runs-allowed, each already scaled by his expected share of the game).

Benchmarks: always the home team, the team with the better record so far, the betting
market (moneyline without the bookmaker's margin: ESPN's consensus line in 2015-2023,
the books' closing line from ESPN's odds feed in 2026) and ESPN's own projection.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from mlb_predictor.eval import metrics
from mlb_predictor.model.pitchers import PitcherParams
from mlb_predictor.model.ratings import RatingParams

WARMUP_SEASONS = tuple(range(2015, 2023))
TUNE_SEASONS = (2023, 2024, 2025)
HOLDOUT_SEASON = 2026  # never used for fitting anything
MIN_RUNS = 0.5  # floor on a side's predicted runs, as in predict.combine


def frame(records: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(records)
    df["won"] = np.where(df["margin"] > 0, 1.0, np.where(df["margin"] < 0, 0.0, 0.5))
    for col in ("mkt_p_home", "mkt_total", "espn_home"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def phi(x) -> np.ndarray:
    return 0.5 * (1.0 + np.vectorize(math.erf)(np.asarray(x, float) / math.sqrt(2.0)))


def fit_sigma(margin_pred: np.ndarray, won: np.ndarray) -> float:
    grid = np.arange(2.0, 9.01, 0.05)
    losses = [metrics.log_loss(phi(margin_pred / s), won).mean() for s in grid]
    return float(grid[int(np.argmin(losses))])


def starter_design(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Stacked rows, one per side: (X = opposing starter's [fip, ra] deltas, y = runs/9 - base, weight)."""
    X = np.vstack([df[["asp_fip", "asp_ra"]].to_numpy(float), df[["hsp_fip", "hsp_ra"]].to_numpy(float)])
    y = np.concatenate([(df["home_r9"] - df["base_home"]).to_numpy(float), (df["away_r9"] - df["base_away"]).to_numpy(float)])
    w = np.concatenate([df["home_w"].to_numpy(float), df["away_w"].to_numpy(float)])
    return X, y, w


def fit_starter(tune: pd.DataFrame, resamples: int = 300) -> dict:
    """k_fip and k_ra by weighted least squares (no intercept) with bootstrap intervals."""
    X, y, w = starter_design(tune)
    keep = np.isfinite(y) & np.isfinite(X).all(axis=1) & (w > 0)
    sw = np.sqrt(w[keep])
    coef, lo, hi = metrics.bootstrap_coefs(X[keep] * sw[:, None], y[keep] * sw, resamples=resamples)
    return {"k_fip": float(coef[0]), "k_ra": float(coef[1]),
            "k_fip_ci": [float(lo[0]), float(hi[0])], "k_ra_ci": [float(lo[1]), float(hi[1])],
            "rows": int(keep.sum())}


def predicted(df: pd.DataFrame, k_fip: float, k_ra: float) -> tuple[np.ndarray, np.ndarray]:
    """(margin, total) per game with the starter layer at these coefficients (0, 0 = base model)."""
    home = np.maximum(df["base_home"].to_numpy(float) + k_fip * df["asp_fip"].to_numpy(float) + k_ra * df["asp_ra"].to_numpy(float), MIN_RUNS)
    away = np.maximum(df["base_away"].to_numpy(float) + k_fip * df["hsp_fip"].to_numpy(float) + k_ra * df["hsp_ra"].to_numpy(float), MIN_RUNS)
    return home - away, home + away


def better_record_pick(df: pd.DataFrame) -> np.ndarray:
    picks = []
    for (hw, hl, ht), (aw, al, at) in zip(df["home_record"], df["away_record"]):
        hp = (hw + ht / 2) / (hw + hl + ht) if hw + hl + ht else 0.5
        ap = (aw + at / 2) / (aw + al + at) if aw + al + at else 0.5
        picks.append(1.0 if hp >= ap else 0.0)
    return np.array(picks)


def _cmp(a: np.ndarray, b: np.ndarray, won: np.ndarray) -> dict:
    mean, lo, hi = metrics.paired_bootstrap(metrics.log_loss(a, won), metrics.log_loss(b, won))
    return {"mean_diff": mean, "lo": lo, "hi": hi, "n": int(len(won))}


def evaluate(df: pd.DataFrame, tune: pd.DataFrame, starter: dict | None = None) -> dict:
    """The model, the model without starters, and the benchmarks on `df`.
    Starter coefficients, sigma and the total offset are all fitted on `tune`."""
    starter = starter or fit_starter(tune)
    k_fip, k_ra = starter["k_fip"], starter["k_ra"]
    won = df["won"].to_numpy(float)
    tune_won = tune["won"].to_numpy(float)

    out: dict = {"starter": starter}
    probs: dict[str, np.ndarray] = {}
    for name, (kf, kr) in (("model", (k_fip, k_ra)), ("no_starters", (0.0, 0.0))):
        t_margin, t_total = predicted(tune, kf, kr)
        sigma = fit_sigma(t_margin, tune_won)
        offset = float((tune["total"].to_numpy(float) - t_total).mean())
        margin, total = predicted(df, kf, kr)
        probs[name] = phi(margin / sigma)
        out[name] = metrics.summary(probs[name], won, margin, df["margin"], total + offset, df["total"])
        out[name].update({"sigma": sigma, "total_offset": offset})
    out["sigma"], out["total_offset"] = out["model"]["sigma"], out["model"]["total_offset"]

    home_rate = float(tune_won.mean())
    probs["always_home"] = np.full(len(df), home_rate)
    out["always_home"] = metrics.summary(probs["always_home"], won)
    better = better_record_pick(df)
    out["better_record"] = {"n": len(df), "accuracy": float(np.mean(np.where(won == 0.5, 0.5, better == won)))}

    comparisons = {
        "model vs no starters": _cmp(probs["model"], probs["no_starters"], won),
        "model vs always home": _cmp(probs["model"], probs["always_home"], won),
    }
    for bench, col in (("market", "mkt_p_home"), ("espn", "espn_home")):
        p = df[col].to_numpy(float)
        has = np.isfinite(p)
        if has.sum() < 50:
            continue
        out[bench] = metrics.summary(p[has], won[has])
        out[f"model_on_{bench}_games"] = metrics.summary(probs["model"][has], won[has])
        comparisons[f"model vs {bench}"] = _cmp(probs["model"][has], p[has], won[has])
    has_total = np.isfinite(df["mkt_total"].to_numpy(float))
    if has_total.sum() >= 50:
        margin, total = predicted(df, k_fip, k_ra)
        actual = df["total"].to_numpy(float)
        out["total_vs_market"] = {
            "n": int(has_total.sum()),
            "model_mae": float(np.mean(np.abs(total[has_total] + out["total_offset"] - actual[has_total]))),
            "market_mae": float(np.mean(np.abs(df["mkt_total"].to_numpy(float)[has_total] - actual[has_total]))),
        }
    out["comparisons"] = comparisons
    out["calibration"] = metrics.calibration(probs["model"], won)
    out["starter_known_share"] = float(np.mean(np.concatenate([df["hsp_known"].astype(bool), df["asp_known"].astype(bool)])))
    return out


# ---- tuning (scripts/tune.py) ----

def grid_score(records: list[dict], with_starters: bool) -> dict:
    """Quality of one parameter setting on the tuning seasons: log loss with sigma (and,
    with starters, the starter coefficients) fitted on those same seasons."""
    df = frame(records)
    tune = df[df["season"].isin(TUNE_SEASONS)]
    won = tune["won"].to_numpy(float)
    starter = fit_starter(tune, resamples=1) if with_starters else {"k_fip": 0.0, "k_ra": 0.0}
    margin, total = predicted(tune, starter["k_fip"], starter["k_ra"])
    sigma = fit_sigma(margin, won)
    X, y, w = starter_design(tune)
    pred = X @ np.array([starter["k_fip"], starter["k_ra"]])
    return {
        "log_loss": float(metrics.log_loss(phi(margin / sigma), won).mean()),
        "runs_rmse": float(math.sqrt(np.average((y - pred) ** 2, weights=w))),
        "sigma": sigma,
        "k_fip": starter["k_fip"],
        "k_ra": starter["k_ra"],
        "n": len(tune),
    }


def rating_params_grid() -> list[RatingParams]:
    grid = []
    for xi in (0.002, 0.004, 0.006, 0.009, 0.013):
        for carry in (0.3, 0.5, 0.7):
            for ridge in (20.0, 40.0, 80.0, 160.0):
                grid.append(RatingParams(xi=xi, season_carry=carry, ridge=ridge))
    return grid


def park_params_grid(base: RatingParams) -> list[RatingParams]:
    from dataclasses import replace

    return [replace(base, park_xi=px, park_games=pg) for px in (0.0003, 0.0007, 0.0015) for pg in (60.0, 120.0, 250.0, 500.0)]


def pitcher_params_grid() -> list[PitcherParams]:
    grid = []
    for xi in (0.0005, 0.001, 0.0019):
        for shrink_fip in (60.0, 120.0, 240.0):
            for shrink_ra in (100.0, 200.0, 400.0):
                grid.append(PitcherParams(xi=xi, shrink_fip=shrink_fip, shrink_ra=shrink_ra))
    return grid
