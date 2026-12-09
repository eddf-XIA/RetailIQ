"""Unit tests: calendar facts, forecasting examples, leakage invariant and metrics."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest
from retailiq.forecasting import models as M
from retailiq.lakehouse import calendar


def test_us_retail_calendar():
    events = calendar.retail_events(date(2025, 1, 1), date(2026, 12, 31))
    assert events[date(2025, 11, 27)] == "Thanksgiving Day"
    assert events[date(2025, 11, 28)] == "Black Friday"
    assert events[date(2025, 12, 25)] == "Christmas Day"
    assert events[date(2025, 12, 24)] == "Christmas Eve"
    assert events[date(2026, 11, 26)] == "Thanksgiving Day"


def test_dim_date_attributes():
    d = calendar.build_dim_date(
        date(2025, 11, 24),
        date(2025, 12, 31),
        {date(2025, 11, 24)},
        coverage_start=date(2025, 11, 24),
        coverage_end=date(2025, 11, 30),
    )
    row = d.set_index("calendar_date").loc[date(2025, 11, 27)]
    assert row["is_planned_closure"] and row["week_start"] == date(2025, 11, 24)
    assert row["date_key"] == 20251127 and row["day_of_week"] == 4
    assert (
        d.set_index("calendar_date").loc[date(2025, 12, 5), "is_in_data_coverage"] is False
        or not d.set_index("calendar_date").loc[date(2025, 12, 5), "is_in_data_coverage"]
    )
    weekly = calendar.weekly_calendar_features(d)
    bf = weekly.set_index("week_start").loc[date(2025, 11, 24)]
    assert bf["is_black_friday_week"] and bf["n_planned_closure_days"] == 1


def _features(n_weeks: int = 30, n_series: int = 4, seed: int = 0) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    weeks = pd.date_range("2025-06-02", periods=n_weeks, freq="7D")
    rows = []
    for s in range(n_series):
        y = rng.poisson(20 + 5 * s, n_weeks).astype(float)
        for t, w in enumerate(weeks):
            r = {
                "origin_week": w,
                "store": f"STR-10{s:02d}",
                "division": ["Scholar Footwear", "Femme Footwear"][s % 2],
                "weeks_of_history": t + 1,
            }
            for k in range(4):
                r[f"units_lag_{k}"] = y[t - k] if t - k >= 0 else np.nan
            r["units_roll_mean_4"] = y[max(0, t - 3) : t + 1].mean()
            r["units_roll_mean_8"] = y[max(0, t - 7) : t + 1].mean()
            r["units_roll_std_8"] = y[max(0, t - 7) : t + 1].std(ddof=1) if t else np.nan
            r["units_roll_max_8"] = y[max(0, t - 7) : t + 1].max()
            for c in (
                "chain_division_units_lag_0",
                "chain_division_roll_mean_4",
                "store_total_units_lag_0",
                "returns_lag_0",
                "discounted_share_lag_0",
                "avg_unit_price_lag_0",
                *M.INVENTORY_FEATURES,
            ):
                r[c] = float(rng.random())
            for h in M.HORIZONS:
                r[f"y_lead_{h}"] = y[t + h] if t + h < n_weeks else np.nan
            rows.append(r)
    feats = pd.DataFrame(rows)
    dim = calendar.build_dim_date(date(2025, 6, 2), date(2026, 3, 1))
    cal = calendar.weekly_calendar_features(dim)
    cal["week_start"] = pd.to_datetime(cal["week_start"])
    return feats, cal


def test_examples_align_targets_with_horizon():
    feats, cal = _features()
    ex = M.make_examples(feats, cal)
    assert len(ex) == len(feats) * len(M.HORIZONS)
    row = ex[(ex["horizon"] == 3) & (ex["store"] == "STR-1000")].iloc[0]
    src = feats[(feats["store"] == "STR-1000")].iloc[0]
    assert row["target_week"] == src["origin_week"] + pd.Timedelta(weeks=3)
    assert row["y"] == src["y_lead_3"]
    assert {"tgt_is_christmas_week", "store_code_id", "division_id"} <= set(ex.columns)


def test_rolling_origin_trains_only_on_the_past():
    feats, cal = _features()
    ex = M.make_examples(feats, cal)
    last = feats["origin_week"].max()
    bt = M.rolling_origin_backtest(ex, "test", last - pd.Timedelta(weeks=3), last)
    assert (pd.to_datetime(bt["train_max_target_week"]) <= pd.to_datetime(bt["origin_week"])).all()
    assert set(bt["model"]) == {m.name for m in M.MODELS}
    assert (bt["forecast"] >= 0).all()


def test_leakage_guard_rejects_future_targets():
    feats, cal = _features()
    ex = M.make_examples(feats, cal).dropna(subset=["y"])
    origin = feats["origin_week"].max() - pd.Timedelta(weeks=4)
    train = M.training_set(ex, origin)
    assert (train["target_week"] <= origin).all() and (train["origin_week"] < origin).all()
    with pytest.raises(M.LeakageError):
        M.check_no_leakage(ex, origin)  # unfiltered examples include targets after the origin


def test_metrics_formulas():
    df = pd.DataFrame({"g": ["a"] * 3, "actual": [10.0, 0.0, 30.0], "forecast": [12.0, 1.0, 27.0]})
    m = M.metrics(df, ["g"]).iloc[0]
    assert m["mae"] == pytest.approx(2.0)
    assert m["rmse"] == pytest.approx(np.sqrt((4 + 1 + 9) / 3))
    assert m["wape"] == pytest.approx(6 / 40)
    assert m["bias"] == pytest.approx(0 / 40)
    assert m["n"] == 3


def test_baselines_use_origin_information_only():
    feats, cal = _features()
    ex = M.make_examples(feats, cal)
    naive = next(s for s in M.MODELS if s.name == "naive_last_week")
    np.testing.assert_array_equal(M.baseline_forecast(naive, ex), ex["units_lag_0"].to_numpy())
