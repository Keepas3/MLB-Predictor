"""Turn a matchup (team ratings, park, both starters) into the published forecast, with every step.

    home runs = (league + home/2 + home offense - away prevention) x park + away starter's adjustment
    away runs = (league - home/2 + away offense - home prevention) x park + home starter's adjustment
    total     = home runs + away runs + total_offset
    P(home win) = Phi(margin / sigma)

Bullpen fatigue, lineups (rested regulars), platoon splits, travel and weather would slot in
here as extra steps, each kept only if the backtest shows it helps.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from mlb_predictor import config
from mlb_predictor.model.pitchers import PitcherParams, StarterView
from mlb_predictor.model.ratings import RatingParams, norm_cdf


@dataclass
class ModelParams:
    rating: RatingParams = field(default_factory=RatingParams)
    pitcher: PitcherParams = field(default_factory=PitcherParams)
    version: str = "0"

    @classmethod
    def load(cls) -> ModelParams:
        raw = config.params()
        return cls(rating=RatingParams(**raw.get("rating", {})), pitcher=PitcherParams(**raw.get("pitcher", {})),
                   version=raw.get("version", "0"))

    def to_json(self) -> dict:
        return asdict(self)


def starter_adjustment(params: ModelParams, view: StarterView) -> float:
    """Runs the starter adds to what his team allows tonight (negative: better than the usual rotation)."""
    d_fip, d_ra = view.deltas()
    return params.pitcher.k_fip * d_fip + params.pitcher.k_ra * d_ra


def combine(params: ModelParams, matchup: dict) -> dict:
    """Final forecast from a matchup (engine.ReplayState.matchup). Returns numbers + breakdown."""
    base = matchup["base"]
    home_sp, away_sp = matchup["home_sp"], matchup["away_sp"]
    adj_home_sp = starter_adjustment(params, home_sp)  # runs the visitors gain from the home starter
    adj_away_sp = starter_adjustment(params, away_sp)
    home_runs = max(base["home_pts"] + adj_away_sp, 0.5)
    away_runs = max(base["away_pts"] + adj_home_sp, 0.5)
    margin = home_runs - away_runs
    total = home_runs + away_runs + params.rating.total_offset
    steps = [
        {"label": "Team ratings", "margin": base["margin"] - base["home_field"],
         "total": base["total"] - base["park_runs"]},
        {"label": "Park", "margin": 0.0, "total": base["park_runs"]},
        {"label": "Home field", "margin": base["home_field"], "total": 0.0},
        {"label": "Starting pitchers", "margin": adj_away_sp - adj_home_sp, "total": adj_away_sp + adj_home_sp},
    ]
    if params.rating.total_offset:
        steps.append({"label": "Scoring level", "margin": 0.0, "total": params.rating.total_offset})
    p_home = norm_cdf(margin / params.rating.sigma)
    return {
        "p_home": p_home,
        "margin": margin,
        "total": total,
        "home_pts": home_runs + params.rating.total_offset / 2,
        "away_pts": away_runs + params.rating.total_offset / 2,
        "park": matchup["park"],
        "steps": steps,
        "starters": {"home": _starter_json(home_sp, adj_home_sp, params), "away": _starter_json(away_sp, adj_away_sp, params)},
    }


def _starter_json(v: StarterView, adjustment: float, params: ModelParams) -> dict:
    k_fip, k_ra = params.pitcher.k_fip, params.pitcher.k_ra
    scale = k_fip + k_ra or 1.0
    return {
        "id": v.athlete_id,
        "name": v.name,
        "throws": v.throws,
        "known": v.known,
        # runs per nine vs an average starter, on the model's scale (negative = better)
        "value": round((k_fip * v.v_fip + k_ra * v.v_ra) / scale, 2) if v.known else None,
        "rotation": round((k_fip * v.rotation_fip + k_ra * v.rotation_ra) / scale, 2),
        "exp_ip": round(v.exp_outs / 3, 1),
        "starts": v.starts,
        "runs": round(adjustment, 2),  # runs added to what his team allows tonight
    }


def record_forecast(params: ModelParams, rec: dict) -> dict:
    """The forecast the model made, walking forward, for a replayed game (engine pregame record):
    the same arithmetic as `combine`, for the archive and the backtest."""
    k_fip, k_ra = params.pitcher.k_fip, params.pitcher.k_ra
    adj_home_sp = k_fip * rec["hsp_fip"] + k_ra * rec["hsp_ra"]  # runs the visitors gain from the home starter
    adj_away_sp = k_fip * rec["asp_fip"] + k_ra * rec["asp_ra"]
    home_runs = max(rec["base_home"] + adj_away_sp, 0.5)
    away_runs = max(rec["base_away"] + adj_home_sp, 0.5)
    margin = home_runs - away_runs
    offset = params.rating.total_offset
    return {
        "p_home": norm_cdf(margin / params.rating.sigma),
        "margin": margin,
        "total": home_runs + away_runs + offset,
        "home_pts": home_runs + offset / 2,
        "away_pts": away_runs + offset / 2,
        "starter_runs": {"home": adj_home_sp, "away": adj_away_sp},
    }
