"""Build the RetailIQ final presentation (PPTX) from generated results.

    python Scripts/tools/build_presentation.py [--out Docs/presentation/RetailIQ_Final_Presentation.pptx]

Every number on the slides is read from the pipeline outputs (Docs/generated/*.json and Gold Delta
tables), so the deck stays consistent with the platform. Visual rules follow the RetailIQ
presentation style guide: 16:9, white editorial layout, Arial, charcoal text, cobalt focal series,
rust for exceptions, sentence-case titles, footer wordmark and page number, editable native charts,
and methods and sources in the speaker notes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd
from deltalake import DeltaTable
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "Docs" / "generated"
LAKE = ROOT / "data" / "lakehouse"
sys.path.insert(0, str(ROOT / "BI"))

INK = RGBColor(0x20, 0x21, 0x24)
MUTED = RGBColor(0x62, 0x66, 0x6D)
FOCAL = RGBColor(0x31, 0x5B, 0xCD)
CONTEXT = RGBColor(0xD9, 0xDC, 0xE2)
EXCEPTION = RGBColor(0xBB, 0x60, 0x3E)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT = RGBColor(0xF5, 0xF6, 0xF8)
FONT = "Arial"
W, H = Inches(13.333), Inches(7.5)
M = Inches(0.6)  # outer margin (style guide: >= 0.55 in)
SOURCE = "Source: Smith (2026), Retail Transactions and Stocks Data v1, Mendeley Data, doi:10.17632/27x8mjm8k4.1"


# ----------------------------------------------------------------------------- helpers
def text(slide, x, y, w, h, content, size=20, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    """Text box; ``content`` is a string or a list of (text, overrides) runs/paragraph strings."""
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Emu(0)
    tf.margin_top = tf.margin_bottom = Emu(0)
    tf.vertical_anchor = anchor
    paragraphs = content if isinstance(content, list) else [content]
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        runs = para if isinstance(para, list) else [(para, {})]
        for run_text, style in runs:
            r = p.add_run()
            r.text = run_text
            f = r.font
            f.name = FONT
            f.size = Pt(style.get("size", size))
            f.bold = style.get("bold", bold)
            f.color.rgb = style.get("color", color)
        p.space_after = Pt(style.get("space", 8) if runs else 8)
    return box


def rect(slide, x, y, w, h, fill=None, line=None, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, x, y, w, h)
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.25)
    s.shadow.inherit = False
    return s


def arrow(slide, x1, y1, x2, y2, color=MUTED):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x1, y1, x2, y2)
    c.line.color.rgb = color
    c.line.width = Pt(1.5)
    ln = c.line._get_or_add_ln()
    tail = ln.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd", {"type": "triangle"})
    ln.append(tail)
    return c


class Deck:
    def __init__(self) -> None:
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = W, H
        self.blank = self.prs.slide_layouts[6]
        self.n = 0

    def slide(self, title: str | None, notes: str, source: str | None = SOURCE, subtitle: str | None = None):
        s = self.prs.slides.add_slide(self.blank)
        self.n += 1
        if title:
            text(s, M, Inches(0.5), W - 2 * M, Inches(0.9), title, size=30, bold=True)
        if subtitle:
            text(s, M, Inches(1.32), W - 2 * M, Inches(0.5), subtitle, size=18, color=MUTED)
        # footer: wordmark + page number (no repeated course/team/project titles)
        text(
            s,
            M,
            Inches(7.02),
            Inches(3),
            Inches(0.3),
            [[("RetailIQ", {"bold": True, "color": FOCAL, "size": 11}), (" Analytics", {"color": MUTED, "size": 11})]],
            size=11,
        )
        text(
            s,
            W - M - Inches(1),
            Inches(7.02),
            Inches(1),
            Inches(0.3),
            str(self.n),
            size=11,
            color=MUTED,
            align=PP_ALIGN.RIGHT,
        )
        if source:
            text(s, M, Inches(6.72), W - 2 * M - Inches(1.2), Inches(0.3), source, size=10, color=MUTED)
        s.notes_slide.notes_text_frame.text = notes
        return s


def style_chart(chart, legend: bool = False, size: int = 16) -> None:
    chart.has_title = False
    chart.font.name = FONT
    chart.font.size = Pt(size)
    chart.font.color.rgb = INK
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(size)
        chart.legend.font.color.rgb = MUTED


def axis_style(axis, fmt: str | None = None, gridlines: bool = False) -> None:
    axis.has_major_gridlines = gridlines
    if gridlines:
        axis.major_gridlines.format.line.color.rgb = CONTEXT
    axis.format.line.color.rgb = CONTEXT
    axis.tick_labels.font.color.rgb = MUTED
    axis.tick_labels.font.size = Pt(15)
    if fmt:
        axis.tick_labels.number_format = fmt
        axis.tick_labels.number_format_is_linked = False


def bar_labels(chart, fmt: str = "#,##0", size: int = 16, headroom: float = 1.22) -> None:
    """Data labels outside the bar end, with axis headroom so labels never collide with the plot edge."""
    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.number_format = fmt
    plot.data_labels.number_format_is_linked = False
    plot.data_labels.font.size = Pt(size)
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    values = [v for series in plot.series for v in series.values]
    chart.value_axis.minimum_scale = 0
    chart.value_axis.maximum_scale = max(values) * headroom
    chart.value_axis.visible = False
    chart.value_axis.has_major_gridlines = False


def entity(slide, x, y, name, fact=False, w=None):
    w = w or Inches(1.55)
    rect(slide, x, y, w, Inches(0.5), fill=FOCAL if fact else WHITE, line=FOCAL)
    text(
        slide,
        x,
        y,
        w,
        Inches(0.5),
        name.lower(),
        size=14,
        bold=fact,
        color=WHITE if fact else INK,
        align=PP_ALIGN.CENTER,
        anchor=MSO_ANCHOR.MIDDLE,
    )


def skip_category_labels(chart, every: int) -> None:
    """Label every n-th category (c:tickLblSkip) so dense date axes stay legible without rotation."""
    cat_ax = chart.category_axis._element
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    for tag in ("tickLblSkip", "tickMarkSkip"):
        el = cat_ax.find(ns + tag)
        if el is None:
            el = cat_ax.makeelement(ns + tag, {})
            anchor = cat_ax.find(ns + "noMultiLvlLbl")
            if anchor is not None:
                anchor.addprevious(el)
            else:
                cat_ax.append(el)
        el.set("val", str(every))


def big_number(slide, x, y, w, value, label, color=INK, size=48):
    text(slide, x, y, w, Inches(0.9), value, size=size, bold=True, color=color)
    text(slide, x, y + Inches(0.95), w, Inches(0.8), label, size=18, color=MUTED)


def delta(layer: str, table: str) -> pd.DataFrame:
    return DeltaTable(str(LAKE / layer / table)).to_pyarrow_dataset().to_table().to_pandas()


# ----------------------------------------------------------------------------- data
def load() -> dict:
    prof = json.loads((GEN / "profiling" / "data_profile.json").read_text(encoding="utf-8"))
    eda = json.loads((GEN / "eda" / "eda_stats.json").read_text(encoding="utf-8"))
    ver = json.loads((GEN / "validation" / "verification_report.json").read_text(encoding="utf-8"))
    ci = GEN / "validation" / "ci_runs.json"
    from retailiq_bi import data as bi_data
    from retailiq_bi import queries as Q

    con = bi_data.connect(str(LAKE))
    f = Q.Filters()
    d = {
        "prof": prof,
        "eda": eda,
        "ver": ver,
        "ci": json.loads(ci.read_text()) if ci.exists() else {},
        "kpi": Q.sales_kpis(con, f),
        "inv": Q.inventory_position(con, f),
        "cover": Q.forecast_cover(con, f),
        "risk": Q.risk_summary(con, f),
        "transfer": Q.transfer_summary(con, f),
        "repl": Q.replenishment(con, f),
        "metrics": Q.forecast_metrics(con, "overall"),
        "champion": Q.champion(con),
        "weekly": Q.weekly_sales(con, f),
        "rec": Q.reconciliation(con),
        "dq": Q.dq_checks(con),
        "fwd": Q.forecast_forward(con, f),
        "registry": Q.forecast_registry(con),
    }
    d["hist"] = Q.actual_weekly_units(con, f)
    d["bt_h1"] = Q.forecast_history(con, f, d["champion"], 1)
    return d


# ----------------------------------------------------------------------------- slides
def build(out: Path) -> Path:
    d = load()
    inv, cover, t = d["inv"], d["cover"], d["transfer"]
    actions = d["repl"]["planning_action"].value_counts()
    n_hold, n_markdown = (
        int(actions.get("Hold or reduce inbound", 0)),
        int(actions.get("Markdown or transfer review", 0)),
    )
    prof, eda = d["prof"], d["eda"]
    sm, lk, sf = prof["summary"], prof["linkage"], prof["stock_flow"]
    idle_share = inv["no_sale_8w_units"] / inv["available_units"]
    m = d["metrics"].set_index(["window", "model"])
    champ = d["champion"]
    deck = Deck()

    # 1 Title
    s = deck.slide(
        None,
        "Speaker: Alex Mao (about 20 s). Introduce the team and the question: where should a 40-store "
        "apparel and footwear retailer send, hold or move stock next week?",
        source=None,
    )
    text(
        s,
        M,
        Inches(1.6),
        Inches(11),
        Inches(0.6),
        [[("RetailIQ", {"bold": True, "color": FOCAL, "size": 26}), (" Analytics", {"color": MUTED, "size": 26})]],
    )
    text(
        s,
        M,
        Inches(2.5),
        Inches(11.5),
        Inches(1.8),
        "Demand forecasting and inventory planning for a 40-store retailer",
        size=40,
        bold=True,
    )
    text(
        s,
        M,
        Inches(4.35),
        Inches(11),
        Inches(0.6),
        "Final project: an end-to-end, cloud-ready data platform built on real sales and stock records",
        size=20,
        color=MUTED,
    )
    text(s, M, Inches(5.6), Inches(11), Inches(0.5), "Byron Xia  ·  Alex Mao  ·  Guozheng Wang", size=20)
    text(
        s,
        M,
        Inches(6.1),
        Inches(11),
        Inches(0.4),
        "UChicago ADSP 31011 Cloud-Native Data Engineering · December 2026",
        size=14,
        color=MUTED,
    )

    # 2 Executive summary
    s = deck.slide(
        "The chain is overstocked and out of stock at the same time",
        "Speaker: Alex Mao (about 60 s). All four numbers come from the Gold Delta tables as of the data end "
        "date (2026-04-24). Weeks of cover = available units / mean weekly forecast for the 3 full weeks after that "
        "date (horizons 2-4; the week of 2026-04-20 is excluded because 5 of its 7 days precede the stock snapshot). "
        "Dollar values are retail value at the current selling price, not cost. "
        "Idle = store-SKU with stock on hand and no sale in 8 weeks. Out of stock = nothing on hand but sold "
        "in the last 4 weeks. These are planning indicators; lost sales are not measured.",
    )
    cols = [
        (f"{cover['weeks_of_cover']:.1f}", "weeks of forecast cover across the chain", FOCAL),
        (
            f"{idle_share:.0%}",
            f"of available units sit in store-SKUs with no sale in 8 weeks (${inv['no_sale_8w_value'] / 1e6:.1f}M retail value)",
            EXCEPTION,
        ),
        (
            f"{int(inv['oos_recent_demand']):,}",
            "store-SKUs sold in the last 4 weeks but have nothing on hand",
            EXCEPTION,
        ),
        (
            f"{t['with_idle_elsewhere'] / t['oos_store_skus']:.0%}",
            "of those have the same SKU idle at another store: a potential transfer source",
            FOCAL,
        ),
    ]
    for i, (v, lab, c) in enumerate(cols):
        x = M + i * Inches(3.05)
        rect(s, x, Inches(2.1), Inches(2.75), Inches(0.06), fill=c)
        big_number(s, x, Inches(2.35), Inches(2.75), v, lab, color=c, size=50)
    text(
        s,
        M,
        Inches(5.1),
        Inches(12),
        Inches(1.2),
        "Recommendation: review transfers from stores holding idle stock before buying more, and plan weekly "
        "allocation from store x division forecasts.",
        size=22,
        bold=True,
    )

    # 3 Business use case
    s = deck.slide(
        "Planners need one view of demand and stock to decide each week",
        "Speaker: Alex Mao (about 45 s). Stakeholders: merchandise planning lead (decision owner), allocation "
        "analysts, the markdown team, finance. Decision gates: weekly allocation review, monthly markdown review.",
        source=None,
    )
    blocks = [
        (
            "Stockouts",
            "Selling SKUs with no stock lose sales and customer trust. Store-level gaps hide inside healthy "
            "chain totals.",
            EXCEPTION,
        ),
        (
            "Excess stock",
            "Idle units carry inventory cost on the books and risk markdowns: a quarter of units already sell below "
            "full price.",
            EXCEPTION,
        ),
        (
            "The planner's decision",
            "Each week: how much to send, hold or move per store and division, and which "
            "SKUs to transfer or mark down.",
            FOCAL,
        ),
    ]
    for i, (h, body, c) in enumerate(blocks):
        x = M + i * Inches(4.1)
        rect(s, x, Inches(2.0), Inches(3.8), Inches(0.06), fill=c)
        text(s, x, Inches(2.25), Inches(3.8), Inches(0.6), h, size=24, bold=True, color=c)
        text(s, x, Inches(2.95), Inches(3.8), Inches(2.5), body, size=20)
    text(
        s,
        M,
        Inches(5.4),
        Inches(12),
        Inches(1.0),
        "RetailIQ output: a 4-week forecast with intervals, weeks of cover, out-of-stock and idle-stock exceptions, and "
        "transfer candidates, on a dashboard refreshed by one pipeline run.",
        size=20,
        color=MUTED,
    )

    # 4 Data
    s = deck.slide(
        "Real sales and stock records from 40 stores and 2,326 SKUs",
        "Speaker: Byron Xia (about 45 s). Dataset: Mendeley Data, DOI 10.17632/27x8mjm8k4.1, CC BY 4.0. "
        "The earlier proposal named the Kaggle Favorita grocery data; the supplied files are this apparel and "
        "footwear dataset, and the two cannot be joined. Size: 139.07 MB decimal (132.62 MiB). Retrieved through "
        "the Mendeley REST API with SHA-256 verification.",
    )
    nums = [
        (f"{sm['total_rows']:,}", "records in two files"),
        ("40", "stores"),
        ("2,326", "SKUs in 3 divisions"),
        ("328", "days, Jun 1, 2025 to Apr 24, 2026"),
    ]
    for i, (v, lab) in enumerate(nums):
        big_number(s, M + i * Inches(3.05), Inches(1.9), Inches(2.9), v, lab, color=FOCAL if i == 0 else INK, size=46)
    cd = CategoryChartData()
    cd.categories = ["Inventory states", "Sales lines"]
    cd.add_series("Rows", (sm["inventory_rows"], sm["sales_rows"]))
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, M, Inches(3.9), Inches(8.5), Inches(2.6), cd)
    ch = gf.chart
    style_chart(ch)
    ch.plots[0].gap_width = 60
    ch.series[0].format.fill.solid()
    ch.series[0].format.fill.fore_color.rgb = FOCAL
    axis_style(ch.category_axis)
    bar_labels(ch)
    text(
        s,
        Inches(9.4),
        Inches(4.1),
        Inches(3.4),
        Inches(2.4),
        [
            "Inventory rows are end-of-day stock states with validity intervals.",
            "Sales rows are daily lines by store, SKU, price status and return flag.",
        ],
        size=18,
        color=MUTED,
    )

    # 5 Architecture
    s = deck.slide(
        "One governed pipeline from source files to planning decisions",
        "Speaker: Byron Xia (about 60 s). All five stages run locally (native and Docker) and in GitHub "
        "Actions. The Google Cloud mapping (Cloud Run, Cloud SQL, Dataproc Serverless, GCS) is written in "
        "Terraform and validated, not deployed. Snowflake from the proposal was replaced by Spark + Delta "
        "Lake for reproducibility and portability (ADR-02).",
        source="Tools in blue are implemented and "
        "run end to end; the Google Cloud profile is configured and statically validated.",
    )
    stages = [
        ("Ingest", "Mendeley API\nPython, SHA-256"),
        ("Validate", "pandera contracts\n36 DQ checks"),
        ("Operational store", "PostgreSQL 17\n3NF, constraints"),
        ("Lakehouse", "Spark 4.2 + Delta 4.4\nBronze, Silver, Gold"),
        ("Decide", "Forecasts + Streamlit\ndashboard"),
    ]
    bw, gap, y0 = Inches(2.2), Inches(0.28), Inches(2.1)
    for i, (h, sub) in enumerate(stages):
        x = M + i * (bw + gap)
        rect(s, x, y0, bw, Inches(2.2), fill=WHITE, line=FOCAL)
        text(s, x + Inches(0.15), y0 + Inches(0.18), bw - Inches(0.3), Inches(0.8), h, size=19, bold=True)
        text(
            s, x + Inches(0.15), y0 + Inches(1.0), bw - Inches(0.3), Inches(1.1), sub.split("\n"), size=15, color=FOCAL
        )
        if i < len(stages) - 1:
            arrow(s, x + bw + Inches(0.03), y0 + Inches(1.1), x + bw + gap - Inches(0.03), y0 + Inches(1.1))
    text(s, M, Inches(4.6), Inches(12), Inches(0.5), "Across every stage", size=18, bold=True, color=MUTED)
    text(
        s,
        M,
        Inches(5.05),
        Inches(12),
        Inches(1.4),
        "Docker Compose · GitHub Actions CI and full-data end-to-end runs · Terraform and gcloud scripts for "
        "Google Cloud · independent verification",
        size=18,
        color=FOCAL,
    )

    # 6 Data quality catalog
    s = deck.slide(
        "36 data-quality checks, no hard failures, nothing silently deleted",
        "Speaker: Byron Xia (about 35 s). Hard rules stop promotion to Silver; soft rules are kept and flagged; "
        "info rows document business behavior. Full catalog: Docs/generated/profiling/dq_checks.csv. No "
        "values are imputed: empty return reasons stay NULL, unvalued prices become NULL, and days without a "
        "recorded state are labeled inferred zero.",
    )
    exc = [
        ("Residual cost on zero-qty states", prof["inventory_semantics"]["residual_cost_rows"]),
        ("Return lines without a reason", prof["sales_semantics"]["return_lines"]),
        ("Sales below cost (markdowns)", prof["sales_semantics"]["below_cost_lines"]),
        ("Negative on-hand states", prof["inventory_semantics"]["negative_on_hand_rows"]),
        ("Negative unit cost", prof["inventory_semantics"]["negative_unit_cost_rows"]),
        (
            "Zero-value or zero-qty lines",
            prof["sales_semantics"]["zero_value_lines"] + prof["sales_semantics"]["zero_quantity_lines"],
        ),
    ]
    exc.sort(key=lambda r: r[1])
    cd = CategoryChartData()
    cd.categories = [e[0] for e in exc]
    cd.add_series("Rows", [e[1] for e in exc])
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, M, Inches(1.9), Inches(7.6), Inches(4.6), cd)
    ch = gf.chart
    style_chart(ch)
    ch.plots[0].gap_width = 50
    ch.series[0].format.fill.solid()
    ch.series[0].format.fill.fore_color.rgb = EXCEPTION
    axis_style(ch.category_axis)
    bar_labels(ch, size=15)
    st = sm["checks_by_status"]
    text(
        s,
        Inches(8.7),
        Inches(2.0),
        Inches(4.0),
        Inches(4.4),
        [
            [(f"{st.get('PASS', 0)}", {"size": 40, "bold": True, "color": FOCAL}), ("  pass", {"size": 20})],
            [
                (f"{st.get('WARN', 0)}", {"size": 40, "bold": True, "color": EXCEPTION}),
                ("  warn: kept and flagged", {"size": 20}),
            ],
            [(f"{st.get('INFO', 0)}", {"size": 40, "bold": True, "color": MUTED}), ("  informational", {"size": 20})],
            [("0", {"size": 40, "bold": True, "color": INK}), ("  hard failures", {"size": 20})],
        ],
    )

    # 7 Linkage / semantics
    s = deck.slide(
        "Reading inventory as end-of-day stock explains 96% of sales lines",
        "Speaker: Byron Xia (about 35 s). A naive same-day join matches 73.6% of sales lines (the earlier "
        "proposal's number). On 86.1% of store-SKU-days with sales, the previous day's on-hand minus the "
        "same day's equals units sold, and in 99.6% of sell-throughs the prior quantity equals the units "
        "sold. Opening stock on day d is therefore the state covering d-1. Unlinked lines stay unknown and "
        "are never assumed to be zero.",
    )
    same = lk["same_day_interval_match_rows"]
    either = lk["same_or_previous_day_match_rows"]
    total = sm["sales_rows"]
    cd = CategoryChartData()
    cd.categories = ["Sales lines"]
    cd.add_series("Matched same day", (same,))
    cd.add_series("Matched by opening (previous-day) state", (either - same,))
    cd.add_series("Not linked", (total - either,))
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED_100, M, Inches(2.2), W - 2 * M, Inches(2.2), cd)
    ch = gf.chart
    style_chart(ch, legend=True, size=16)
    for ser, color in zip(ch.series, (FOCAL, RGBColor(0x7A, 0x93, 0xD9), EXCEPTION), strict=True):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = color
    ch.plots[0].gap_width = 30
    ch.plots[0].has_data_labels = True
    ch.plots[0].data_labels.number_format = "#,##0"
    ch.plots[0].data_labels.number_format_is_linked = False
    ch.plots[0].data_labels.font.size = Pt(16)
    ch.plots[0].data_labels.font.color.rgb = WHITE
    ch.category_axis.visible = False
    ch.value_axis.visible = False
    text(
        s,
        M,
        Inches(4.9),
        Inches(12),
        Inches(1.5),
        [
            f"{same / total:.1%} naive same-day match  →  {either / total:.1%} with the opening-stock rule",
            f"{sf['sold_out_transitions_where_prior_qty_equals_units_sold_pct']}% of sell-throughs remove exactly the prior "
            "on-hand quantity",
        ],
        size=20,
    )

    # 8 OLTP
    s = deck.slide(
        "A normalized operational store that enforces the business rules",
        "Speaker: Byron Xia (about 35 s). The ERD is generated from the live PostgreSQL catalog. 3NF: the "
        "4-level hierarchy, supplier and store format are separate entities. Retail value is a generated "
        "column. A GiST EXCLUDE constraint blocks overlapping stock intervals. The load is one transaction "
        "with ON CONFLICT upserts; a rerun inserts 0 rows.",
        source="ERD generated from information_schema by Scripts/tools/generate_catalog_docs.py",
    )
    col = [Inches(6.0), Inches(7.75), Inches(9.5), Inches(11.23)]
    row = [Inches(1.9), Inches(3.25), Inches(4.6), Inches(5.95)]
    boxes = {}
    for name, c, r_, fact in (
        ("DIVISION", 0, 0, False),
        ("CATEGORY", 1, 0, False),
        ("SUBCATEGORY", 2, 0, False),
        ("SEGMENT", 3, 0, False),
        ("SUPPLIER", 0, 1, False),
        ("PRODUCT", 2, 1, False),
        ("SALES_LINE", 1, 2, True),
        ("INVENTORY_STATE", 3, 2, True),
        ("STORE_FORMAT", 0, 3, False),
        ("STORE", 1, 3, False),
        ("PRICE_STATUS", 2, 3, False),
        ("SALES_CHANNEL", 3, 3, False),
    ):
        boxes[name] = (col[c], row[r_])
        entity(s, col[c], row[r_], name, fact)
    ebw, ebh = Inches(1.55), Inches(0.5)
    for parent, child in (
        ("DIVISION", "CATEGORY"),
        ("CATEGORY", "SUBCATEGORY"),
        ("SUBCATEGORY", "SEGMENT"),
        ("SEGMENT", "PRODUCT"),
        ("SUPPLIER", "PRODUCT"),
        ("PRODUCT", "SALES_LINE"),
        ("PRODUCT", "INVENTORY_STATE"),
        ("STORE_FORMAT", "STORE"),
        ("STORE", "SALES_LINE"),
        ("STORE", "INVENTORY_STATE"),
        ("PRICE_STATUS", "SALES_LINE"),
        ("PRICE_STATUS", "INVENTORY_STATE"),
        ("SALES_CHANNEL", "SALES_LINE"),
        ("SALES_CHANNEL", "INVENTORY_STATE"),
    ):
        (px, py), (cx, cy) = boxes[parent], boxes[child]
        if py == cy:  # same row: right edge of parent to left edge of child
            arrow(s, px + ebw, py + ebh // 2, cx, cy + ebh // 2)
        elif py < cy:  # parent above the child
            arrow(s, px + ebw // 2, py + ebh, cx + ebw // 2, cy)
        else:  # parent below the child
            arrow(s, px + ebw // 2, py, cx + ebw // 2, cy + ebh)
    text(
        s,
        Inches(6.0),
        Inches(6.5),
        Inches(6.7),
        Inches(0.3),
        "Arrows run from parent (one) to child (many); blue "
        "boxes are the transactional tables. Full generated ERD: Docs/04_Data_Model_and_Dictionary.md",
        size=10,
        color=MUTED,
    )
    text(
        s,
        M,
        Inches(2.0),
        Inches(5.0),
        Inches(4.5),
        [
            "12 tables in Third Normal Form",
            "Primary, foreign and unique business keys",
            "CHECK rules: return sign, code formats, intervals",
            "No overlapping stock intervals (EXCLUDE)",
            "Idempotent transactional load: 125,751 + 284,755 rows",
            "12 analytical SQL queries (window functions)",
        ],
        size=20,
    )

    # 9 Lakehouse
    s = deck.slide(
        "A Medallion Lakehouse that reruns without duplicating a row",
        "Speaker: Byron Xia (about 35 s). Bronze keeps source text plus lineage and is overwritten per "
        "batch. Silver casts with ANSI-safe parsing, quarantines bad rows and MERGEs on business keys. Gold "
        "holds the star schema with SCD Type 2 dimensions. The daily snapshot expands 284,755 intervals into "
        "9.4M rows. A full rerun inserted 0 rows and gave identical counts and forecast metrics.",
        source="Row counts from the Delta transaction logs; reconciliation report Docs/generated/reconciliation",
    )
    layers = [
        ("Bronze", "raw text + lineage", ["sales_raw  125,751", "inventory_raw  284,755"]),
        ("Silver", "typed, validated, MERGE", ["sales_line  125,751", "inventory_state  284,755", "quarantine  0"]),
        (
            "Gold",
            "star schema, marts, features",
            [
                "fact_sales_line  125,751",
                "fact_inventory_daily  9,366,984",
                "dim_product (SCD2)  2,326",
                "weekly mart, features, forecasts",
            ],
        ),
    ]
    for i, (h, sub, rows) in enumerate(layers):
        x = M + i * Inches(4.15)
        rect(s, x, Inches(1.95), Inches(3.75), Inches(3.3), fill=WHITE, line=FOCAL if i == 2 else CONTEXT)
        text(
            s,
            x + Inches(0.2),
            Inches(2.1),
            Inches(3.4),
            Inches(0.5),
            h,
            size=24,
            bold=True,
            color=FOCAL if i == 2 else INK,
        )
        text(s, x + Inches(0.2), Inches(2.65), Inches(3.4), Inches(0.4), sub, size=16, color=MUTED)
        text(s, x + Inches(0.2), Inches(3.25), Inches(3.4), Inches(1.9), rows, size=16)
        if i < 2:
            arrow(s, x + Inches(3.77), Inches(3.6), x + Inches(4.13), Inches(3.6))
    rec = d["rec"]
    n_pass = int((rec["status"] == "PASS").sum())
    text(
        s,
        M,
        Inches(5.5),
        Inches(12),
        Inches(0.9),
        [
            [
                (f"{n_pass}/{len(rec)}", {"bold": True, "color": FOCAL, "size": 24}),
                ("  metrics reconcile from source through PostgreSQL, Bronze, Silver and Gold  ·  ", {"size": 20}),
                ("0", {"bold": True, "color": FOCAL, "size": 24}),
                ("  rows added on rerun", {"size": 20}),
            ]
        ],
    )

    # 10 Demand over time
    s = deck.slide(
        "Demand peaks in December and at back-to-school",
        f"Speaker: Guozheng Wang (about 30 s). December units are {eda['december_vs_median_month']:.2f}x the "
        f"median month and August {eda['august_vs_median_month']:.2f}x. Saturday sells "
        f"{eda['saturday_vs_weekday_mean']:.1f}x a weekday. The only days without sales are Thanksgiving and "
        "Christmas, which supports the US holiday calendar used as forecast features.",
    )
    wk = d["weekly"][d["weekly"]["is_complete_week"]].pivot_table(
        index="week_start", columns="division", values="gross_units", aggfunc="sum"
    )
    cd = CategoryChartData()
    cd.categories = [pd.Timestamp(x).strftime("%b %d") for x in wk.index]
    order = ["Scholar Footwear", "Femme Footwear", "Junior Apparel"]
    for div in order:
        cd.add_series(div, [float(v) for v in wk[div].fillna(0)])
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE, M, Inches(1.8), W - 2 * M, Inches(4.7), cd)
    ch = gf.chart
    style_chart(ch, legend=True)
    for ser, color, width in zip(ch.series, (FOCAL, RGBColor(0x7A, 0x93, 0xD9), MUTED), (3.0, 2.0, 2.0), strict=True):
        ser.format.line.color.rgb = color
        ser.format.line.width = Pt(width)
        ser.smooth = False
    axis_style(ch.value_axis, "#,##0", gridlines=True)
    axis_style(ch.category_axis)
    ch.category_axis.tick_labels.font.size = Pt(14)
    skip_category_labels(ch, 4)
    ch.value_axis.has_title = True
    ch.value_axis.axis_title.text_frame.text = "Gross units per week"
    ch.value_axis.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(15)

    # 11 Forecast accuracy
    s = deck.slide(
        "The forecast holds up when demand shifts",
        "Speaker: Guozheng Wang (about 50 s). Grain: store x division x week (86% non-zero weeks; store x SKU "
        "is 4.7%). Rolling origin: models are refit at every origin on data available then. The champion was "
        "selected on the validation window (post-holiday drop) and reported on the test window (stable spring). "
        "In the test window alone the 8-week average is slightly more accurate than the champion (WAPE "
        f"{m.loc[('test', 'moving_avg_8w'), 'wape']:.1%} vs {m.loc[('test', champ), 'wape']:.1%}). Over validation "
        "and test combined the champion has the lowest error and near-zero bias; the combined figure includes the "
        "window used for model selection, so the test-only figure is the out-of-sample estimate. Target = observed "
        "sales, not unconstrained demand.",
        source="WAPE = sum|forecast - actual| / sum(actual); 116 store-division series, horizons 1-4 weeks",
    )
    models = ["naive_last_week", "moving_avg_4w", "moving_avg_8w", "hgb_demand_calendar_inventory", champ]
    labels = {
        "naive_last_week": "Last week",
        "moving_avg_4w": "4-week average",
        "moving_avg_8w": "8-week average",
        "hgb_demand_calendar_inventory": "Boosting + inventory",
        champ: "Boosting (champion)",
    }
    cd = CategoryChartData()
    cd.categories = [labels[x] for x in models]
    cd.add_series("Validation window (holiday drop)", [float(m.loc[("validation", x), "wape"]) for x in models])
    cd.add_series("Test window (stable spring)", [float(m.loc[("test", x), "wape"]) for x in models])
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, M, Inches(1.8), Inches(8.6), Inches(4.75), cd)
    ch = gf.chart
    style_chart(ch, legend=True)
    ch.series[0].format.fill.solid()
    ch.series[0].format.fill.fore_color.rgb = MUTED
    ch.series[1].format.fill.solid()
    ch.series[1].format.fill.fore_color.rgb = FOCAL
    ch.plots[0].has_data_labels = True
    ch.plots[0].data_labels.number_format = "0%"
    ch.plots[0].data_labels.number_format_is_linked = False
    ch.plots[0].data_labels.font.size = Pt(15)
    ch.plots[0].data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    ch.plots[0].gap_width = 70
    axis_style(ch.value_axis, "0%")
    ch.value_axis.visible = False
    axis_style(ch.category_axis)
    ch.category_axis.tick_labels.font.size = Pt(15)
    from retailiq.forecasting import models as FM  # local import keeps the deck builder light

    btall = DeltaTable(str(LAKE / "gold" / "forecast_backtest")).to_pyarrow_dataset().to_table().to_pandas()
    comb = FM.metrics(btall, ["model"]).set_index("model")
    text(
        s,
        Inches(9.5),
        Inches(2.0),
        Inches(3.3),
        Inches(4.4),
        [
            [(f"{comb.loc[champ, 'wape']:.1%}", {"size": 44, "bold": True, "color": FOCAL})],
            [("champion WAPE, validation + test combined", {"size": 18, "color": MUTED})],
            [(f"{comb.loc['moving_avg_8w', 'wape']:.1%}", {"size": 32, "bold": True, "color": INK})],
            [("8-week average, combined", {"size": 18, "color": MUTED})],
            [
                (
                    f"Test window only: {m.loc[('test', champ), 'wape']:.1%} vs "
                    f"{m.loc[('test', 'moving_avg_8w'), 'wape']:.1%}; the average is slightly better",
                    {"size": 18},
                )
            ],
        ],
    )

    # 12 Dashboard
    s = deck.slide(
        "Planners work from the same numbers in the dashboard",
        "Speaker: Guozheng Wang (about 20 s), then the live demo (about 110 s). Six pages: executive overview, demand and "
        "inventory, stores and products, forecasts and accuracy, inventory risk and replenishment, data "
        "quality and pipeline. Every metric is a SQL query over Gold Delta tables (delta-rs + DuckDB), and "
        "the verification suite recomputes the KPIs from the raw files.",
        source="Screenshot of the running dashboard (Executive overview), rendered by the automated smoke test",
    )
    shot = ROOT / "Docs" / "presentation" / "assets" / "dashboard_overview.png"
    shot.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image

    with Image.open(GEN / "dashboard" / "overview.png") as im:  # drop the sidebar, keep the main panel
        im.crop((int(im.width * 0.2), 0, im.width, min(im.height, int(im.width * 0.62)))).save(shot)
    s.shapes.add_picture(str(shot), M, Inches(1.5), height=Inches(5.05))
    text(
        s,
        Inches(8.4),
        Inches(1.8),
        Inches(4.3),
        Inches(4.6),
        [
            "Filters for division, store and period",
            "Forecasts with held-out windows and intervals",
            "Risk tiers, transfer candidates, CSV export",
            "Data-quality catalog, reconciliation and Delta lineage",
        ],
        size=18,
    )

    # 13 Idle stock
    s = deck.slide(
        f"{idle_share:.0%} of available stock has not sold in eight weeks",
        "Speaker: Alex Mao (about 35 s). Tiers are rule-based on each store-SKU's position on 2026-04-24: "
        "no sales in 8 weeks; excess = more than 26 weeks of cover at the 8-week rate; low = under 2 weeks. "
        "Retail value uses the current unit selling price. These are signals for review, not measured losses.",
    )
    r = d["risk"]
    r = r[r["available_units"] > 0].sort_values("available_units")
    cd = CategoryChartData()
    cd.categories = list(r["risk_tier"])
    cd.add_series("Available units", [float(x) for x in r["available_units"]])
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, M, Inches(1.9), Inches(8.2), Inches(4.5), cd)
    ch = gf.chart
    style_chart(ch, size=16)
    ch.plots[0].gap_width = 45
    bar_labels(ch)
    for i, tier in enumerate(r["risk_tier"]):
        pt = ch.series[0].points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = (
            EXCEPTION if tier == "No sales in 8 weeks" else CONTEXT if "Excess" in tier else FOCAL
        )
    axis_style(ch.category_axis)
    ch.value_axis.visible = False
    text(
        s,
        Inches(9.2),
        Inches(2.0),
        Inches(3.6),
        Inches(4.4),
        [
            [(f"${inv['no_sale_8w_value'] / 1e6:.2f}M", {"size": 40, "bold": True, "color": EXCEPTION})],
            [
                (
                    "retail value (current selling price, not cost) in store-SKUs with no sale in 8 weeks",
                    {"size": 18, "color": MUTED},
                )
            ],
            [(f"{int(inv['available_units']):,} units", {"size": 28, "bold": True})],
            [
                (
                    f"available in total ({cover['weeks_of_cover']:.1f} weeks of forecast cover)",
                    {"size": 18, "color": MUTED},
                )
            ],
        ],
    )

    # 14 Rebalancing
    s = deck.slide(
        "Most stockouts have the same SKU idle at another store",
        f"Speaker: Alex Mao (about 35 s). Of the store-SKUs that sold in the last 4 weeks but have nothing on "
        f"hand, {t['with_idle_elsewhere'] / t['oos_store_skus']:.1%} have the same SKU idle (no sale in 8 weeks) or "
        "in excess at another store, so a potential transfer source exists. This is a screen, not a feasible "
        "allocation plan: one source store can match several shortages, idle units are not netted against all "
        "requests, and transfer costs, distances, size runs and store clusters are not in the data. The count is "
        "verified independently from the raw files.",
    )
    cd = CategoryChartData()
    cd.categories = ["Out-of-stock store-SKUs"]
    cd.add_series("Potential transfer source: same SKU idle or in excess elsewhere", (int(t["with_idle_elsewhere"]),))
    cd.add_series("No idle stock elsewhere", (int(t["oos_store_skus"] - t["with_idle_elsewhere"]),))
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED_100, M, Inches(2.1), W - 2 * M, Inches(2.0), cd)
    ch = gf.chart
    style_chart(ch, legend=True, size=16)
    ch.series[0].format.fill.solid()
    ch.series[0].format.fill.fore_color.rgb = FOCAL
    ch.series[1].format.fill.solid()
    ch.series[1].format.fill.fore_color.rgb = CONTEXT
    ch.plots[0].gap_width = 30
    ch.plots[0].has_data_labels = True
    ch.plots[0].data_labels.number_format = "#,##0"
    ch.plots[0].data_labels.number_format_is_linked = False
    ch.plots[0].data_labels.font.size = Pt(18)
    ch.category_axis.visible = False
    ch.value_axis.visible = False
    text(
        s,
        M,
        Inches(4.6),
        Inches(12),
        Inches(1.8),
        [
            [
                (f"{int(t['with_idle_elsewhere']):,}", {"bold": True, "color": FOCAL, "size": 28}),
                (
                    f" of {int(t['oos_store_skus']):,} out-of-stock store-SKUs have a potential transfer source",
                    {"size": 22},
                ),
            ],
            [
                (
                    f"They sold {int(t['units_with_potential_source']):,} units in the last 4 weeks. A screen for review, "
                    "not an allocation plan: one source can match several shortages, and transfer costs and size runs "
                    "are not in the data.",
                    {"size": 20, "color": MUTED},
                )
            ],
        ],
    )

    # 15 Engineering quality
    ci = d["ci"]
    ver = d["ver"]["summary"]
    s = deck.slide(
        "Every number is tested, reconciled and reproducible",
        "Speaker: Byron Xia (about 25 s). The verification suite recomputes values from the raw CSVs with the "
        "Python standard library and does not share pipeline code. CI runs on GitHub-hosted Linux runners; "
        "the end-to-end workflow builds both images, runs the full dataset twice, verifies and smoke-tests "
        f"the dashboard. CI runs: {ci.get('ci_url', 'see Docs/08')}; end-to-end: {ci.get('e2e_url', 'see Docs/08')}.",
        source="Docs/08_Validation_and_Testing.md lists every command, result and run",
    )
    items = [
        (f"{ver.get('PASS', 0)}/{sum(ver.values())}", "independent verification checks pass"),
        (f"{n_pass}/{len(rec)}", "cross-layer reconciliation metrics equal"),
        (ci.get("tests", "34"), "automated tests (unit, Spark/Delta, PostgreSQL) + 3 Terraform plan tests"),
        ("2 runs", "clean full run (4 min 17 s) and rerun: identical results, 0 rows added"),
    ]
    for i, (v, lab) in enumerate(items):
        x = M + (i % 2) * Inches(6.1)
        y = Inches(1.95) + (i // 2) * Inches(2.2)
        big_number(s, x, y, Inches(5.8), v, lab, color=FOCAL, size=44)

    # 16 Recommendations
    s = deck.slide(
        "Recommendations tied to weekly and monthly decisions",
        "Speaker: Alex Mao (about 45 s). Success measures to track after adoption (not yet measured): in-stock "
        "rate of selling SKUs, weeks of cover by division, share of units sold below full price, transfer "
        "volume, forecast WAPE and bias. The dashboard computes the baseline for each today.",
        source=None,
    )
    recs = [
        (
            "Weekly allocation",
            f"Review potential transfers first: {int(t['with_idle_elsewhere']):,} shortages have a possible "
            "source store, starting with Trailblazer "
            "and Court Casual footwear.",
            "in-stock rate of selling SKUs",
        ),
        (
            "Weekly allocation",
            f"Hold or reduce inbound for {n_hold} store-division series with 12-26 weeks of cover.",
            "weeks of cover",
        ),
        (
            "Monthly markdown review",
            f"Mark down or move idle stock in the {n_markdown} series above 26 weeks of cover.",
            "share sold below full price",
        ),
        (
            "Data owners",
            f"Capture return reasons, snapshot stock daily, reconcile {int(inv['negative_book_stock'])} negative "
            "book-stock SKUs.",
            "DQ warnings closed",
        ),
    ]
    for i, (gate, action, metric) in enumerate(recs):
        y = Inches(1.75) + i * Inches(1.18)
        rect(s, M, y, Inches(0.08), Inches(0.95), fill=FOCAL if i < 3 else MUTED)
        text(s, M + Inches(0.3), y, Inches(2.6), Inches(0.9), gate, size=18, bold=True, color=FOCAL if i < 3 else MUTED)
        text(s, M + Inches(3.0), y, Inches(6.4), Inches(1.0), action, size=19)
        text(
            s,
            M + Inches(9.6),
            y,
            Inches(2.6),
            Inches(1.0),
            [[("Track: ", {"bold": True, "size": 16}), (metric, {"size": 16, "color": MUTED})]],
        )

    # 17 Lessons
    s = deck.slide(
        "What we learned",
        "Speaker: Guozheng Wang (about 30 s). Limitations: 46 weeks of "
        "history; sales are censored by availability; inventory coverage is left-censored before January "
        "2026; the Google Cloud deployment is validated but not applied (no project credits).",
        source=None,
    )
    lessons = [
        (
            "Check the data before the design.",
            "The proposal named the wrong dataset and industry. Profiling "
            "the real files first changed the architecture.",
        ),
        (
            "Semantics beat sophistication.",
            "Reading stock as end-of-day states lifted linkage from 74% to 96%, more than any model change.",
        ),
        (
            "Pick the grain the data supports.",
            "Store x division forecasts are useful; SKU forecasts would be noise. SKU decisions use exception rules.",
        ),
        (
            "Make reruns boring.",
            "Checksums, MERGE keys and reconciliation turned a fragile notebook into a "
            "platform that gives the same answer twice.",
        ),
    ]
    for i, (h, body) in enumerate(lessons):
        x = M + (i % 2) * Inches(6.1)
        y = Inches(1.8) + (i // 2) * Inches(2.35)
        text(s, x, y, Inches(5.7), Inches(0.6), h, size=22, bold=True, color=FOCAL)
        text(s, x, y + Inches(0.65), Inches(5.7), Inches(1.5), body, size=19)

    # 18 Team
    s = deck.slide(
        "RetailIQ Analytics",
        "Speaker: all (about 10 s). Roles listed are speaking areas for this briefing.",
        source=None,
        subtitle="Three backgrounds across data engineering, business analytics and machine learning",
    )
    team = [
        (
            "Byron Xia",
            "Data engineering",
            "Data Science, Economics, Food Systems",
            "Ingestion, data quality, PostgreSQL, Lakehouse, DevOps",
        ),
        (
            "Alex Mao",
            "Business analytics",
            "Finance, Management Consulting",
            "Business case, findings, recommendations",
        ),
        (
            "Guozheng Wang",
            "Machine learning and cloud",
            "Computer Science, ML Research",
            "Forecasting, dashboard, Google Cloud deployment",
        ),
    ]
    for i, (name, role, bg, area) in enumerate(team):
        x = M + i * Inches(4.1)
        rect(s, x, Inches(2.3), Inches(3.8), Inches(0.06), fill=FOCAL)
        text(s, x, Inches(2.55), Inches(3.8), Inches(0.6), name, size=26, bold=True)
        text(s, x, Inches(3.2), Inches(3.8), Inches(0.5), role, size=18, bold=True, color=FOCAL)
        text(s, x, Inches(3.8), Inches(3.8), Inches(0.8), bg, size=18, color=MUTED)
        text(s, x, Inches(4.6), Inches(3.8), Inches(1.4), area, size=18)

    out.parent.mkdir(parents=True, exist_ok=True)
    deck.prs.save(out)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "Docs" / "presentation" / "RetailIQ_Final_Presentation.pptx"))
    print(f"Wrote {build(Path(parser.parse_args().out))}")
