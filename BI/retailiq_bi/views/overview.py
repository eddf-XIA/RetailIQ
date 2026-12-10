"""Executive overview: KPIs, data-driven findings, revenue trend and division mix."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from retailiq_bi import queries as Q
from retailiq_bi import state, theme


def render() -> None:
    f = state.filters()
    nf = state.no_date(f)
    end = state.data_end()
    theme.header(
        "Executive overview", f"Sales performance for the selected period and inventory position as of {end:%B %d, %Y}"
    )

    k = state.q(Q.sales_kpis, f)
    inv = state.q(Q.inventory_position, nf)
    cover = state.q(Q.forecast_cover, nf)

    c = st.columns(4)
    theme.kpi(c[0], "Net sales", theme.money(k["net_sales"]), "after returns", "focal")
    theme.kpi(c[1], "Gross units sold", theme.num(k["gross_units"]), f"{theme.num(k['return_units'])} units returned")
    theme.kpi(c[2], "Gross margin", theme.pct(k["gross_margin_pct"]), "net sales minus COGS")
    theme.kpi(c[3], "Return rate", theme.pct(k["return_rate"]), "return units / gross units")
    st.write("")
    c = st.columns(4)
    theme.kpi(
        c[0],
        "Available units on hand",
        theme.num(inv["available_units"]),
        f"{theme.money(inv['available_retail_value'])} at current selling price (retail value, not cost)",
        "focal",
    )
    theme.kpi(
        c[1],
        "Weeks of forecast cover",
        f"{cover['weeks_of_cover']:.1f}" if cover["weeks_of_cover"] == cover["weeks_of_cover"] else "n/a",
        "available units / mean weekly forecast, 3 full weeks after the stock date",
    )
    theme.kpi(
        c[2],
        "Store-SKUs out of stock with recent demand",
        theme.num(inv["oos_recent_demand"]),
        "sold in the last 4 weeks, nothing on hand now",
        "exception",
    )
    share = inv["no_sale_8w_units"] / inv["available_units"] if inv["available_units"] else float("nan")
    theme.kpi(
        c[3],
        "Units with no sale in 8 weeks",
        theme.num(inv["no_sale_8w_units"]),
        f"{theme.pct(share)} of available units · {theme.money(inv['no_sale_8w_value'])} retail value",
        "exception",
    )

    st.subheader("What the data shows")
    theme.finding(
        f"Inventory is heavy relative to near-term demand: <b>{cover['weeks_of_cover']:.1f} weeks</b> of "
        f"forecast cover across the selection ({theme.num(cover['available_units'])} available units against "
        f"{theme.num(cover['forecast_next_3w'])} forecast for the 3 full weeks after the stock date)."
    )
    theme.finding(
        f"Stock sits in the wrong places: <b>{theme.pct(share)}</b> of available units are in store-SKUs with "
        f"no sale in 8 weeks, while <b>{theme.num(inv['oos_recent_demand'])}</b> store-SKUs that sold in the last "
        "4 weeks have nothing on hand.",
        exception=True,
    )
    theme.finding(
        f"<b>{theme.pct(k['discounted_unit_share'])}</b> of units in the period sold below full price "
        "(promo, markdown or clearance)."
    )
    theme.note(
        "Indicators describe recorded stock and observed sales. They are planning signals: lost sales and "
        "savings are not measured by this data."
    )

    left, right = st.columns([2.2, 1])
    wk = state.q(Q.weekly_sales, f)
    fig = go.Figure()
    for div, grp in wk.groupby("division"):
        g = grp.sort_values("week_start")
        full = g[g["is_complete_week"]]
        fig.add_trace(
            go.Scatter(
                x=full["week_start"],
                y=full["net_sales"],
                name=div,
                mode="lines",
                line={
                    "color": theme.DIVISION_COLORS.get(div, theme.MUTED),
                    "width": 3 if div == "Scholar Footwear" else 2,
                },
                hovertemplate="%{x|%b %d, %Y}<br>$%{y:,.0f}<extra>" + div + "</extra>",
            )
        )
    fig.update_layout(
        title="Weekly net sales by division (complete weeks)", height=380, yaxis_tickprefix="$", yaxis_tickformat=",.0f"
    )
    left.plotly_chart(fig, use_container_width=True)

    mix = state.q(Q.division_mix, f)
    fig = go.Figure(
        go.Bar(
            x=mix["net_sales"],
            y=mix["division"],
            orientation="h",
            marker_color=[theme.DIVISION_COLORS.get(d, theme.MUTED) for d in mix["division"]],
            text=[
                f"{theme.money(v)} · margin {theme.pct(m)}"
                for v, m in zip(mix["net_sales"], mix["gross_margin_pct"], strict=True)
            ],
            textposition="auto",
            hovertemplate="%{y}: $%{x:,.0f}<extra></extra>",
        )
    )
    fig.update_layout(title="Net sales by division", height=380, xaxis_tickprefix="$", yaxis={"autorange": "reversed"})
    right.plotly_chart(fig, use_container_width=True)
