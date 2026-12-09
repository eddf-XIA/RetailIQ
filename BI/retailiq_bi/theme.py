"""RetailIQ visual identity for the dashboard (from the RetailIQ presentation style guide)."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

INK = "#202124"  # main text
MUTED = "#62666D"  # secondary text
FOCAL = "#315BCD"  # brand and focal series
CONTEXT = "#D9DCE2"  # reference marks / context series
EXCEPTION = "#BB603E"  # exceptions needing attention
FOCAL_LIGHT = "#A9BAEA"
DIVISION_COLORS = {"Scholar Footwear": FOCAL, "Femme Footwear": "#7A93D9", "Junior Apparel": MUTED}
TIER_COLORS = {
    "Out of stock - recent demand": EXCEPTION,
    "Negative book stock": EXCEPTION,
    "Low cover (<2 wks)": "#D9A08A",
    "Healthy": FOCAL,
    "Excess cover (>26 wks)": "#7A93D9",
    "No sales in 8 weeks": MUTED,
    "No stock - no recent demand": CONTEXT,
}

pio.templates["retailiq"] = go.layout.Template(
    layout=go.Layout(
        font={"family": "Arial, Helvetica, sans-serif", "size": 14, "color": INK},
        paper_bgcolor="white",
        plot_bgcolor="white",
        colorway=[FOCAL, MUTED, "#7A93D9", EXCEPTION, CONTEXT],
        xaxis={"showgrid": False, "linecolor": CONTEXT, "tickcolor": CONTEXT, "tickfont": {"color": MUTED}},
        yaxis={"gridcolor": "#EEF0F3", "zeroline": False, "linecolor": CONTEXT, "tickfont": {"color": MUTED}},
        margin={"l": 10, "r": 10, "t": 48, "b": 70},
        title={"font": {"size": 17, "color": INK}, "x": 0, "xanchor": "left"},
        # Legends sit below the plot so they never collide with left-aligned titles.
        legend={"orientation": "h", "yanchor": "top", "y": -0.14, "x": 0, "font": {"color": MUTED}},
        hoverlabel={"font": {"family": "Arial"}},
    )
)
pio.templates.default = "retailiq"

CSS = f"""
<style>
.stApp h1, .stApp h2, .stApp h3, .stApp p, .stApp label, .stApp li,
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"], [data-testid="stWidgetLabel"],
[data-testid="stSidebarNav"] span, .riq-kpi, .riq-note, .riq-finding, .riq-wordmark
{{ font-family: Arial, Helvetica, sans-serif !important; }}
.block-container {{ padding-top: 2.2rem; max-width: 1400px; }}
h1 {{ font-size: 2.0rem !important; color: {INK}; font-weight: 700; }}
h2, h3 {{ color: {INK}; }}
.riq-wordmark {{ font-weight: 700; color: {FOCAL}; font-size: 1.35rem; letter-spacing: .01em; }}
.riq-wordmark span {{ color: {MUTED}; font-weight: 400; }}
.riq-subtitle {{ color: {MUTED}; font-size: 1.02rem; margin-top: -0.4rem; margin-bottom: 1.2rem; }}
.riq-kpi {{ border-top: 3px solid {CONTEXT}; padding: .55rem 0 .2rem 0; }}
.riq-kpi.focal {{ border-top-color: {FOCAL}; }}
.riq-kpi.exception {{ border-top-color: {EXCEPTION}; }}
.riq-kpi .label {{ color: {MUTED}; font-size: .86rem; }}
.riq-kpi .value {{ color: {INK}; font-size: 2.05rem; font-weight: 700; line-height: 1.15; }}
.riq-kpi .note {{ color: {MUTED}; font-size: .80rem; }}
.riq-note {{ color: {MUTED}; font-size: .86rem; border-left: 3px solid {CONTEXT};
             padding-left: .7rem; margin: .4rem 0 1rem 0; }}
.riq-finding {{ font-size: 1.02rem; color: {INK}; margin-bottom: .35rem; }}
.riq-finding b {{ color: {FOCAL}; }}
.riq-finding.exception b {{ color: {EXCEPTION}; }}
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, subtitle: str) -> None:
    st.markdown('<div class="riq-wordmark">RetailIQ <span>Analytics</span></div>', unsafe_allow_html=True)
    st.title(title)
    st.markdown(f'<div class="riq-subtitle">{subtitle}</div>', unsafe_allow_html=True)


def kpi(col, label: str, value: str, note: str = "", tone: str = "") -> None:
    col.markdown(
        f'<div class="riq-kpi {tone}"><div class="label">{label}</div><div class="value">{value}</div>'
        f'<div class="note">{note}</div></div>',
        unsafe_allow_html=True,
    )


def note(text: str) -> None:
    st.markdown(f'<div class="riq-note">{text}</div>', unsafe_allow_html=True)


def finding(text: str, exception: bool = False) -> None:
    st.markdown(f'<div class="riq-finding{" exception" if exception else ""}">{text}</div>', unsafe_allow_html=True)


def money(v: float, digits: int = 1) -> str:
    v = float(v or 0)
    if abs(v) >= 1e6:
        return f"${v / 1e6:,.{digits}f}M"
    if abs(v) >= 1e3:
        return f"${v / 1e3:,.{digits}f}K"
    return f"${v:,.0f}"


def num(v: float) -> str:
    return f"{float(v or 0):,.0f}"


def pct(v: float, digits: int = 1) -> str:
    return "n/a" if v is None or pd.isna(v) else f"{float(v) * 100:.{digits}f}%"
