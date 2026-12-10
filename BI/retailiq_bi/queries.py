"""Named analytical queries behind every dashboard view.

Each function takes a DuckDB connection from ``data.connect`` plus filter values and returns
a DataFrame. The independent verification suite calls the same functions and compares their
output with values recomputed from the raw source files.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import duckdb
import pandas as pd

from retailiq_bi.data import query


@dataclass(frozen=True)
class Filters:
    divisions: tuple[str, ...] = ()
    stores: tuple[str, ...] = ()
    start: date | None = None
    end: date | None = None
    extra: dict = field(default_factory=dict)


def _clause(f: Filters, store_col: str | None, div_col: str | None, date_col: str | None) -> tuple[str, list]:
    parts, params = ["1=1"], []
    if f.divisions and div_col:
        parts.append(f"{div_col} IN (SELECT unnest(?::VARCHAR[]))")
        params.append(list(f.divisions))
    if f.stores and store_col:
        parts.append(f"{store_col} IN (SELECT unnest(?::VARCHAR[]))")
        params.append(list(f.stores))
    if f.start and date_col:
        parts.append(f"{date_col} >= ?")
        params.append(f.start)
    if f.end and date_col:
        parts.append(f"{date_col} <= ?")
        params.append(f.end)
    return " AND ".join(parts), params


# ------------------------------------------------------------------ reference / coverage
def coverage(con: duckdb.DuckDBPyConnection) -> pd.Series:
    return query(
        con,
        """
        SELECT MIN(transaction_date) AS first_date, MAX(transaction_date) AS last_date,
               COUNT(*) AS sales_lines, MAX(_batch_id) AS batch_id,
               COUNT(DISTINCT store_code) AS stores, COUNT(DISTINCT product_no) AS skus
        FROM fact_sales_line""",
    ).iloc[0]


def divisions(con: duckdb.DuckDBPyConnection) -> list[str]:
    return query(con, "SELECT DISTINCT product_division FROM dim_product ORDER BY 1")["product_division"].tolist()


def stores(con: duckdb.DuckDBPyConnection) -> list[str]:
    return query(con, "SELECT store_code FROM dim_store WHERE is_current ORDER BY 1")["store_code"].tolist()


# ------------------------------------------------------------------ sales KPIs and trends
_SALES = """
    FROM fact_sales_line f JOIN dim_product p ON p.product_key = f.product_key
