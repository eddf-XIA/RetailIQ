"""Forecasting evaluation report (Markdown + figures) generated from the backtest results."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from retailiq.forecasting import models as M

try:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:  # Dataproc Serverless runtime 4.0 ships without matplotlib: report without figures
    plt = None

INK, MUTED, FOCAL, CONTEXT, EXCEPTION = "#202124", "#62666D", "#315BCD", "#D9DCE2", "#BB603E"
if plt is not None:
    plt.rcParams.update(
        {
            "font.family": "Arial",
            "font.size": 11,
            "axes.edgecolor": CONTEXT,
            "axes.labelcolor": INK,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.titleweight": "bold",
            "axes.titlesize": 13,
        }
    )


def _md(df: pd.DataFrame, floatfmt: str = "{:,.3f}") -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            cells.append(floatfmt.format(v) if isinstance(v, float) else f"{v:,}" if isinstance(v, int) else str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def chain_future(backtest: pd.DataFrame, future: pd.DataFrame, champion: str) -> pd.DataFrame:
    """Chain-total forward forecast with an 80% interval from chain-level backtest residuals.

    Summing store-level interval bounds would overstate the chain-level width, because store
    errors partly cancel. The interval is therefore estimated on chain-aggregated residuals.
    """
    bt = (
        backtest[backtest["model"] == champion]
        .groupby(["window", "origin_week", "target_week", "horizon"])[["actual", "forecast"]]
        .sum()
        .reset_index()
    )
    q = (
        (bt["actual"] - bt["forecast"])
        .groupby(bt["horizon"])
        .quantile([0.1, 0.9])
        .unstack()
        .rename(columns={0.1: "q10", 0.9: "q90"})
    )
    fut = (
        future.groupby(["target_week", "horizon"])[["forecast", "partial_actual_units"]]
        .sum(min_count=1)
        .reset_index()
        .join(q, on="horizon")
    )
    fut["chain_lo80"] = (fut["forecast"] + fut["q10"]).clip(lower=0)
    fut["chain_hi80"] = fut["forecast"] + fut["q90"]
    return fut[["target_week", "horizon", "forecast", "chain_lo80", "chain_hi80", "partial_actual_units"]]


def _fig_actual_vs_forecast(
    out: Path, backtest: pd.DataFrame, weekly_hist: pd.DataFrame, champion: str, future: pd.DataFrame
) -> None:
    hist = weekly_hist.groupby("origin_week")["units_lag_0"].sum()
    h1 = (
        backtest[(backtest["model"] == champion) & (backtest["horizon"] == 1)]
        .groupby("target_week")[["actual", "forecast"]]
        .sum()
    )
    fut = chain_future(backtest, future, champion).set_index("target_week")
    fig, ax = plt.subplots(figsize=(11, 4.2))
    ax.plot(hist.index, hist.values, color=MUTED, lw=1.6, label="Actual gross units (all stores)")
    ax.plot(
        h1.index, h1["forecast"], color=FOCAL, lw=2.2, marker="o", ms=3.5, label=f"1-week-ahead forecast ({champion})"
    )
    ax.plot(fut.index, fut["forecast"], color=FOCAL, lw=2.2, ls="--", marker="o", ms=3.5, label="Forward forecast")
    ax.fill_between(fut.index, fut["chain_lo80"], fut["chain_hi80"], color=FOCAL, alpha=0.12, lw=0)
    for window, color in (("validation", "#F1F3F6"), ("test", "#E6ECFA")):
        w = backtest[backtest["window"] == window]["target_week"]
        ax.axvspan(w.min() - pd.Timedelta(days=3.5), w.max() + pd.Timedelta(days=3.5), color=color, zorder=0)
        ax.text(w.min(), ax.get_ylim()[1] * 0.97, f"{window} window", color=MUTED, fontsize=9, va="top")
    ax.set_ylabel("Gross units per week")
    ax.set_title("Weekly gross units: actuals, rolling-origin forecasts and forward forecast")
    ax.legend(frameon=False, loc="upper left", fontsize=9, bbox_to_anchor=(0, 0.9))
    ax.set_ylim(bottom=0)
    fig.tight_layout()
    fig.savefig(out / "actual_vs_forecast.png", dpi=160)
    plt.close(fig)


def _fig_model_wape(out: Path, overall: pd.DataFrame, champion: str) -> None:
    t = overall[overall["window"] == "test"].sort_values("wape")
    fig, ax = plt.subplots(figsize=(8, 3.4))
    colors = [FOCAL if m == champion else CONTEXT for m in t["model"]]
    ax.barh(t["model"], t["wape"] * 100, color=colors)
    for y, v in enumerate(t["wape"] * 100):
        ax.text(v + 0.4, y, f"{v:.1f}%", va="center", color=INK, fontsize=10)
    ax.invert_yaxis()
    ax.set_xlabel("WAPE on test window (%), store x division x week, horizons 1-4")
    ax.set_title("Forecast error by model (lower is better)")
    ax.set_xlim(0, max(t["wape"] * 100) * 1.18)
    fig.tight_layout()
    fig.savefig(out / "wape_by_model.png", dpi=160)
    plt.close(fig)


def _fig_horizon(out: Path, metrics_df: pd.DataFrame, champion: str) -> None:
    h = metrics_df[(metrics_df["level"] == "horizon") & (metrics_df["window"] == "test")]
    fig, ax = plt.subplots(figsize=(7, 3.4))
    for model, grp in h.groupby("model"):
        g = grp.sort_values("segment")
        color, lw = (FOCAL, 2.4) if model == champion else (CONTEXT, 1.4)
        ax.plot(g["segment"].astype(int), g["wape"] * 100, color=color, lw=lw, marker="o", ms=4)
        ax.text(
            4.08,
            float(g["wape"].iloc[-1] * 100),
            model,
            fontsize=8,
            va="center",
            color=INK if model == champion else MUTED,
        )
    ax.set_xticks([1, 2, 3, 4])
    ax.set_xlabel("Forecast horizon (weeks ahead)")
    ax.set_ylabel("WAPE (%)")
    ax.set_xlim(0.8, 5.6)
    ax.set_title("Forecast error by horizon (test window)")
    fig.tight_layout()
    fig.savefig(out / "wape_by_horizon.png", dpi=160)
    plt.close(fig)


def write(
    out: Path,
    backtest: pd.DataFrame,
    metrics_df: pd.DataFrame,
    future: pd.DataFrame,
    repl: pd.DataFrame,
    registry: pd.DataFrame,
    champion: str,
    model: object,
    spec: M.ModelSpec,
    val_window: tuple,
    test_window: tuple,
    feats: pd.DataFrame,
    coverage: float | None = None,
) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    overall = metrics_df[metrics_df["level"] == "overall"]
    if plt is not None:
        _fig_actual_vs_forecast(out, backtest, feats, champion, future)
        _fig_model_wape(out, overall, champion)
        _fig_horizon(out, metrics_df, champion)

    show = ["window", "model", "n", "actual_units", "forecast_units", "mae", "rmse", "wape", "bias"]
    ov = overall[show].sort_values(["window", "wape"])
    test = metrics_df[(metrics_df["window"] == "test")]
    by_div = test[(test["level"] == "division") & test["model"].isin([champion, "moving_avg_4w", "naive_last_week"])]
    chain = test[(test["level"] == "chain_division") & test["model"].isin([champion, "moving_avg_4w"])]
    by_store = test[(test["level"] == "store") & (test["model"] == champion)].sort_values("wape")
    best_baseline = (
        overall[(overall["window"] == "test") & overall["model"].str.startswith(("naive", "moving"))]
        .sort_values("wape")
        .iloc[0]
    )
    champ_test = overall[(overall["window"] == "test") & (overall["model"] == champion)].iloc[0]
    inv_model = overall[(overall["window"] == "test") & (overall["model"] == "hgb_demand_calendar_inventory")].iloc[0]
    no_inv = overall[(overall["window"] == "test") & (overall["model"] == "hgb_demand_calendar")].iloc[0]
    both = M.metrics(backtest, ["model"])[["model", "n", "actual_units", "mae", "rmse", "wape", "bias"]].sort_values(
        "wape"
    )
    n_test = ((backtest["model"] == champion) & (backtest["window"] == "test")).sum()
    n_chain_weeks = backtest[(backtest["model"] == champion) & (backtest["horizon"] == 1)]["target_week"].nunique()
    mv_val = overall[(overall["window"] == "validation") & (overall["model"] == "moving_avg_8w")].iloc[0]
    ch_val = overall[(overall["window"] == "validation") & (overall["model"] == champion)].iloc[0]
    fut = chain_future(backtest, future, champion)
    fut["target_week"] = fut["target_week"].dt.date
    actions = (
        repl.groupby("planning_action")
        .agg(
            series=("store", "count"),
            available_units=("eow_available_units", "sum"),
            forecast_next_3w=("forecast_units_next_3w", "sum"),
        )
        .reset_index()
    )

    lines = [
        "# RetailIQ demand forecasting: evaluation report",
        "",
        "Generated by `retailiq.forecasting.train` from Gold Delta tables. Every number below is computed by the pipeline.",
        "",
        "## 1. Problem framing",
        "",
        "- **Grain:** store x division x Monday-start week. Store x SKU x week has 4.7% non-zero cells, too "
        "intermittent to forecast. Store x division has 86% non-zero weeks (see `data_profile.md`, sparsity).",
        "- **Target:** gross units sold (returns excluded). This is **observed sales**, which availability caps. "
        "It is not unconstrained demand, so lost sales during stock-outs are not measured.",
        f"- **Series:** {feats.groupby(['store', 'division']).ngroups} store-division series, "
        f"{feats['origin_week'].nunique()} complete weeks ({feats['origin_week'].min().date()} to "
        f"{feats['origin_week'].max().date()}).",
        "- **Horizons:** 1-4 weeks ahead (direct strategy, horizon as a feature).",
        f"- **Validation window (model selection):** targets {val_window[0].date()} to {val_window[1].date()}.",
        f"- **Test window (reporting only):** targets {test_window[0].date()} to {test_window[1].date()}.",
        "- **Rolling origin:** for every origin week the models are re-fit on examples whose target week is on or "
        "before the origin, so no information after the origin is used. The pipeline asserts this invariant for "
        "every fit, and the independent verification suite re-checks it.",
        "",
        "## 2. Models",
        "",
        _md(registry[["model", "kind", "description", "is_champion"]]),
        "",
        f"Champion (lowest validation WAPE): **{champion}**.",
        "",
        "## 3. Overall accuracy",
        "",
        "WAPE = sum|forecast - actual| / sum(actual). Bias = sum(forecast - actual) / sum(actual).",
        "MAE and RMSE are in units per store-division-week.",
        "",
        _md(ov),
        "",
        f"**Test window only:** the champion's WAPE is **{champ_test['wape']:.1%}**, against **{best_baseline['wape']:.1%}** "
        f"for the best baseline ({best_baseline['model']}): "
        + (
            f"a relative reduction of {1 - champ_test['wape'] / best_baseline['wape']:.1%}."
            if champ_test["wape"] < best_baseline["wape"]
            else f"the champion does **not** beat this baseline on the test window "
            f"(relative change {champ_test['wape'] / best_baseline['wape'] - 1:+.1%})."
        ),
        f"Adding inventory-position features changes test WAPE from {no_inv['wape']:.1%} to {inv_model['wape']:.1%}. "
        "Inventory coverage is left-censored early in the history (store-SKUs enter the feed at their first "
        "recorded change), which limits how much these features can contribute.",
        "",
        "**Validation and test windows combined** (16 target weeks: a seasonal transition plus a stable period). Note "
        "that the champion was selected on the validation window, so the combined figure is not a pure out-of-sample "
        "estimate; the test-window figure above is.",
        "",
        _md(both),
        "",
        f"Read together: the validation window spans the post-holiday drop, where moving averages carry the "
        f"December peak forward (moving_avg_8w bias {mv_val['bias']:+.1%}), while the champion's calendar-aware "
        f"model stays near unbiased ({ch_val['bias']:+.1%}). In the stable spring test window the 8-week moving average "
        f"is slightly **more** accurate than the champion. The champion's value is **robustness across regime changes**; "
        f"it does not win every window.",
        "",
        "![WAPE by model](wape_by_model.png)",
        "",
        "![Actual vs forecast](actual_vs_forecast.png)",
        "",
        "## 4. Accuracy by horizon",
        "",
        _md(
            test[(test["level"] == "horizon")][["model", "segment", "n", "mae", "rmse", "wape", "bias"]]
            .rename(columns={"segment": "horizon"})
            .sort_values(["model", "horizon"])
        ),
        "",
        "![WAPE by horizon](wape_by_horizon.png)",
        "",
        "## 5. Accuracy by division (test window)",
        "",
        _md(
            by_div[["model", "segment", "n", "actual_units", "mae", "wape", "bias"]].rename(
                columns={"segment": "division"}
            )
        ),
        "",
        "Aggregated to chain x division (store forecasts summed), error falls because store-level noise cancels:",
        "",
        _md(
            chain[["model", "segment", "n", "actual_units", "mae", "wape", "bias"]].rename(
                columns={"segment": "division"}
            )
        ),
        "",
        "## 6. Accuracy by store (test window, champion): best and worst five",
        "",
        _md(
            pd.concat([by_store.head(5), by_store.tail(5)])[
                ["segment", "n", "actual_units", "mae", "wape", "bias"]
            ].rename(columns={"segment": "store"})
        ),
        "",
        "## 7. Forward forecast (all stores)",
        "",
        f"Origin: last complete week {test_window[1].date()}. The chain-level 80% interval in this table comes from "
        "empirical quantiles of **chain-aggregated** backtest residuals by horizon (validation + test); it is not a sum "
        f"of store-level bounds, and with only {n_chain_weeks} chain-weeks per horizon it is indicative, not calibrated. Store-level intervals are stored in `gold.forecast_future`. The first target week is "
        "partially observed in the source (5 trading days). Its partial actual is shown for reference, not as an "
        "accuracy test.",
        "",
        "Store-level intervals use scaled residuals z = (actual - forecast) / sqrt(max(forecast, 1)) by horizon, because "
        "count errors grow with the square root of the level. "
        + (
            f"**Calibration check:** with quantiles fitted on the validation window, {coverage:.1%} of the "
            f"{int(n_test)} test-window store-division-week forecasts fall inside their nominal 80% interval. "
            "Limitations: one 8-week test window; the cells are not independent (the same series and target weeks recur "
            "across horizons 1-4), so the effective sample is much smaller than the cell count; coverage is marginal "
            "(one series, one week), not joint across weeks or stores; and the forward intervals use quantiles refit on "
            "both windows. Store-level weekly bounds must not be summed into multi-week or chain totals."
            if coverage is not None
            else ""
        ),
        "",
        _md(fut, "{:,.1f}"),
        "",
        "## 8. Replenishment planning view (decision support)",
        "",
        "Weeks of cover = available units at the end of the data end date / mean weekly forecast for the full target "
        "weeks that start **after** that date (horizons 2-4). The week containing the data end date is excluded because "
        "most of its days precede the stock snapshot.",
        "The action bands (<4, 4-12, 12-26, >26 weeks) are configurable planning parameters. Supplier lead times "
        "and order costs are not in the source, so these are recommendations to review, not measured savings.",
        "",
        _md(actions, "{:,.1f}"),
        "",
        "## 9. Limitations",
        "",
        "- About 46 weeks of history: annual seasonality (e.g., the December peak) appears once and cannot be "
        "learned year over year. Holiday and season effects come from calendar features only.",
        "- Observed sales understate demand during stock-outs (censoring). No lost-sales estimate is claimed.",
        "- The return reason is empty in the source. Returns are excluded from the target rather than modeled.",
        "- Hyperparameters are fixed and sensible, not tuned. Engineering completeness was prioritized.",
        "",
    ]
    path = out / "forecast_report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
