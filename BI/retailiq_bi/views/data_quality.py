"""Data quality and pipeline monitoring."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from retailiq_bi import queries as Q
from retailiq_bi import state, theme

STATUS_COLORS = {"PASS": "#E8EEFB", "WARN": "#F6E7E0", "FAIL": "#F2D3C6", "INFO": "#F1F3F6", "NOT_CHECKED": "#F1F3F6"}


def _status_style(df: pd.DataFrame) -> pd.io.formats.style.Styler:
    return df.style.map(lambda v: f"background-color: {STATUS_COLORS.get(v, 'white')}", subset=["status"])


def render() -> None:
    theme.header("Data quality and pipeline", "Source checks, cross-layer reconciliation and Delta table lineage")
    dq = state.q(Q.dq_checks)
    rec = state.q(Q.reconciliation)
    runs = state.q(Q.pipeline_runs)
    counts = dq["status"].value_counts()
    c = st.columns(4)
    theme.kpi(
        c[0],
        "Data-quality checks",
        f"{len(dq)}",
        f"{counts.get('PASS', 0)} pass · {counts.get('INFO', 0)} info",
        "focal",
    )
    theme.kpi(c[1], "Warnings", f"{counts.get('WARN', 0)}", "kept, flagged and documented", "exception")
    theme.kpi(c[2], "Hard failures", f"{counts.get('FAIL', 0)}", "a hard failure stops promotion")
    rp = (rec["status"] == "PASS").sum()
    theme.kpi(
        c[3],
        "Reconciliation",
        f"{rp}/{(rec['status'] != 'NOT_CHECKED').sum()}",
        "metrics matching source across layers",
        "focal",
    )

    st.subheader("Data-quality check catalog")
    status = st.multiselect("Status", sorted(dq["status"].unique()), default=sorted(dq["status"].unique()))
    st.dataframe(
        _status_style(dq[dq["status"].isin(status)]),
        hide_index=True,
        use_container_width=True,
        height=420,
        column_config={"failed_pct": st.column_config.NumberColumn("Failed %", format="%.3f")},
    )

    st.subheader("Cross-layer reconciliation")
    st.caption(
        "Each metric is recomputed in PostgreSQL, Bronze, Silver and Gold and compared with the source-file profile."
    )
    st.dataframe(
        _status_style(rec),
        hide_index=True,
        use_container_width=True,
        height=360,
        column_config={
            "value": st.column_config.NumberColumn(format="%,.2f"),
            "expected": st.column_config.NumberColumn(format="%,.2f"),
        },
    )

    left, right = st.columns([1.4, 1])
    left.subheader("Delta tables (latest version)")
    left.dataframe(
        state.q(Q.table_versions),
        hide_index=True,
        use_container_width=True,
        height=420,
        column_config={"row_count": st.column_config.NumberColumn("Rows", format="%,d")},
    )
    right.subheader("Recent pipeline runs")
    right.dataframe(runs, hide_index=True, use_container_width=True, height=420)
