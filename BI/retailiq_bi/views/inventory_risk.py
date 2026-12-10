"""Inventory risk indicators and replenishment planning view."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from retailiq_bi import queries as Q
from retailiq_bi import state, theme

ACTION_ORDER = [
    "Prioritize replenishment review",
    "Monitor",
    "Hold or reduce inbound",
    "Markdown or transfer review",
    "Negligible forecast demand",
]


def render() -> None:
    f = state.no_date(state.filters())
    end = state.data_end()
    theme.header("Inventory risk and replenishment", f"Where stock is short, excessive or idle, as of {end:%B %d, %Y}")

    inv = state.q(Q.inventory_position, f)
    cover = state.q(Q.forecast_cover, f)
    c = st.columns(4)
    theme.kpi(
        c[0],
        "Available units",
        theme.num(inv["available_units"]),
        theme.money(inv["available_retail_value"]) + " retail value",
        "focal",
    )
    theme.kpi(c[1], "Weeks of forecast cover", f"{cover['weeks_of_cover']:.1f}", "all selected store-divisions")
    theme.kpi(c[2], "Out of stock with recent demand", theme.num(inv["oos_recent_demand"]), "store-SKUs", "exception")
    theme.kpi(
        c[3], "Negative book stock", theme.num(inv["negative_book_stock"]), "store-SKUs to reconcile", "exception"
    )

    risk = state.q(Q.risk_summary, f)
    left, right = st.columns(2)
    for col, measure, title in (
        (left, "available_units", "Available units by risk tier"),
        (right, "store_skus", "Store-SKUs by risk tier"),
    ):
        r = risk.sort_values(measure)
        fig = go.Figure(
            go.Bar(
                x=r[measure],
                y=r["risk_tier"],
                orientation="h",
                marker_color=[theme.TIER_COLORS.get(t, theme.MUTED) for t in r["risk_tier"]],
                text=[f"{v:,.0f}" for v in r[measure]],
                textposition="outside",
                hovertemplate="%{y}: %{x:,}<extra></extra>",
            )
        )
        fig.update_layout(title=title, height=340, xaxis={"range": [0, r[measure].max() * 1.2]})
        col.plotly_chart(fig, use_container_width=True)
    theme.note(
        "Risk tiers are rule-based (see the forecasting report). Cover = available units / average weekly "
        "units over the last 8 weeks. 'Inferred zero' means the store-SKU's last recorded state ended before "
        "the data end date; profiling shows 99.6% of such transitions coincide with selling the last units."
    )

    st.subheader("Replenishment planning by store and division")
    repl = state.q(Q.replenishment, f)
    actions = [a for a in ACTION_ORDER if a in set(repl["planning_action"])]
    chosen = st.multiselect("Planning action", actions, default=actions)
    view = repl[repl["planning_action"].isin(chosen)]
    counts = repl.groupby("planning_action").size().reindex(actions).fillna(0)
    fig = go.Figure(
        go.Bar(
            x=counts.values,
            y=counts.index,
            orientation="h",
            marker_color=[
                theme.EXCEPTION
                if a.startswith("Prioritize")
                else theme.FOCAL
                if a.startswith(("Hold", "Markdown"))
                else theme.CONTEXT
                for a in counts.index
            ],
            text=[f"{int(v)}" for v in counts.values],
            textposition="outside",
        )
    )
    fig.update_layout(
        title="Store-division series by planning action",
        height=260,
        yaxis={"autorange": "reversed"},
        xaxis={"range": [0, max(counts.max(), 1) * 1.2]},
    )
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(
        view,
        hide_index=True,
        use_container_width=True,
        height=360,
        column_config={
            "store": "Store",
            "division": "Division",
            "planning_action": "Planning action",
            "available_units": st.column_config.NumberColumn("Available units", format="%,d"),
            "forecast_next_3w": st.column_config.NumberColumn("Forecast, 3 wks after as-of", format="%.1f"),
            "demand_window_start": st.column_config.DateColumn("Demand window from"),
            "actual_weekly_units_8w": st.column_config.NumberColumn("Actual / wk, last 8", format="%.1f"),
            "weeks_of_cover": st.column_config.NumberColumn("Weeks of cover", format="%.1f"),
            "available_retail_value": st.column_config.NumberColumn("Available retail value", format="$%,.0f"),
        },
    )
    theme.note(
        "Action bands use weeks of forecast cover: under 4 = prioritize replenishment review, 4-12 = monitor, "
        "12-26 = hold or reduce inbound, over 26 = markdown or transfer review. Lead times and costs are "
        "not in the source data, so these are review prompts, not optimized orders."
    )

    st.subheader("Potential transfer sources")
    t = state.q(Q.transfer_summary, f)
    if t["oos_store_skus"]:
        share = t["with_idle_elsewhere"] / t["oos_store_skus"]
        theme.finding(
            f"<b>{theme.num(t['with_idle_elsewhere'])}</b> of {theme.num(t['oos_store_skus'])} out-of-stock "
            f"store-SKUs ({theme.pct(share)}) have the same SKU idle or in excess at another store, a potential "
            f"transfer source. Those store-SKUs sold <b>{theme.num(t['units_with_potential_source'])}</b> units in the "
            "last 4 weeks."
        )
    cand = state.q(Q.transfer_candidates, f, 500)
    st.dataframe(
        cand,
        hide_index=True,
        use_container_width=True,
        height=320,
        column_config={
            "short_store": "Store out of stock",
            "sku": "SKU",
            "division": "Division",
            "category": "Category",
            "units_sold_last_4w": "Units sold, last 4 wks",
            "stores_with_idle_stock": "Stores holding idle stock",
            "idle_units_elsewhere": "Idle units elsewhere",
            "largest_idle_store": "Largest idle holder",
        },
    )
    theme.note(
        "This is a screen for potential transfers, not an allocation plan: one source store can appear for several "
        "shortages, idle units are not netted against all requests, and transfer costs, distances, size runs and "
        "store clusters are not in the source data."
    )

    st.subheader("Store-SKU exceptions")
    tiers = risk["risk_tier"].tolist()
    default = [t for t in ("Out of stock - recent demand", "Negative book stock") if t in tiers]
    pick = st.multiselect("Risk tier", tiers, default=default)
    items = state.q(Q.risk_items, f, pick, 1000) if pick else None
    if items is not None:
        st.dataframe(
            items,
            hide_index=True,
            use_container_width=True,
            height=380,
            column_config={
                "store": "Store",
                "sku": "SKU",
                "division": "Division",
                "category": "Category",
                "risk_tier": "Risk tier",
                "qty_on_hand": "Book on hand",
                "available_units": "Available",
                "units_last_4w": "Units, last 4 wks",
                "units_last_8w": "Units, last 8 wks",
                "weeks_of_cover": "Weeks of cover",
                "days_since_last_sale": "Days since last sale",
                "stock_status": "Price status",
                "on_hand_source": "On-hand source",
                "available_retail_value": st.column_config.NumberColumn("Available retail value", format="$%,.2f"),
            },
        )
        st.download_button(
            "Download exceptions (CSV)", items.to_csv(index=False).encode(), "retailiq_exceptions.csv", "text/csv"
        )
