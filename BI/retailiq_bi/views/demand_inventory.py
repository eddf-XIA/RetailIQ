"""Historical demand and inventory trends."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from retailiq_bi import queries as Q
from retailiq_bi import state, theme


def render() -> None:
    f = state.filters()
    theme.header("Demand and inventory", "Weekly gross units sold, end-of-week stock on hand and price mix")
    wk = state.q(Q.weekly_sales, f)
    full = wk[wk["is_complete_week"]]

    fig = go.Figure()
    for div, g in full.groupby("division"):
        fig.add_trace(
            go.Scatter(
                x=g["week_start"],
                y=g["gross_units"],
                name=div,
                mode="lines",
                line={
                    "color": theme.DIVISION_COLORS.get(div, theme.MUTED),
                    "width": 3 if div == "Scholar Footwear" else 2,
                },
            )
        )
    fig.update_layout(title="Gross units sold per week", height=360, yaxis_title="Units")
    st.plotly_chart(fig, use_container_width=True)

    left, right = st.columns(2)
    stock = wk.groupby("week_start", as_index=False)[["eow_available_units", "gross_units"]].sum()
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=stock["week_start"],
            y=stock["eow_available_units"],
            name="End-of-week available units",
            line={"color": theme.FOCAL, "width": 3},
        )
    )
    fig.update_layout(title="Recorded stock on hand (end of week)", height=340, yaxis_title="Units", showlegend=False)
    left.plotly_chart(fig, use_container_width=True)

    disc = (
        full.groupby("week_start")
        .apply(
            lambda g: (g["discounted_unit_share"] * g["gross_units"]).sum() / max(g["gross_units"].sum(), 1),
            include_groups=False,
        )
        .reset_index(name="share")
    )
    fig = go.Figure(
        go.Scatter(
            x=disc["week_start"],
            y=disc["share"] * 100,
            line={"color": theme.FOCAL, "width": 3},
            hovertemplate="%{x|%b %d}: %{y:.1f}%<extra></extra>",
        )
    )
    fig.update_layout(
        title="Share of units sold below full price", height=340, yaxis_title="%", yaxis_rangemode="tozero"
    )
    right.plotly_chart(fig, use_container_width=True)

    theme.note(
        "Inventory coverage caveat: store-SKUs enter the inventory feed at their first recorded change after "
        "June 1, 2025, and coverage of eventually observed pairs passes 90% only in mid-January 2026. Stock "
        "levels before then are understated (left-censored). Trends from January 2026 onward are on a "
        "comparable basis."
    )

    sell = wk.groupby("week_start", as_index=False)["sellout_events"].sum()
    fig = go.Figure(
        go.Bar(
            x=sell["week_start"],
            y=sell["sellout_events"],
            marker_color=theme.EXCEPTION,
            hovertemplate="%{x|%b %d}: %{y:,} sell-outs<extra></extra>",
        )
    )
    fig.update_layout(title="Sell-through events per week (store-SKU went from stock on hand to none)", height=300)
    st.plotly_chart(fig, use_container_width=True)

    with st.expander("Weekly data table"):
        st.dataframe(wk, use_container_width=True, hide_index=True)
