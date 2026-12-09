"""Weekly demand forecasting at store x division grain (pure pandas / scikit-learn).

Why this grain: store x SKU x week has only 4.7% non-zero cells, so SKU-level series are
too intermittent to forecast. Store x division x week has 86% non-zero weeks (115 active
series, mean about 23 units per week) and matches the planning question of how much stock
each store needs per division. SKU-level decisions use the risk indicators in
mart_inventory_risk_store_sku.

Target: gross units sold (returns excluded). This is observed sales, which is censored by
availability. It is not unconstrained customer demand.

Strategy: direct multi-horizon (h = 1..4 weeks). A training example is (series, origin week
o, horizon h) with features known at the end of week o, calendar facts of the target week
o+h (known in advance), and target y[o+h].

Rolling-origin evaluation: for each origin o, models are re-fit on examples whose target
week is <= o (everything observable at o) and forecast targets o+1..o+4 inside the
evaluation window. This replicates real forecasting conditions and prevents leakage.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

HORIZONS = (1, 2, 3, 4)
SEED = 42

DEMAND_FEATURES = [
    "units_lag_0",
    "units_lag_1",
    "units_lag_2",
    "units_lag_3",
    "units_roll_mean_4",
    "units_roll_mean_8",
    "units_roll_std_8",
    "units_roll_max_8",
    "chain_division_units_lag_0",
    "chain_division_roll_mean_4",
    "store_total_units_lag_0",
    "returns_lag_0",
    "discounted_share_lag_0",
    "avg_unit_price_lag_0",
]
INVENTORY_FEATURES = [
    "eow_available_units_lag_0",
    "eow_discounted_share_lag_0",
    "eow_skus_in_stock_lag_0",
    "sellout_events_lag_0",
]
CALENDAR_FEATURES = [
    "tgt_n_holiday_or_event_days",
    "tgt_n_planned_closure_days",
    "tgt_back_to_school_days",
    "tgt_holiday_peak_days",
    "tgt_is_black_friday_week",
    "tgt_is_christmas_week",
    "tgt_month_of_week",
]
CATEGORICAL = ["store_code_id", "division_id"]


@dataclass(frozen=True)
class ModelSpec:
    name: str
    kind: str  # baseline | ml
    description: str
    features: tuple[str, ...] = ()


MODELS = (
    ModelSpec("naive_last_week", "baseline", "Forecast = units in the origin week"),
    ModelSpec("moving_avg_4w", "baseline", "Forecast = mean of the last 4 weeks"),
    ModelSpec("moving_avg_8w", "baseline", "Forecast = mean of the last 8 weeks"),
    ModelSpec(
        "hgb_demand_calendar",
        "ml",
        "Gradient boosting (Poisson loss) on demand history, price mix and target-week calendar",
        tuple(DEMAND_FEATURES + CALENDAR_FEATURES + CATEGORICAL + ["horizon"]),
    ),
    ModelSpec(
        "hgb_demand_calendar_inventory",
        "ml",
        "As above plus end-of-week inventory position (available units, markdown share, SKUs in stock, "
        "sell-through events)",
        tuple(DEMAND_FEATURES + INVENTORY_FEATURES + CALENDAR_FEATURES + CATEGORICAL + ["horizon"]),
    ),
)


def make_examples(features: pd.DataFrame, weekly_calendar: pd.DataFrame) -> pd.DataFrame:
    """Stack the feature table into one row per (series, origin, horizon)."""
    cal = weekly_calendar.rename(columns={c: f"tgt_{c}" for c in weekly_calendar.columns if c != "week_start"})
    frames = []
    for h in HORIZONS:
        f = features.copy()
        f["horizon"] = h
        f["target_week"] = f["origin_week"] + pd.to_timedelta(7 * h, unit="D")
        f["y"] = f[f"y_lead_{h}"]
        frames.append(f)
    ex = pd.concat(frames, ignore_index=True)
    ex = ex.merge(cal, left_on="target_week", right_on="week_start", how="left").drop(columns=["week_start"])
    for c in ("tgt_is_black_friday_week", "tgt_is_christmas_week"):
        ex[c] = ex[c].astype(float)
    ex["store_code_id"] = ex["store"].str.replace("STR-", "", regex=False).astype(int)
    ex["division_id"] = ex["division"].map({"Scholar Footwear": 0, "Femme Footwear": 1, "Junior Apparel": 2})
    return ex.drop(columns=[f"y_lead_{h}" for h in HORIZONS])


def _hgb(features: tuple[str, ...]) -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(
        loss="poisson",
        learning_rate=0.05,
        max_iter=300,
        max_leaf_nodes=15,
        min_samples_leaf=20,
        l2_regularization=1.0,
        categorical_features=[f in CATEGORICAL for f in features],
        random_state=SEED,
    )


def baseline_forecast(spec: ModelSpec, rows: pd.DataFrame) -> np.ndarray:
    column = {
        "naive_last_week": "units_lag_0",
        "moving_avg_4w": "units_roll_mean_4",
        "moving_avg_8w": "units_roll_mean_8",
    }[spec.name]
    return rows[column].to_numpy(dtype=float)


def fit_predict(spec: ModelSpec, train: pd.DataFrame, predict: pd.DataFrame) -> tuple[np.ndarray, object | None]:
    if spec.kind == "baseline":
        return baseline_forecast(spec, predict), None
    cols = list(spec.features)
    model = _hgb(spec.features)
    model.fit(train[cols], train["y"])
    return np.clip(model.predict(predict[cols]), 0, None), model


class LeakageError(AssertionError):
    pass


def check_no_leakage(train: pd.DataFrame, origin: pd.Timestamp) -> None:
    """Invariant: nothing a model trains on may be observed after the forecast origin."""
    if (train["target_week"] > origin).any() or (train["origin_week"] >= origin).any():
        raise LeakageError(f"training data for origin {origin} contains information after the origin")


def training_set(labelled: pd.DataFrame, origin: pd.Timestamp) -> pd.DataFrame:
    """All labelled examples observable at the end of ``origin`` (target week on or before it)."""
    train = labelled[labelled["target_week"] <= origin]
    check_no_leakage(train, origin)
    return train.dropna(subset=["units_roll_mean_4"])


def rolling_origin_backtest(
    examples: pd.DataFrame, window: str, first_target: pd.Timestamp, last_target: pd.Timestamp
) -> pd.DataFrame:
    """Evaluate every model on targets in [first_target, last_target] with re-fitting per origin."""
    labelled = examples.dropna(subset=["y"])
    in_window = labelled[(labelled["target_week"] >= first_target) & (labelled["target_week"] <= last_target)]
    results = []
    for origin, predict_rows in in_window.groupby("origin_week"):
        train = training_set(labelled, origin)
        for spec in MODELS:
            pred, _ = fit_predict(spec, train, predict_rows)
            results.append(
                predict_rows[["origin_week", "target_week", "horizon", "store", "division", "y"]].assign(
                    model=spec.name,
                    forecast=pred,
                    window=window,
                    train_rows=len(train),
                    train_max_target_week=train["target_week"].max(),
                )
            )
    return pd.concat(results, ignore_index=True).rename(columns={"y": "actual"})


def metrics(df: pd.DataFrame, group: list[str]) -> pd.DataFrame:
    def agg(g: pd.DataFrame) -> pd.Series:
        err = g["forecast"] - g["actual"]
        denom = g["actual"].abs().sum()
        return pd.Series(
            {
                "n": len(g),
                "actual_units": g["actual"].sum(),
                "forecast_units": g["forecast"].sum(),
                "mae": err.abs().mean(),
                "rmse": float(np.sqrt((err**2).mean())),
                "wape": err.abs().sum() / denom if denom else np.nan,
                "bias": err.sum() / denom if denom else np.nan,
            }
        )

    out = df.groupby(group).apply(agg, include_groups=False).reset_index()
    out["n"] = out["n"].astype(int)
    return out


def fit_final(examples: pd.DataFrame, spec: ModelSpec, origin: pd.Timestamp) -> tuple[pd.DataFrame, object | None]:
    """Fit on everything observable at ``origin`` and forecast h = 1..4 from that origin."""
    train = training_set(examples.dropna(subset=["y"]), origin)
    future = examples[examples["origin_week"] == origin]
    pred, model = fit_predict(spec, train, future)
    out = future[["origin_week", "target_week", "horizon", "store", "division"]].assign(model=spec.name, forecast=pred)
    return out, model
