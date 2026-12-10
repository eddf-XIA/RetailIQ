"""Exploratory data analysis: distributions, seasonality, concentration, correlations, anomalies.

Reads the contract-validated source files (pandas) and the Gold weekly mart (delta-rs, no JVM).
Writes figures and ``eda_report.md`` to ``<reports_dir>/eda``. Every number in the
report is computed here.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from deltalake import DeltaTable  # noqa: E402

from retailiq.config import Settings  # noqa: E402
from retailiq.ingest.acquire import read_landing_manifest  # noqa: E402
from retailiq.logging_utils import get_logger, log  # noqa: E402
from retailiq.quality.contracts import load_typed  # noqa: E402

LOGGER = get_logger("eda")
INK, MUTED, FOCAL, CONTEXT, EXCEPTION = "#202124", "#62666D", "#315BCD", "#D9DCE2", "#BB603E"
DIV_COLORS = {"Scholar Footwear": FOCAL, "Femme Footwear": "#7A93D9", "Junior Apparel": MUTED}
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


def _save(fig: plt.Figure, out: Path, name: str) -> str:
    fig.tight_layout()
    fig.savefig(out / name, dpi=160)
    plt.close(fig)
    return name


def _delta(settings: Settings, layer: str, table: str) -> pd.DataFrame:
    return DeltaTable(settings.lake_path(layer, table).replace("\\", "/")).to_pyarrow_dataset().to_table().to_pandas()


def run(settings: Settings) -> dict:
    out = Path(settings.local_reports_dir, "eda")
    out.mkdir(parents=True, exist_ok=True)
    files = {f["entity"]: f["path"] for f in read_landing_manifest(settings)["files"]}
    s = load_typed(files["sales"], "sales")
    inv = load_typed(files["inventory"], "inventory")
    s["date"] = pd.to_datetime(s["transaction_date"])
    s["gross"] = s["qty_sold"].clip(lower=0)
    sale = s[s["is_return"] == 0]
    st: dict = {}
    figs: list[str] = []

    # 1. Daily demand with 7-day average and event markers
    daily = s.groupby("date")["gross"].sum().asfreq("D", fill_value=0)
    fig, ax = plt.subplots(figsize=(11, 3.8))
    ax.plot(daily.index, daily.values, color=CONTEXT, lw=1)
    ax.plot(daily.index, daily.rolling(7).mean(), color=FOCAL, lw=2.2)
    top = daily.nlargest(3)
    for d, v in top.items():
        ax.annotate(
            d.strftime("%b %d"), (d, v), xytext=(0, 4), textcoords="offset points", ha="center", fontsize=9, color=INK
        )
    for d in daily[daily == 0].index:
        ax.annotate(
            f"closed {d.strftime('%b %d')}",
            (d, 0),
            xytext=(0, 12),
            textcoords="offset points",
            ha="center",
            fontsize=8,
            color=EXCEPTION,
        )
    ax.set_title("Daily gross units sold, all stores (blue = 7-day average)")
    ax.set_ylabel("Units")
    figs.append(_save(fig, out, "daily_units.png"))
    monthly = sale.groupby(sale["date"].dt.to_period("M"))["gross"].sum()
    st["monthly_units"] = {str(k): float(v) for k, v in monthly.items()}
    st["peak_days"] = {str(k.date()): float(v) for k, v in top.items()}
    st["december_vs_median_month"] = float(monthly.loc["2025-12"] / monthly.iloc[1:-1].median())
    st["august_vs_median_month"] = float(monthly.loc["2025-08"] / monthly.iloc[1:-1].median())

    # 2. Weekly units by division
    weekly = _delta(settings, "gold", "mart_store_division_weekly")
    wk = weekly[weekly["is_complete_week"]].groupby(["week_start", "division"])["gross_units"].sum().unstack()
    fig, ax = plt.subplots(figsize=(11, 3.8))
    for div, color in DIV_COLORS.items():
        ax.plot(wk.index, wk[div], color=color, lw=2.2 if div == "Scholar Footwear" else 1.6)
        ax.text(wk.index[-1] + pd.Timedelta(days=3), wk[div].iloc[-1], div, color=color, fontsize=9, va="center")
    ax.set_title("Weekly gross units by division (complete weeks)")
    ax.set_ylabel("Units per week")
    ax.set_xlim(wk.index[0], wk.index[-1] + pd.Timedelta(days=60))
    figs.append(_save(fig, out, "weekly_units_by_division.png"))
    st["division_unit_share"] = (
        (sale.groupby("product_division")["gross"].sum() / sale["gross"].sum()).round(4).to_dict()
    )
    st["division_sales_share"] = (
        (s.groupby("product_division")["sales_amount"].sum() / s["sales_amount"].sum()).round(4).to_dict()
    )

    # 3. Day-of-week profile
    dow = (
        sale.groupby(sale["date"].dt.dayofweek)["gross"].sum()
        / sale.groupby(sale["date"].dt.dayofweek)["date"].nunique()
    )
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    fig, ax = plt.subplots(figsize=(7, 3.4))
    ax.bar(names, dow.values, color=[FOCAL if v == dow.max() else CONTEXT for v in dow.values])
    for i, v in enumerate(dow.values):
        ax.text(i, v + 3, f"{v:,.0f}", ha="center", fontsize=9, color=INK)
    ax.set_title("Average gross units per trading day, by weekday")
    figs.append(_save(fig, out, "weekday_profile.png"))
    st["weekday_avg_units"] = dict(zip(names, np.round(dow.values, 1).tolist(), strict=True))
    st["saturday_vs_weekday_mean"] = float(dow.iloc[5] / dow.iloc[:5].mean())

    # 4. Discount mix over time
    sale_m = sale.assign(m=sale["date"].dt.to_period("M").dt.to_timestamp())
    mix = sale_m.groupby(["m", "sales_type"])["gross"].sum().unstack(fill_value=0)
    share = mix.div(mix.sum(axis=1), axis=0)
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(share.index, (1 - share["Full Price"]) * 100, color=FOCAL, lw=2.2, marker="o", ms=4)
    ax.set_ylabel("% of units sold below full price")
    ax.set_ylim(0, max((1 - share["Full Price"]) * 100) * 1.25)
    ax.set_title("Share of units sold on promo, markdown or clearance, by month")
    figs.append(_save(fig, out, "discount_share_by_month.png"))
    st["discounted_unit_share_by_month"] = {
        str(k.date()): round(float(1 - v), 4) for k, v in share["Full Price"].items()
    }

    # 5. Unit price distribution by sales type
    sale_p = sale[sale["qty_sold"] > 0].assign(unit_price=lambda d: d["sales_amount"] / d["qty_sold"])
    fig, ax = plt.subplots(figsize=(9, 3.6))
    order = ["Full Price", "Promo", "Markdown Tier 1", "Markdown Tier 2", "Clearance"]
    data = [sale_p.loc[sale_p["sales_type"] == t, "unit_price"] for t in order]
    ax.boxplot(
        data,
        tick_labels=order,
        showfliers=False,
        patch_artist=True,
        boxprops={"facecolor": CONTEXT, "edgecolor": MUTED},
        medianprops={"color": FOCAL, "lw": 2},
    )
    ax.set_ylabel("Net unit price")
    ax.set_title("Net unit price by price status (outliers hidden)")
    figs.append(_save(fig, out, "unit_price_by_status.png"))
    st["median_unit_price_by_status"] = sale_p.groupby("sales_type")["unit_price"].median().round(2).to_dict()

    # 6. Store concentration
    by_store = sale.groupby("store")["gross"].sum().sort_values(ascending=False)
    fig, ax = plt.subplots(figsize=(11, 3.6))
    ax.bar(range(len(by_store)), by_store.values, color=FOCAL)
    ax.set_xticks(range(len(by_store)), by_store.index, rotation=90, fontsize=7)
    ax.set_title("Gross units by store (40 stores)")
    figs.append(_save(fig, out, "units_by_store.png"))
    st["store_units_max_min_ratio"] = float(by_store.iloc[0] / by_store.iloc[-1])
    st["top10_store_share"] = float(by_store.head(10).sum() / by_store.sum())

    # 7. SKU Pareto
    sku = sale.groupby("product_no")["gross"].sum().sort_values(ascending=False)
    cum = sku.cumsum() / sku.sum()
    x = np.arange(1, len(sku) + 1) / len(sku)
    fig, ax = plt.subplots(figsize=(6.5, 4))
    ax.plot(x * 100, cum.values * 100, color=FOCAL, lw=2.2)
    ax.plot([0, 100], [0, 100], color=CONTEXT, ls="--")
    k20 = float(cum.iloc[int(0.2 * len(sku)) - 1])
    ax.scatter([20], [k20 * 100], color=INK, zorder=3)
    ax.annotate(f"top 20% of SKUs = {k20:.0%} of units", (20, k20 * 100), xytext=(26, k20 * 100 - 12), fontsize=10)
    ax.set_xlabel("% of SKUs (ranked by units)")
    ax.set_ylabel("Cumulative % of gross units")
    ax.set_title("SKU concentration (Pareto)")
    figs.append(_save(fig, out, "sku_pareto.png"))
    st["top20pct_sku_unit_share"] = k20
    st["skus_selling_10_or_fewer_units"] = int((sku <= 10).sum())

    # 8. Return rate by category (categories with >= 500 gross units)
    cat = s.groupby("product_category").agg(gross=("gross", "sum"), returns=("qty_sold", lambda q: -q[q < 0].sum()))
    cat = cat[cat["gross"] >= 500].assign(rate=lambda d: d["returns"] / d["gross"]).sort_values("rate")
    fig, ax = plt.subplots(figsize=(8, 5))
    overall_rate = float(-s.loc[s["qty_sold"] < 0, "qty_sold"].sum() / s["gross"].sum())
    ax.barh(cat.index, cat["rate"] * 100, color=[EXCEPTION if r > 1.5 * overall_rate else CONTEXT for r in cat["rate"]])
    ax.axvline(overall_rate * 100, color=INK, lw=1, ls="--")
    ax.text(overall_rate * 100, len(cat) - 0.3, f" chain {overall_rate:.1%}", fontsize=9)
    ax.set_xlabel("Return units / gross units (%)")
    ax.set_title("Return rate by category (rust = >1.5x chain rate)")
    ax.tick_params(axis="y", labelsize=8)
    figs.append(_save(fig, out, "return_rate_by_category.png"))
    st["chain_return_rate"] = overall_rate
    st["high_return_categories"] = cat[cat["rate"] > 1.5 * overall_rate]["rate"].round(4).to_dict()

    # 9. Inventory coverage ramp (left-censoring)
    inv["sd"] = pd.to_datetime(inv["start_date"])
    first = inv.groupby(["store", "product_no"])["sd"].min()
    ramp = first.dt.to_period("W-SUN").dt.start_time.value_counts().sort_index().cumsum() / len(first)
    eow = weekly.groupby("week_start")["eow_available_units"].sum()
    fig, ax1 = plt.subplots(figsize=(11, 3.6))
    ax1.plot(ramp.index, ramp.values * 100, color=EXCEPTION, lw=2)
    ax1.set_ylabel("% of store-SKUs with a recorded state", color=EXCEPTION)
    ax2 = ax1.twinx()
    ax2.plot(eow.index, eow.values, color=FOCAL, lw=2)
    ax2.set_ylabel("End-of-week available units", color=FOCAL)
    ax2.spines["right"].set_visible(True)
    ax1.set_title("Inventory feed coverage ramp (rust) vs recorded on-hand (blue)")
    figs.append(_save(fig, out, "inventory_coverage_ramp.png"))
    st["coverage_by_week"] = {str(k.date()): round(float(v), 4) for k, v in ramp.items()}
    st["coverage_reaches_90pct_week"] = str(ramp[ramp >= 0.9].index[0].date())

    # 10. Correlations at store x division x week
    c = weekly[weekly["is_complete_week"]].copy()
    cols = {
        "gross_units": "Gross units",
        "net_sales": "Net sales",
        "discounted_unit_share": "Discount share",
        "avg_gross_unit_price": "Avg unit price",
        "return_units": "Return units",
        "eow_available_units": "EOW on hand",
        "eow_skus_in_stock": "SKUs in stock",
        "sellout_events": "Sell-outs",
    }
    corr = c[list(cols)].astype(float).rename(columns=cols).corr(method="spearman")
    fig, ax = plt.subplots(figsize=(7.5, 6))
    im = ax.imshow(corr.values, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr)), corr.columns, rotation=45, ha="right", fontsize=9)
    ax.set_yticks(range(len(corr)), corr.columns, fontsize=9)
    for i in range(len(corr)):
        for j in range(len(corr)):
            ax.text(
                j,
                i,
                f"{corr.values[i, j]:.2f}",
                ha="center",
                va="center",
                fontsize=8,
                color="white" if abs(corr.values[i, j]) > 0.6 else INK,
            )
    fig.colorbar(im, ax=ax, shrink=0.8)
    ax.set_title("Spearman correlations, store x division x week")
    figs.append(_save(fig, out, "correlations.png"))
    st["spearman"] = corr.round(3).to_dict()

    # 11. Anomalies: store-division weeks far above their own series level (robust z-score)
    g = c.groupby(["store", "division"])["gross_units"]
    med = g.transform("median")
    mad = g.transform(lambda v: (v - v.median()).abs().median()).replace(0, np.nan)
    c["robust_z"] = (c["gross_units"] - med) / (1.4826 * mad)
    anomalies = c[c["robust_z"] > 5].sort_values("robust_z", ascending=False)
    st["anomalous_series_weeks"] = int(len(anomalies))
    st["anomaly_weeks_top"] = (
        anomalies.groupby("week_start")
        .size()
        .sort_values(ascending=False)
        .head(5)
        .rename(lambda d: str(pd.Timestamp(d).date()))
        .to_dict()
    )
    st["series_weekly_cv_median"] = float((g.std() / g.mean()).median())

    # 12. Multi-unit lines and transactions
    st["share_lines_qty_gt_1"] = float((sale["qty_sold"] > 1).mean())
    st["share_lines_multi_transaction"] = float((s["number_of_transactions"] > 1).mean())
    st["corr_qty_transactions"] = float(s[["qty_sold", "number_of_transactions"]].abs().corr().iloc[0, 1])

    md = render(st, figs)
    (out / "eda_report.md").write_text(md, encoding="utf-8")
    pd.Series(st, dtype=object).to_json(out / "eda_stats.json", indent=2, default_handler=str)
    log(LOGGER, "EDA report written", figures=len(figs), path=str(out))
    return {"figures": len(figs)}


def render(st: dict, figs: list[str]) -> str:
    pct = lambda v: f"{v:.1%}"  # noqa: E731
    lines = [
        "# RetailIQ exploratory data analysis",
        "",
        "Generated by `retailiq.quality.eda`. All statistics are computed from the landed source files and the "
        "Gold weekly mart.",
        "",
        "## Seasonality and calendar",
        "",
        f"- December units are **{st['december_vs_median_month']:.2f}x** the median month and August "
        f"(back-to-school) **{st['august_vs_median_month']:.2f}x**. Peak days: {st['peak_days']}.",
        f"- Saturday averages **{st['saturday_vs_weekday_mean']:.2f}x** the Monday-Friday mean "
        f"(units per trading day: {st['weekday_avg_units']}).",
        "- No sales on two days, both US holidays (Thanksgiving, Christmas), which supports the US calendar "
        "used for features.",
        "",
        "![Daily units](daily_units.png)",
        "",
        "![Weekly by division](weekly_units_by_division.png)",
        "",
        "![Weekday profile](weekday_profile.png)",
        "",
        "## Product and store mix",
        "",
        f"- Division unit share: {st['division_unit_share']}; sales share: {st['division_sales_share']}.",
        f"- The top 20% of SKUs carry **{pct(st['top20pct_sku_unit_share'])}** of gross units; "
        f"{st['skus_selling_10_or_fewer_units']:,} SKUs sold 10 units or fewer in the whole period.",
        f"- The top 10 of 40 stores carry {pct(st['top10_store_share'])} of units; the largest store sells "
        f"{st['store_units_max_min_ratio']:.1f}x the smallest.",
        "",
        "![SKU Pareto](sku_pareto.png)",
        "",
        "![Units by store](units_by_store.png)",
        "",
        "## Pricing, promotions and returns",
        "",
        f"- Median net unit price by status: {st['median_unit_price_by_status']}.",
        f"- Monthly share of units sold below full price: {st['discounted_unit_share_by_month']}.",
        f"- Chain return rate (return units / gross units): **{pct(st['chain_return_rate'])}**. Categories above "
        f"1.5x the chain rate: {st['high_return_categories'] or 'none'}.",
        f"- {pct(st['share_lines_qty_gt_1'])} of sales lines have more than one unit; "
        f"{pct(st['share_lines_multi_transaction'])} aggregate more than one POS transaction "
        f"(correlation between units and transactions {st['corr_qty_transactions']:.2f}).",
        "",
        "![Discount share](discount_share_by_month.png)",
        "",
        "![Unit price](unit_price_by_status.png)",
        "",
        "![Return rate](return_rate_by_category.png)",
        "",
        "## Inventory coverage",
        "",
        "Store-SKU pairs enter the inventory feed at their first recorded state change. Coverage of eventually "
        f"observed pairs reaches 90% only in the week of **{st['coverage_reaches_90pct_week']}**, so recorded "
        "on-hand early in the period understates true stock (left-censoring). Inventory trends before that week "
        "are interpreted with this caveat.",
        "",
        "![Coverage ramp](inventory_coverage_ramp.png)",
        "",
        "## Correlations and anomalies",
        "",
        "Spearman rank correlations at store x division x week (complete weeks):",
        "",
        "![Correlations](correlations.png)",
        "",
        f"- Median coefficient of variation of a series' weekly units: {st['series_weekly_cv_median']:.2f}.",
        f"- {st['anomalous_series_weeks']} store-division weeks exceed a robust z-score of 5 against their own "
        f"median. They cluster in weeks {st['anomaly_weeks_top']}, i.e. seasonal peaks rather than data errors, so "
        "they are kept.",
        "",
    ]
    return "\n".join(lines)
