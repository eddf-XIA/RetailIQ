"""Shared dashboard state: cached Lakehouse connection, cached queries and sidebar filters."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import date

import duckdb
import pandas as pd
import streamlit as st

from retailiq_bi import data
from retailiq_bi import queries as Q

# How often (seconds) the dashboard re-reads the Delta versions of the served tables. A pipeline
# rerun becomes visible within this interval, or immediately with the sidebar "Refresh data" button.
FRESHNESS_SECONDS = int(os.environ.get("RETAILIQ_DASHBOARD_FRESHNESS_SECONDS", "30"))


@st.cache_data(ttl=FRESHNESS_SECONDS, show_spinner=False)
def _fingerprint(root: str) -> str:
    return data.lakehouse_fingerprint(root)


@st.cache_resource(max_entries=2, show_spinner="Opening Lakehouse tables")
def _connect(root: str, fingerprint: str) -> duckdb.DuckDBPyConnection:
    # The fingerprint is part of the cache key: a new Delta version anywhere opens a fresh
    # in-memory copy, and max_entries=2 evicts superseded copies.
    return data.connect(root)


def current_key() -> tuple[str, str]:
    """(Lakehouse root, Delta version fingerprint) used to key every cached object."""
    root = data.lakehouse_root()
    return root, _fingerprint(root)


def refresh() -> None:
    """Force an immediate re-check of the Delta versions."""
    _fingerprint.clear()


def connection() -> duckdb.DuckDBPyConnection | None:
    root, fingerprint = current_key()
    try:
        con = _connect(root, fingerprint)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not open the Lakehouse at `{root}`: {exc}")
        return None
    missing = data.missing_tables(con)
    required = {"fact_sales_line", "dim_product", "mart_store_division_weekly"}
    if required & set(missing):
        st.error(
            f"Gold tables are missing in `{root}`: {sorted(required & set(missing))}. "
            "Run the pipeline first (see README)."
        )
        return None
    return con


@st.cache_data(ttl=600, show_spinner=False)
def run(fn_name: str, lakehouse_key: str, fingerprint: str, *args) -> pd.DataFrame | pd.Series:
    # Parameters are hashed into the cache key (no leading underscore), so each query, each filter
    # combination and each Lakehouse version is cached separately; results never outlive their data.
    con = _connect(lakehouse_key, fingerprint)
    return getattr(Q, fn_name)(con, *args)


def q(fn: Callable, *args):
    """Cached call of a named query in retailiq_bi.queries, keyed on the current Lakehouse version."""
    root, fingerprint = current_key()
    return run(fn.__name__, root, fingerprint, *args)


def sidebar_filters(con: duckdb.DuckDBPyConnection) -> Q.Filters:
    cov = q(Q.coverage)
    first, last = pd.Timestamp(cov["first_date"]).date(), pd.Timestamp(cov["last_date"]).date()
    with st.sidebar:
        st.markdown('<div class="riq-wordmark">RetailIQ <span>Analytics</span></div>', unsafe_allow_html=True)
        st.caption("Retail demand forecasting and inventory planning")
        st.markdown("**Filters**")
        divs = st.multiselect("Division", q(Q.divisions), placeholder="All divisions")
        stores = st.multiselect("Store", q(Q.stores), placeholder="All stores")
        period = st.date_input(
            "Sales period",
            value=(first, last),
            min_value=first,
            max_value=last,
            help="Applies to sales KPIs, trends and store/product views. Inventory risk "
            "and forecasts are as of the data end date.",
        )
        start, end = period if isinstance(period, tuple) and len(period) == 2 else (first, last)
        st.divider()
        st.caption(
            f"Data: {first:%b %d, %Y} to {last:%b %d, %Y} · {int(cov['stores'])} stores · {int(cov['skus']):,} SKUs"
        )
        st.caption(f"Batch `{cov['batch_id']}`")
        st.caption(f"Lakehouse version `{current_key()[1]}` · re-checked every {FRESHNESS_SECONDS}s")
        if st.button("Refresh data", help="Re-read Delta table versions now (after a pipeline run)"):
            refresh()
            st.rerun()
        st.caption(
            "Source: Smith (2026), Retail Transactions and Stocks Data, Mendeley Data, "
            "doi:10.17632/27x8mjm8k4.1 (CC BY 4.0)"
        )
    f = Q.Filters(tuple(divs), tuple(stores), start, end)
    st.session_state["filters"] = f
    st.session_state["data_end"] = last
    return f


def filters() -> Q.Filters:
    return st.session_state.get("filters", Q.Filters())


def no_date(f: Q.Filters) -> Q.Filters:
    return Q.Filters(f.divisions, f.stores)


def data_end() -> date:
    return st.session_state["data_end"]
