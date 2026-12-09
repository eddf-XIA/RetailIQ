"""RetailIQ executive dashboard (Streamlit).

    streamlit run BI/app.py

Reads Gold and ops Delta tables from RETAILIQ_LAKEHOUSE_ROOT (default: ./data/lakehouse).
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from retailiq_bi import state, theme  # noqa: E402
from retailiq_bi.views import (  # noqa: E402
    data_quality,
    demand_inventory,
    forecasts,
    inventory_risk,
    overview,
    stores_products,
)

st.set_page_config(page_title="RetailIQ Analytics", page_icon=None, layout="wide",
                   initial_sidebar_state="expanded")
theme.apply()

con = state.connection()
if con is None:
    st.stop()

state.sidebar_filters(con)

pages = [
    st.Page(overview.render, title="Executive overview", url_path="overview", default=True),
    st.Page(demand_inventory.render, title="Demand and inventory", url_path="demand-inventory"),
    st.Page(stores_products.render, title="Stores and products", url_path="stores-products"),
    st.Page(forecasts.render, title="Forecasts and accuracy", url_path="forecasts"),
    st.Page(inventory_risk.render, title="Inventory risk and replenishment", url_path="inventory-risk"),
    st.Page(data_quality.render, title="Data quality and pipeline", url_path="data-quality"),
]
st.navigation(pages, position="sidebar").run()
