"""Store and product (category / SKU) performance."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from retailiq_bi import queries as Q
from retailiq_bi import state, theme

METRICS = {
    "Net sales": ("net_sales", "$,.0f"),
    "Gross units": ("gross_units", ",.0f"),
    "Gross margin %": ("gross_margin_pct", ".1%"),
    "Return rate": ("return_rate", ".1%"),
}


def render() -> None:
    f = state.filters()
    theme.header("Stores and products", "Which stores and categories drive volume, margin and returns")
    label = st.radio("Rank stores by", list(METRICS), horizontal=True)
    col, fmt = METRICS[label]
    stores = state.q(Q.store_ranking, f).sort_values(col, ascending=False)
    top = set(stores.head(5)["store"])
    fig = go.Figure(
        go.Bar(
            x=stores["store"],
            y=stores[col],
            marker_color=[theme.FOCAL if s in top else theme.CONTEXT for s in stores["store"]],
            hovertemplate="%{x}: %{y:" + fmt + "}<extra></extra>",
        )
    )
    fig.update_layout(
        title=f"{label} by store (top five highlighted)",
        height=360,
        yaxis_tickformat=fmt.lstrip("$"),
        yaxis_tickprefix="$" if fmt.startswith("$") else "",
    )
    st.plotly_chart(fig, use_container_width=True)

    cats = state.q(Q.category_performance, f)
    left, right = st.columns([1.35, 1])
    left.markdown("**Category performance**")
    left.dataframe(
        cats,
        hide_index=True,
        use_container_width=True,
        height=420,
        column_config={
            "net_sales": st.column_config.NumberColumn("Net sales", format="$%,.0f"),
            "gross_units": st.column_config.NumberColumn("Gross units", format="%,d"),
            "gross_margin_pct": st.column_config.NumberColumn("Margin", format="percent"),
            "return_rate": st.column_config.NumberColumn("Return rate", format="percent"),
            "discounted_unit_share": st.column_config.NumberColumn("Sold below full price", format="percent"),
            "skus_sold": st.column_config.NumberColumn("SKUs sold", format="%d"),
        },
    )
    rr = cats[cats["gross_units"] >= 300].sort_values("return_rate")
    chain_rate = float(state.q(Q.sales_kpis, f)["return_rate"] or 0)
    fig = go.Figure(
        go.Bar(
            x=rr["return_rate"] * 100,
            y=rr["category"],
            orientation="h",
            marker_color=[theme.EXCEPTION if r > 1.5 * chain_rate else theme.CONTEXT for r in rr["return_rate"]],
            hovertemplate="%{y}: %{x:.1f}%<extra></extra>",
        )
    )
    fig.add_vline(
        x=chain_rate * 100,
        line_dash="dash",
        line_color=theme.INK,
        annotation_text=f"selection {chain_rate:.1%}",
        annotation_font_color=theme.MUTED,
    )
    fig.update_layout(
        title="Return rate by category (>=300 units; rust = >1.5x selection)",
        height=460,
        xaxis_title="%",
        yaxis={"tickfont": {"size": 11}},
    )
    right.plotly_chart(fig, use_container_width=True)

    st.markdown("**Top SKUs by gross units**")
    st.dataframe(
        state.q(Q.top_skus, f, 20),
        hide_index=True,
        use_container_width=True,
        column_config={
            "net_sales": st.column_config.NumberColumn("Net sales", format="$%,.0f"),
            "gross_units": st.column_config.NumberColumn("Gross units", format="%,d"),
        },
    )
