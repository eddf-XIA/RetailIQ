"""Forecasting step: backtest, model selection, forward forecasts, replenishment mart.

Reads Gold ``feature_store_division_weekly``, ``dim_date`` and ``mart_store_division_weekly``.
Writes Gold Delta tables:

``forecast_backtest``                 every (window, origin, target, horizon, series, model) forecast vs actual
``forecast_metrics``                  MAE / RMSE / WAPE / bias by window, model and breakdown
``forecast_future``                   champion forecasts for the 4 weeks after the last complete week,
                                      with empirical 80% intervals
``forecast_model_registry``           model specs, features, parameters, selection result
``mart_replenishment_store_division`` current available stock vs forecast demand -> weeks of cover and a
                                      rule-based planning action (decision support)

Model selection uses a validation window (8 weeks) that precedes the test window (the last
8 complete weeks). The test window is used only for reporting.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from retailiq.config import Settings
from retailiq.forecasting import models as M
from retailiq.forecasting import report
from retailiq.lakehouse import calendar, delta_io
from retailiq.logging_utils import get_logger, log

LOGGER = get_logger("forecast")
WINDOW_WEEKS = 8
# Planning thresholds in weeks of forecast cover. Lead times are not in the source data,
# so these are configurable planning parameters, not measured values.
COVER_BANDS = (
    (4, "Prioritize replenishment review"),
    (12, "Monitor"),
    (26, "Hold or reduce inbound"),
    (float("inf"), "Markdown or transfer review"),
)
MIN_WEEKLY_UNITS = 1.0  # below one forecast unit per week, cover ratios are not meaningful


def _to_spark(spark: SparkSession, pdf: pd.DataFrame):
    out = pdf.copy()
    for c in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[c]):
            out[c] = out[c].dt.date
    return spark.createDataFrame(out)


def load_inputs(spark: SparkSession, settings: Settings) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    feats = delta_io.read(spark, settings, "gold", "feature_store_division_weekly").toPandas()
    feats["origin_week"] = pd.to_datetime(feats["origin_week"])
    dim_date = delta_io.read(spark, settings, "gold", "dim_date").toPandas()
    weekly_cal = calendar.weekly_calendar_features(dim_date)
    weekly_cal["week_start"] = pd.to_datetime(weekly_cal["week_start"])
    weekly = delta_io.read(spark, settings, "gold", "mart_store_division_weekly").toPandas()
    weekly["week_start"] = pd.to_datetime(weekly["week_start"])
    return feats, weekly_cal, weekly


def _scale(forecast: pd.Series) -> pd.Series:
    """Poisson-type error scale for weekly unit counts: sqrt(max(forecast, 1))."""
    return np.sqrt(np.maximum(forecast, 1.0))


def empirical_intervals(backtest: pd.DataFrame, champion: str) -> pd.DataFrame:
    """Quantiles of scaled residuals z = (actual - forecast) / sqrt(max(forecast, 1)) by horizon.

    Count errors grow roughly with the square root of the level, so scaling makes residuals
    comparable across small and large series; additive residuals pooled by volume band were too
    narrow for mid-size series in the lowest band. Interval = forecast + q * scale, clipped at 0.
    """
    r = backtest[backtest["model"] == champion]
    z = (r["actual"] - r["forecast"]) / _scale(r["forecast"])
    return z.groupby(r["horizon"]).quantile([0.1, 0.9]).unstack().rename(columns={0.1: "q10", 0.9: "q90"})


def interval_coverage(backtest: pd.DataFrame, champion: str, q: pd.DataFrame) -> float:
    """Share of backtest actuals inside the 80% interval (calibration check on the evaluation windows)."""
    r = backtest[backtest["model"] == champion].join(q, on="horizon")
    lo = np.clip(r["forecast"] + r["q10"] * _scale(r["forecast"]), 0, None)
    hi = r["forecast"] + r["q90"] * _scale(r["forecast"])
    return float(((r["actual"] >= lo) & (r["actual"] <= hi)).mean())


def replenishment(future: pd.DataFrame, weekly: pd.DataFrame, data_end: pd.Timestamp) -> pd.DataFrame:
    last_week = weekly["week_start"].max()
    position = weekly[weekly["week_start"] == last_week][
        ["store", "division", "eow_available_units", "eow_available_retail_value", "eow_skus_in_stock"]
    ]
    recent = (
        weekly[weekly["is_complete_week"]]
        .sort_values("week_start")
        .groupby(["store", "division"])
        .tail(8)
        .groupby(["store", "division"])["gross_units"]
        .mean()
        .rename("actual_weekly_units_8w")
    )
    # Align demand with the stock snapshot: on-hand is measured at the end of the data end date, so only
    # target weeks that start after it count. The week containing the data end date (horizon 1 here,
    # 5 of 7 days already elapsed) is excluded rather than pro-rated. Per-week prediction intervals are
    # not summed: a sum of marginal bounds is not a calibrated multi-week interval.
    after = future[pd.to_datetime(future["target_week"]) > data_end]
    fc = after.groupby(["store", "division"]).agg(
        forecast_units_next_3w=("forecast", "sum"),
        forecast_weekly_units=("forecast", "mean"),
        forecast_weeks_used=("target_week", "nunique"),
        demand_window_start=("target_week", "min"),
    )
    out = position.merge(fc, on=["store", "division"], how="outer").merge(recent, on=["store", "division"], how="left")
    out = out.fillna({"eow_available_units": 0, "eow_available_retail_value": 0})
    out["weeks_of_cover_forecast"] = np.where(
        out["forecast_weekly_units"] > 0, out["eow_available_units"] / out["forecast_weekly_units"], np.nan
    )
    out["units_short_vs_3w_forecast"] = np.maximum(out["forecast_units_next_3w"] - out["eow_available_units"], 0)

    def action(row: pd.Series) -> str:
        if not row["forecast_weekly_units"] >= MIN_WEEKLY_UNITS:
            return "Negligible forecast demand"
        return next(label for limit, label in COVER_BANDS if row["weeks_of_cover_forecast"] < limit)

    out["planning_action"] = out.apply(action, axis=1)
    out["as_of_date"] = data_end.date()
    out["eow_available_retail_value"] = out["eow_available_retail_value"].astype(float)
    return out


def run(spark: SparkSession, settings: Settings) -> dict:
    spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "true")
    feats, weekly_cal, weekly = load_inputs(spark, settings)
    examples = M.make_examples(feats, weekly_cal)
    last_complete = feats["origin_week"].max()
    test_first = last_complete - pd.Timedelta(weeks=WINDOW_WEEKS - 1)
    val_last = test_first - pd.Timedelta(weeks=1)
    val_first = val_last - pd.Timedelta(weeks=WINDOW_WEEKS - 1)

    backtest = pd.concat(
        [
            M.rolling_origin_backtest(examples, "validation", val_first, val_last),
            M.rolling_origin_backtest(examples, "test", test_first, last_complete),
        ],
        ignore_index=True,
    )
    overall = M.metrics(backtest, ["window", "model"])
    val = overall[overall["window"] == "validation"].sort_values("wape")
    champion = val.iloc[0]["model"]
    spec = next(s for s in M.MODELS if s.name == champion)

    breakdowns = []
    for level, cols in (("overall", []), ("horizon", ["horizon"]), ("division", ["division"]), ("store", ["store"])):
        m = M.metrics(backtest, ["window", "model", *cols])
        m["level"] = level
        m["segment"] = m[cols[0]].astype(str) if cols else "all"
        breakdowns.append(m.drop(columns=cols))
    # Accuracy when store forecasts are summed to chain x division (aggregation benefit).
    chain = backtest.groupby(["window", "model", "target_week", "horizon", "division"], as_index=False)[
        ["actual", "forecast"]
    ].sum()
    cm = M.metrics(chain, ["window", "model", "division"]).assign(level="chain_division")
    cm["segment"] = cm.pop("division")
    breakdowns.append(cm)
    metrics_df = pd.concat(breakdowns, ignore_index=True)
    metrics_df["is_champion"] = metrics_df["model"] == champion

    # Forward forecasts from the last complete week, refit on all observable data.
    future, model = M.fit_final(examples, spec, last_complete)
    q = empirical_intervals(backtest, champion)
    # Out-of-sample calibration: quantiles fitted on the validation window, coverage measured on the test window.
    q_val = empirical_intervals(backtest[backtest["window"] == "validation"], champion)
    coverage = interval_coverage(backtest[backtest["window"] == "test"], champion, q_val)
    future = future.join(q, on="horizon")
    future["lo80"] = np.clip(future["forecast"] + future["q10"] * _scale(future["forecast"]), 0, None)
    future["hi80"] = np.clip(future["forecast"] + future["q90"] * _scale(future["forecast"]), 0, None)
    future = future.drop(columns=["q10", "q90"])
    partial = weekly[~weekly["is_complete_week"] & (weekly["week_start"] > last_complete)]
    future = future.merge(
        partial[["store", "division", "week_start", "gross_units", "trading_days"]].rename(
            columns={
                "week_start": "target_week",
                "gross_units": "partial_actual_units",
                "trading_days": "partial_actual_days",
            }
        ),
        on=["store", "division", "target_week"],
        how="left",
    )

    data_end = pd.Timestamp(
        delta_io.read(spark, settings, "silver", "sales_line").agg(F.max("transaction_date")).collect()[0][0]
    )
    repl = replenishment(future, weekly, data_end)

    registry = pd.DataFrame(
        [
            {
                "model": s.name,
                "kind": s.kind,
                "description": s.description,
                "features": json.dumps(list(s.features)),
                "params": json.dumps(M._hgb(s.features).get_params() if s.kind == "ml" else {}, default=str),
                "is_champion": s.name == champion,
                "selection_rule": "lowest WAPE on validation window",
                "validation_window": f"{val_first.date()}..{val_last.date()}",
                "test_window": f"{test_first.date()}..{last_complete.date()}",
                "random_seed": M.SEED,
                "forecast_origin": str(last_complete.date()),
            }
            for s in M.MODELS
        ]
    )

    gp = lambda t: delta_io.path(settings, "gold", t)  # noqa: E731
    delta_io.overwrite(_to_spark(spark, backtest), gp("forecast_backtest"), replace_schema=True)
    delta_io.overwrite(_to_spark(spark, metrics_df), gp("forecast_metrics"), replace_schema=True)
    delta_io.overwrite(_to_spark(spark, future), gp("forecast_future"), replace_schema=True)
    delta_io.overwrite(_to_spark(spark, registry), gp("forecast_model_registry"), replace_schema=True)
    delta_io.overwrite(_to_spark(spark, repl), gp("mart_replenishment_store_division"), replace_schema=True)

    out_dir = Path(settings.local_reports_dir, "forecasting")
    report.write(
        out_dir,
        backtest,
        metrics_df,
        future,
        repl,
        registry,
        champion,
        model,
        spec,
        (val_first, val_last),
        (test_first, last_complete),
        feats,
        coverage,
    )
    test = overall[overall["window"] == "test"].set_index("model")
    summary = {
        "champion": champion,
        "validation_wape": round(float(val.iloc[0]["wape"]), 4),
        "test_wape": {k: round(float(v), 4) for k, v in test["wape"].items()},
        "backtest_rows": len(backtest),
        "future_rows": len(future),
        "interval_coverage_test": round(coverage, 4),
    }
    log(LOGGER, "Forecasting complete", **summary)
    return summary