"""


def sales_kpis(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.Series:
    where, params = _clause(f, "f.store_code", "p.product_division", "f.transaction_date")
    return query(
        con,
        f"""
        SELECT SUM(f.sales_amount)                                   AS net_sales,
               SUM(f.gross_units)                                    AS gross_units,
               SUM(f.return_units)                                   AS return_units,
               SUM(f.net_units)                                      AS net_units,
               SUM(f.gross_margin) / NULLIF(SUM(f.sales_amount), 0)  AS gross_margin_pct,
               SUM(f.return_units) / NULLIF(SUM(f.gross_units), 0)   AS return_rate,
               SUM(CASE WHEN f.is_discounted THEN f.gross_units ELSE 0 END) / NULLIF(SUM(f.gross_units), 0)
                                                                     AS discounted_unit_share,
               SUM(f.transaction_count)                              AS transactions
        {_SALES} WHERE {where}""",
        params,
    ).iloc[0]


def weekly_sales(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.DataFrame:
    where, params = _clause(f, "store", "division", "week_start")
    return query(
        con,
        f"""
        SELECT week_start, division, is_complete_week, MAX(days_in_data) AS days_in_data,
               SUM(gross_units) AS gross_units, SUM(return_units) AS return_units,
               SUM(net_sales) AS net_sales, SUM(eow_available_units) AS eow_available_units,
               SUM(eow_available_retail_value) AS eow_available_retail_value,
               SUM(discounted_units) / NULLIF(SUM(gross_units), 0) AS discounted_unit_share,
               SUM(sellout_events) AS sellout_events
        FROM mart_store_division_weekly WHERE {where}
        GROUP BY week_start, division, is_complete_week ORDER BY week_start, division""",
        params,
    )


def division_mix(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.DataFrame:
    where, params = _clause(f, "f.store_code", "p.product_division", "f.transaction_date")
    return query(
        con,
        f"""
        SELECT p.product_division AS division, SUM(f.sales_amount) AS net_sales, SUM(f.gross_units) AS gross_units,
               SUM(f.gross_margin) / NULLIF(SUM(f.sales_amount), 0) AS gross_margin_pct
        {_SALES} WHERE {where} GROUP BY 1 ORDER BY net_sales DESC""",
        params,
    )


def store_ranking(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.DataFrame:
    where, params = _clause(f, "f.store_code", "p.product_division", "f.transaction_date")
    return query(
        con,
        f"""
        SELECT f.store_code AS store, SUM(f.sales_amount) AS net_sales, SUM(f.gross_units) AS gross_units,
               SUM(f.gross_margin) / NULLIF(SUM(f.sales_amount), 0) AS gross_margin_pct,
               SUM(f.return_units) / NULLIF(SUM(f.gross_units), 0) AS return_rate,
               RANK() OVER (ORDER BY SUM(f.sales_amount) DESC) AS sales_rank
        {_SALES} WHERE {where} GROUP BY 1 ORDER BY net_sales DESC""",
        params,
    )


def category_performance(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.DataFrame:
    where, params = _clause(f, "f.store_code", "p.product_division", "f.transaction_date")
    return query(
        con,
        f"""
        SELECT p.product_division AS division, p.product_category AS category,
               SUM(f.gross_units) AS gross_units, SUM(f.sales_amount) AS net_sales,
               SUM(f.gross_margin) / NULLIF(SUM(f.sales_amount), 0) AS gross_margin_pct,
               SUM(f.return_units) / NULLIF(SUM(f.gross_units), 0) AS return_rate,
               SUM(CASE WHEN f.is_discounted THEN f.gross_units ELSE 0 END) / NULLIF(SUM(f.gross_units), 0)
                   AS discounted_unit_share,
               COUNT(DISTINCT f.product_no) AS skus_sold
        {_SALES} WHERE {where} GROUP BY 1, 2 ORDER BY net_sales DESC""",
        params,
    )


def top_skus(con: duckdb.DuckDBPyConnection, f: Filters, limit: int = 15) -> pd.DataFrame:
    where, params = _clause(f, "f.store_code", "p.product_division", "f.transaction_date")
    return query(
        con,
        f"""
        SELECT f.product_no AS sku, p.product_category AS category, p.segment_label AS segment,
               SUM(f.gross_units) AS gross_units, SUM(f.sales_amount) AS net_sales,
               COUNT(DISTINCT f.store_code) AS stores_selling
        {_SALES} WHERE {where} GROUP BY 1, 2, 3 ORDER BY gross_units DESC LIMIT {int(limit)}""",
        params,
    )


# ------------------------------------------------------------------ inventory and planning
def inventory_position(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.Series:
    where, params = _clause(f, "store", "division", None)
    return query(
        con,
        f"""
        SELECT SUM(available_units) AS available_units, SUM(available_retail_value) AS available_retail_value,
               SUM(CASE WHEN risk_tier = 'Out of stock - recent demand' THEN 1 ELSE 0 END) AS oos_recent_demand,
               SUM(CASE WHEN risk_tier = 'No sales in 8 weeks' THEN available_units ELSE 0 END) AS no_sale_8w_units,
               SUM(CASE WHEN risk_tier = 'No sales in 8 weeks' THEN available_retail_value ELSE 0 END)
                   AS no_sale_8w_value,
               SUM(CASE WHEN risk_tier = 'Negative book stock' THEN 1 ELSE 0 END) AS negative_book_stock,
               MAX(as_of_date) AS as_of_date
        FROM mart_inventory_risk_store_sku WHERE {where}""",
        params,
    ).iloc[0]


def forecast_cover(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.Series:
    where, params = _clause(f, "store", "division", None)
    return query(
        con,
        f"""
        SELECT SUM(eow_available_units) AS available_units, SUM(forecast_units_next_4w) AS forecast_next_4w,
               SUM(eow_available_units) / NULLIF(SUM(forecast_weekly_units), 0) AS weeks_of_cover
        FROM mart_replenishment_store_division WHERE {where}""",
        params,
    ).iloc[0]


def risk_summary(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.DataFrame:
    where, params = _clause(f, "store", "division", None)
    return query(
        con,
        f"""
        SELECT risk_tier, COUNT(*) AS store_skus, SUM(available_units) AS available_units,
               SUM(available_retail_value) AS available_retail_value, SUM(units_last_4w) AS units_last_4w
        FROM mart_inventory_risk_store_sku WHERE {where} GROUP BY 1 ORDER BY available_units DESC, store_skus DESC""",
        params,
    )


def risk_items(con: duckdb.DuckDBPyConnection, f: Filters, tiers: list[str], limit: int = 500) -> pd.DataFrame:
    where, params = _clause(f, "store", "division", None)
    params.append(tiers)
    return query(
        con,
        f"""
        SELECT store, product_no AS sku, division, category, risk_tier, qty_on_hand, available_units,
               units_last_4w, units_last_8w, ROUND(weeks_of_cover, 1) AS weeks_of_cover, days_since_last_sale,
               stock_status, available_retail_value, on_hand_source
        FROM mart_inventory_risk_store_sku
        WHERE {where} AND risk_tier IN (SELECT unnest(?::VARCHAR[]))
        ORDER BY units_last_4w DESC, available_retail_value DESC LIMIT {int(limit)}""",
        params,
    )


_TRANSFER = """
    WITH oos AS (
        SELECT store, product_no, division, category, units_last_4w
        FROM mart_inventory_risk_store_sku
        WHERE risk_tier = 'Out of stock - recent demand' AND {where}
    ),
    idle AS (  -- the same SKU holding stock without recent sales (or in excess) at another store
        SELECT store, product_no, available_units
        FROM mart_inventory_risk_store_sku
        WHERE risk_tier IN ('No sales in 8 weeks', 'Excess cover (>26 wks)') AND available_units > 0
    )
