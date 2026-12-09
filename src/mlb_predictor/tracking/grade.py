"""Grade locked forecasts against final scores, next to the benchmarks captured at lock time.

A postponed or cancelled game voids its locks (the makeup is a new game with new locks).
A game whose starter changed after the lock is still graded, and flagged.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from mlb_predictor.eval import metrics

HOME_BASELINE_P = 0.53  # MLB home teams win about 53% of games


def american_to_prob(ml: float | None) -> float | None:
    if ml is None or ml != ml or ml == 0:
        return None
    return 100 / (ml + 100) if ml > 0 else -ml / (-ml + 100)


def _num(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def market_home_prob(bench: dict) -> float | None:
    """The no-vig moneyline chance stored at lock time (or computed from the two moneylines)."""
    stored = _num(bench.get("market_p_home"))
    if stored is not None:
        return stored
    ph, pa = american_to_prob(_num(bench.get("ml_home"))), american_to_prob(_num(bench.get("ml_away")))
    if ph is None or pa is None or ph + pa <= 0:
        return None
    return ph / (ph + pa)


def _sp(value) -> str | None:
    if value is None or (isinstance(value, float) and value != value) or value == "":
        return None
    text = str(value)
    return text[:-2] if text.endswith(".0") else text


def best_locks(predictions: list[dict]) -> dict[str, dict]:
    """The final lock of each game if there is one, else its early lock."""
    by_game: dict[str, dict] = {}
    for p in predictions:
        current = by_game.get(p["game_id"])
        if current is None or (p["basis"] == "final" and current["basis"] != "final"):
            by_game[p["game_id"]] = p
    return by_game


def voided(predictions: list[dict], games: pd.DataFrame) -> list[str]:
    """Locked games that were postponed or cancelled."""
    status = dict(zip(games["game_id"], games["status"].astype(str)))
    return sorted(gid for gid in best_locks(predictions)
                  if any(word in status.get(gid, "") for word in ("postponed", "canceled", "cancelled")))


def graded_rows(predictions: list[dict], games: pd.DataFrame) -> pd.DataFrame:
    """One row per finished game with a lock."""
    final = games[(games["state"] == "post") & games["completed"]].set_index("game_id")
    rows = []
    for game_id, p in best_locks(predictions).items():
        if game_id not in final.index:
            continue
        g = final.loc[game_id]
        hp, ap = float(g["home_pts"]), float(g["away_pts"])
        bench = p.get("benchmarks") or {}
        locked_sp = p.get("starters") or {}
        changed = []
        for side in ("home", "away"):
            before = _sp((locked_sp.get(side) or {}).get("id"))
            actual = _sp(g[f"{side}_sp"]) if bool(g.get("has_box")) else None
            if actual and before != actual:
                changed.append(side)
        rows.append(
            {
                "game_id": game_id,
                "date": p["date"],
                "basis": p["basis"],
                "locked_at": p["locked_at"],
                "tip_utc": p["tip_utc"],
                "home_id": p["home_id"],
                "away_id": p["away_id"],
                "p_home": p["p_home"],
                "pred_home_pts": p["home_pts"],
                "pred_away_pts": p["away_pts"],
                "pred_margin": p["margin"],
                "pred_total": p["total"],
                "home_pts": hp,
                "away_pts": ap,
                "margin": hp - ap,
                "total": hp + ap,
                "won": 1.0 if hp > ap else (0.5 if hp == ap else 0.0),
                "tie": hp == ap,
                "correct": (p["p_home"] > 0.5) == (hp > ap) if hp != ap else None,
                "starter_changed": ",".join(changed) or None,
                "espn_home": _num(bench.get("espn_home")),
                "market_p_home": market_home_prob(bench),
                "market_total": _num(bench.get("market_total")),
            }
        )
    return pd.DataFrame(rows).sort_values(["date", "tip_utc"]) if rows else pd.DataFrame()


def summarize(graded: pd.DataFrame, predictions: list[dict], games: pd.DataFrame | None = None) -> dict:
    void = voided(predictions, games) if games is not None else []
    if graded.empty:
        return {"n": 0, "void": len(void)}
    won = graded["won"].to_numpy(float)
    out: dict = {
        "n": len(graded),
        "void": len(void),
        "final_locks": int((graded["basis"] == "final").sum()),
        "missed_final_locks": int((graded["basis"] != "final").sum()),
        "starter_changed": int(graded["starter_changed"].notna().sum()),
        "model": metrics.summary(graded["p_home"], won, graded["pred_margin"], graded["margin"], graded["pred_total"], graded["total"]),
        "always_home": metrics.summary(np.full(len(graded), HOME_BASELINE_P), won),
    }
    comparisons = {}
    for name, column, total_col in (("espn", "espn_home", None), ("market", "market_p_home", "market_total")):
        subset = graded[graded[column].notna()]
        if subset.empty:
            continue
        w = subset["won"].to_numpy(float)
        with_total = total_col is not None and subset[total_col].notna().all()
        bench = metrics.summary(subset[column].astype(float), w, None, None,
                                subset[total_col].astype(float) if with_total else None,
                                subset["total"] if with_total else None)
        ours = metrics.summary(subset["p_home"], w, subset["pred_margin"], subset["margin"], subset["pred_total"], subset["total"])
        comparisons[name] = {"benchmark": bench, "model": ours}
    out["head_to_head"] = comparisons
    out["calibration"] = metrics.calibration(graded["p_home"], won)
    weekly = graded.assign(week=pd.to_datetime(graded["date"]).dt.to_period("W-SUN").astype(str))
    out["weekly"] = [
        {"week": week, "n": len(g), "accuracy": metrics.summary(g["p_home"], g["won"])["accuracy"],
         "brier": float(metrics.brier(g["p_home"], g["won"]).mean())}
        for week, g in weekly.groupby("week")
    ]
    return out
