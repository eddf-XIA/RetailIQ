"""Forecasts and forecast accuracy."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from retailiq_bi import queries as Q
from retailiq_bi import state, theme


def render() -> None:
    f = state.no_date(state.filters())
    champion = state.q(Q.champion)
    reg = state.q(Q.forecast_registry)
    r0 = reg[reg["is_champion"]].iloc[0]
    theme.header(
        "Forecasts and accuracy",
        "Weekly gross units per store and division: rolling-origin backtests and a 4-week forward forecast",
    )

    c1, c2 = st.columns([1, 2])
    horizon = c1.select_slider("Forecast horizon (weeks ahead)", options=[1, 2, 3, 4], value=1)
    models = reg["model"].tolist()
    model = c2.selectbox(
        "Model", models, index=models.index(champion), format_func=lambda m: f"{m} (champion)" if m == champion else m
    )

    hist = state.q(Q.actual_weekly_units, f)
    bt = state.q(Q.forecast_history, f, model, horizon)
    fwd = state.q(Q.forecast_forward, f)

    fig = go.Figure()
    for window, color in (("validation", "#F1F3F6"), ("test", "#E6ECFA")):
        w = bt[bt["window"] == window]
        if len(w):
            fig.add_vrect(
                x0=pd.Timestamp(w["target_week"].min()) - pd.Timedelta(days=3.5),
                x1=pd.Timestamp(w["target_week"].max()) + pd.Timedelta(days=3.5),
                fillcolor=color,
                line_width=0,
                layer="below",
                annotation_text=f"{window} window",
                annotation_position="top left",
                annotation_font_color=theme.MUTED,
            )
    full = hist[hist["is_complete_week"]]
    fig.add_trace(
        go.Scatter(
            x=full["week_start"],
            y=full["gross_units"],
            name="Actual gross units",
            line={"color": theme.MUTED, "width": 2},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=bt["target_week"],
            y=bt["forecast"],
            name=f"{model}, {horizon}-week-ahead",
            line={"color": theme.FOCAL, "width": 3},
            mode="lines+markers",
            marker={"size": 5},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=fwd["target_week"],
            y=fwd["forecast"],
            name="Forward forecast (champion)",
            line={"color": theme.FOCAL, "width": 3, "dash": "dash"},
            mode="lines+markers",
        )
    )
    single = len(f.stores) == 1 and len(f.divisions) == 1
    if single:
        fig.add_trace(
            go.Scatter(
                x=list(fwd["target_week"]) + list(fwd["target_week"])[::-1],
                y=list(fwd["hi80_sum"]) + list(fwd["lo80_sum"])[::-1],
                fill="toself",
                fillcolor="rgba(49,91,205,0.12)",
                line={"width": 0},
                name="80% interval",
                hoverinfo="skip",
            )
        )
    partial = fwd.dropna(subset=["partial_actual_units"])
    if len(partial):
        fig.add_trace(
            go.Scatter(
                x=partial["target_week"],
                y=partial["partial_actual_units"],
                mode="markers",
                name="Partial week actual (5 trading days)",
                marker={"color": theme.EXCEPTION, "size": 9, "symbol": "diamond"},
            )
        )
    fig.update_layout(
        title="Actual vs forecast gross units per week (current filters)",
        height=430,
        yaxis_title="Units",
        yaxis_rangemode="tozero",
    )
    st.plotly_chart(fig, use_container_width=True)
    if not single:
        theme.note(
            "The 80% interval is shown when exactly one store and one division are selected. Summing store-level "
            "interval bounds would overstate uncertainty for aggregates. Chain-level intervals are in the "
            "forecasting report."
        )

    st.subheader("Accuracy on the held-out windows")
    st.caption(
        f"Champion **{champion}** was selected by the lowest WAPE on the validation window "
        f"({r0['validation_window']}) and reported on the test window ({r0['test_window']}). "
        "WAPE = sum|error| / sum(actual)."
    )
    m = state.q(Q.forecast_metrics, "overall")
    piv = m.pivot_table(index="model", columns="window", values=["wape", "bias", "mae"]).sort_values(("wape", "test"))
    piv.columns = [f"{a.upper()} {b}" for a, b in piv.columns]
    st.dataframe(
        piv.reset_index(),
        hide_index=True,
        use_container_width=True,
        column_config={
            c: st.column_config.NumberColumn(c, format="percent" if c.startswith(("WAPE", "BIAS")) else "%.2f")
            for c in piv.columns
        },
    )

    left, right = st.columns(2)
    h = state.q(Q.forecast_metrics, "horizon", "test")
    fig = go.Figure()
    for mdl, grp in h.groupby("model"):
        g = grp.sort_values("segment")
        fig.add_trace(
            go.Scatter(
                x=g["segment"].astype(int),
                y=g["wape"] * 100,
                name=mdl,
                mode="lines+markers",
                line={
                    "color": theme.FOCAL if mdl == champion else theme.CONTEXT,
                    "width": 3 if mdl == champion else 1.5,
                },
            )
        )
    fig.update_layout(
        title="Test WAPE by horizon", height=340, xaxis_title="Weeks ahead", yaxis_title="WAPE %", xaxis={"dtick": 1}
    )
    left.plotly_chart(fig, use_container_width=True)
    d = state.q(Q.forecast_metrics, "chain_division", "test")
    d = d[d["model"].isin([champion, "moving_avg_8w", "naive_last_week"])]
    fig = go.Figure()
    for mdl, g in d.groupby("model"):
        fig.add_trace(
            go.Bar(
                x=g["segment"],
                y=g["wape"] * 100,
                name=mdl,
                marker_color=theme.FOCAL if mdl == champion else theme.CONTEXT,
            )
        )
    fig.update_layout(
        title="Test WAPE when store forecasts are summed to chain x division",
        height=340,
        barmode="group",
        yaxis_title="WAPE %",
    )
    right.plotly_chart(fig, use_container_width=True)

    with st.expander("Model registry and method"):
        st.dataframe(reg, hide_index=True, use_container_width=True)
        st.markdown(
            "Target: gross units sold. This is observed sales, capped by availability. It is not "
            "unconstrained demand. Features use only information available at the end of the forecast "
            "origin week. Calendar features describe the target week and are known in advance."
        )