"""


def transfer_summary(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.Series:
    """Out-of-stock store-SKUs with recent demand whose SKU is idle at another store."""
    where, params = _clause(f, "store", "division", None)
    return query(
        con,
        _TRANSFER.format(where=where)
        + """
        SELECT COUNT(*) AS oos_store_skus,
               COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM idle i WHERE i.product_no = o.product_no
                                                                  AND i.store <> o.store)) AS with_idle_elsewhere,
               SUM(units_last_4w) AS oos_units_last_4w,
               SUM(units_last_4w) FILTER (WHERE EXISTS (SELECT 1 FROM idle i WHERE i.product_no = o.product_no
                                                                          AND i.store <> o.store)) AS coverable_units
        FROM oos o""",
        params,
    ).iloc[0]


def transfer_candidates(con: duckdb.DuckDBPyConnection, f: Filters, limit: int = 500) -> pd.DataFrame:
    where, params = _clause(f, "store", "division", None)
    return query(
        con,
        _TRANSFER.format(where=where)
        + f"""
        SELECT o.store AS short_store, o.product_no AS sku, o.division, o.category,
               o.units_last_4w AS units_sold_last_4w,
               COUNT(i.store) AS stores_with_idle_stock, SUM(i.available_units) AS idle_units_elsewhere,
               ARG_MAX(i.store, i.available_units) AS largest_idle_store
        FROM oos o JOIN idle i ON i.product_no = o.product_no AND i.store <> o.store
        GROUP BY 1, 2, 3, 4, 5
        ORDER BY units_sold_last_4w DESC, idle_units_elsewhere DESC
        LIMIT {int(limit)}""",
        params,
    )


def replenishment(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.DataFrame:
    where, params = _clause(f, "store", "division", None)
    return query(
        con,
        f"""
        SELECT store, division, planning_action, eow_available_units AS available_units,
               ROUND(forecast_units_next_4w, 1) AS forecast_next_4w,
               ROUND(forecast_lo80_next_4w, 1) AS forecast_lo80_next_4w,
               ROUND(forecast_hi80_next_4w, 1) AS forecast_hi80_next_4w,
               ROUND(actual_weekly_units_8w, 1) AS actual_weekly_units_8w,
               ROUND(weeks_of_cover_forecast, 1) AS weeks_of_cover, eow_available_retail_value AS available_retail_value
        FROM mart_replenishment_store_division WHERE {where}
        ORDER BY weeks_of_cover DESC NULLS LAST""",
        params,
    )


# ------------------------------------------------------------------ forecasting
def champion(con: duckdb.DuckDBPyConnection) -> str:
    return query(con, "SELECT model FROM forecast_model_registry WHERE is_champion").iloc[0, 0]


def forecast_registry(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return query(
        con,
        """SELECT model, kind, description, is_champion, selection_rule, validation_window,
                                test_window, forecast_origin FROM forecast_model_registry ORDER BY kind DESC, model""",
    )


def forecast_metrics(con: duckdb.DuckDBPyConnection, level: str = "overall", window: str | None = None) -> pd.DataFrame:
    params: list = [level]
    w = ""
    if window:
        w = 'AND "window" = ?'
        params.append(window)
    return query(
        con,
        f"""
        SELECT "window", model, segment, n, actual_units, forecast_units, mae, rmse, wape, bias, is_champion
        FROM forecast_metrics WHERE level = ? {w} ORDER BY "window", segment, wape""",
        params,
    )


def forecast_history(con: duckdb.DuckDBPyConnection, f: Filters, model: str, horizon: int) -> pd.DataFrame:
    where, params = _clause(f, "store", "division", None)
    params += [model, horizon]
    return query(
        con,
        f"""
        SELECT target_week, "window", SUM(actual) AS actual, SUM(forecast) AS forecast
        FROM forecast_backtest WHERE {where} AND model = ? AND horizon = ?
        GROUP BY 1, 2 ORDER BY 1""",
        params,
    )


def forecast_forward(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.DataFrame:
    where, params = _clause(f, "store", "division", None)
    return query(
        con,
        f"""
        SELECT target_week, horizon, SUM(forecast) AS forecast, SUM(lo80) AS lo80_sum, SUM(hi80) AS hi80_sum,
               SUM(partial_actual_units) AS partial_actual_units, MAX(partial_actual_days) AS partial_actual_days
        FROM forecast_future WHERE {where} GROUP BY 1, 2 ORDER BY 1""",
        params,
    )


def actual_weekly_units(con: duckdb.DuckDBPyConnection, f: Filters) -> pd.DataFrame:
    where, params = _clause(f, "store", "division", "week_start")
    return query(
        con,
        f"""
        SELECT week_start, is_complete_week, SUM(gross_units) AS gross_units
        FROM mart_store_division_weekly WHERE {where} GROUP BY 1, 2 ORDER BY 1""",
        params,
    )


# ------------------------------------------------------------------ data quality and operations
def dq_checks(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return query(
        con,
        """SELECT check_id, entity, dimension, rule, severity, status, failed_rows, total_rows,
                                failed_pct, handling FROM ops_dq_results ORDER BY
                         CASE status WHEN 'FAIL' THEN 0 WHEN 'WARN' THEN 1 WHEN 'INFO' THEN 2 ELSE 3 END, check_id""",
    )


def reconciliation(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return query(
        con,
        """SELECT layer, metric, value, expected, difference, status, checked_at
                         FROM reconciliation ORDER BY layer, metric""",
    )


def pipeline_runs(con: duckdb.DuckDBPyConnection, limit: int = 20) -> pd.DataFrame:
    return query(
        con,
        f"SELECT run_id, steps, status, recorded_at FROM pipeline_runs ORDER BY recorded_at DESC LIMIT {int(limit)}",
    )


def table_versions(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return query(
        con,
        """
        SELECT layer, table_name, delta_version, last_operation, last_commit_ts, row_count
        FROM table_versions
        QUALIFY ROW_NUMBER() OVER (PARTITION BY layer, table_name ORDER BY last_commit_ts DESC, delta_version DESC) = 1
        ORDER BY CASE layer WHEN 'bronze' THEN 0 WHEN 'silver' THEN 1 ELSE 2 END, table_name""",
    )
