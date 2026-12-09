"""Walk-forward backtest of the model; optionally writes the fitted coefficients.

    uv run python scripts/backtest.py                 # report only
    uv run python scripts/backtest.py --write-params  # also update config/params.json

Seasons: everything before 2023 warm-up only; 2023-2025 fit the starter coefficients, sigma and the
total offset; 2026 is the untouched holdout every number in the summary comes from.
Decay and shrinkage settings come from scripts/tune.py.

Writes reports/backtest.json (everything) and config/backtest_summary.json (the
headline numbers the website's Methodology page shows).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import sys
import time

from mlb_predictor import config, store
from mlb_predictor.eval import backtest
from mlb_predictor.model.engine import replay
from mlb_predictor.model.predict import ModelParams

KEEP = ("accuracy", "brier", "log_loss", "margin_mae", "total_mae", "n")
LABELS = {
    "model": "Model",
    "no_starters": "Model without starting pitchers",
    "always_home": "Always the home team",
    "market": "Betting market",
    "model_on_market_games": "Model (games with a market line)",
    "espn": "ESPN projection",
    "model_on_espn_games": "Model (games with an ESPN projection)",
}


def main() -> None:
    write = "--write-params" in sys.argv
    started = time.time()
    params = ModelParams.load()
    games = store.load_games()
    _, records = replay(games, params.rating, params.pitcher, store.load_pitching())
    df = backtest.frame(records)
    regular_or_post = df["season_type"].isin([2, 3])
    tune = df[df["season"].isin(backtest.TUNE_SEASONS) & regular_or_post]
    hold = df[(df["season"] == backtest.HOLDOUT_SEASON) & regular_or_post]
    starter = backtest.fit_starter(tune)
    result = backtest.evaluate(hold, tune, starter)
    current = df[(df["season"] > backtest.HOLDOUT_SEASON) & regular_or_post]
    result_current = backtest.evaluate(current, tune, starter) if len(current) > 50 else None

    report = {
        "generated": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "games": {"tune": len(tune), "holdout": len(hold), "current": len(current)},
        "holdout": result,
        "current_season_so_far": result_current,
        "rating_params": dataclasses.asdict(params.rating),
        "pitcher_params": dataclasses.asdict(params.pitcher),
    }
    (config.ROOT / "reports").mkdir(exist_ok=True)
    (config.ROOT / "reports" / "backtest.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    _print(report)

    if write:
        path = config.CONFIG_DIR / "params.json"
        raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        raw["rating"] = {**raw.get("rating", {}), "sigma": round(result["sigma"], 2),
                         "total_offset": round(result["total_offset"], 3)}
        raw["pitcher"] = {**raw.get("pitcher", {}), "k_fip": round(starter["k_fip"], 3), "k_ra": round(starter["k_ra"], 3)}
        raw["version"] = dt.date.today().isoformat()
        path.write_text(json.dumps(raw, indent=1) + "\n", encoding="utf-8")
        summary = {
            "holdout_season": config.season_label(backtest.HOLDOUT_SEASON),
            "tune_seasons": [config.season_label(s) for s in backtest.TUNE_SEASONS],
            "games": len(hold),
            "variants": {k: {"label": LABELS[k], **{m: v.get(m) for m in KEEP}}
                         for k, v in result.items() if k in LABELS and isinstance(v, dict)},
            "better_record_accuracy": result["better_record"]["accuracy"],
            "comparisons": result["comparisons"],
            "starter": {k: starter[k] for k in ("k_fip", "k_ra", "k_fip_ci", "k_ra_ci")},
            "sigma": result["sigma"],
            "total_offset": result["total_offset"],
            "calibration": result["calibration"],
            "caveat": "The backtest gives the model the pitcher who actually started; live forecasts use the "
                      "announced probable starter, which is usually but not always the same. The market line is "
                      "the closing line (just before first pitch), so it already knows the confirmed starters, "
                      "lineups and weather.",
        }
        (config.CONFIG_DIR / "backtest_summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
        print("wrote config/params.json and config/backtest_summary.json")
    print(f"done in {time.time() - started:.0f}s")


def _print(report: dict) -> None:
    print(f"games: {report['games']}")
    for label in ("holdout", "current_season_so_far"):
        res = report.get(label)
        if not res:
            continue
        st = res["starter"]
        print(f"== {label} ==  sigma={res['sigma']:.2f}  total_offset={res['total_offset']:.2f}  "
              f"k_fip={st['k_fip']:.3f} {st['k_fip_ci']}  k_ra={st['k_ra']:.3f} {st['k_ra_ci']}  "
              f"starter known={res['starter_known_share']:.3f}")
        for name, m in res.items():
            if isinstance(m, dict) and "accuracy" in m:
                extras = "  ".join(f"{k}={m[k]:.4f}" for k in ("brier", "log_loss", "margin_mae", "total_mae") if m.get(k) is not None)
                print(f"  {name:26s} n={m['n']:5d} acc={m['accuracy']:.3f}  {extras}")
        if res.get("total_vs_market"):
            t = res["total_vs_market"]
            print(f"  totals vs market (n={t['n']}): model MAE {t['model_mae']:.3f}, market MAE {t['market_mae']:.3f}")
        for name, c in res["comparisons"].items():
            print(f"  {name:26s} {c['mean_diff']:+.5f} [{c['lo']:+.5f}, {c['hi']:+.5f}]  n={c['n']}")


if __name__ == "__main__":
    main()
