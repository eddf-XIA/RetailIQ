-- =============================================================================
-- RetailIQ Lakehouse - Spark SQL analytics over Gold Delta tables
--
-- Executed by `python -m retailiq.lakehouse.analytics`, which registers the Gold tables
-- as temp views (dim_date, dim_store, dim_product, dim_price_status, fact_sales_line,
-- fact_inventory_daily, mart_store_division_weekly, mart_inventory_risk_store_sku,
-- forecast_metrics, forecast_future, mart_replenishment_store_division) and writes
-- the results to Docs/generated/sql/lakehouse_analytics_results.md.
-- =============================================================================

-- @query g01_star_schema_monthly: Star-schema join - monthly net sales, margin and discount share by division
SELECT d.year_month,
       p.product_division,
       ROUND(SUM(f.sales_amount), 2)                                   AS net_sales,
       ROUND(100 * SUM(f.gross_margin) / SUM(f.sales_amount), 2)       AS margin_pct,
       ROUND(100 * SUM(CASE WHEN ps.is_discounted THEN f.gross_units ELSE 0 END) / SUM(f.gross_units), 1)
                                                                       AS discounted_unit_pct
FROM fact_sales_line f
JOIN dim_date d          ON d.date_key = f.date_key
JOIN dim_product p       ON p.product_key = f.product_key
JOIN dim_price_status ps ON ps.price_status_key = f.price_status_key
GROUP BY d.year_month, p.product_division
ORDER BY d.year_month, p.product_division
LIMIT 12;

-- @query g02_holiday_lift: Average daily units on holiday/event days vs other trading days
SELECT CASE WHEN d.is_holiday_or_event THEN coalesce(d.holiday_name, 'event') ELSE 'Regular trading day' END AS day_type,
       COUNT(DISTINCT d.calendar_date)                         AS days,
       ROUND(SUM(f.gross_units) / COUNT(DISTINCT d.calendar_date), 1) AS avg_units_per_day
FROM fact_sales_line f JOIN dim_date d ON d.date_key = f.date_key
GROUP BY 1
ORDER BY avg_units_per_day DESC;

-- @query g03_store_rank_within_division: Store rank within each division by gross units (DENSE_RANK) and gap to leader
WITH s AS (
    SELECT st.store_code, p.product_division, SUM(f.gross_units) AS units
    FROM fact_sales_line f
    JOIN dim_store st  ON st.store_key = f.store_key
    JOIN dim_product p ON p.product_key = f.product_key
    GROUP BY st.store_code, p.product_division
)
SELECT product_division, store_code, units,
       DENSE_RANK() OVER (PARTITION BY product_division ORDER BY units DESC)          AS division_rank,
       units - FIRST_VALUE(units) OVER (PARTITION BY product_division ORDER BY units DESC) AS gap_to_leader
FROM s
QUALIFY division_rank <= 3
ORDER BY product_division, division_rank;

-- @query g04_inventory_snapshot_trend: Month-end chain on-hand from the daily snapshot fact (partition pruning by month)
SELECT snapshot_month,
       MAX(snapshot_date)                                   AS month_end,
       SUM(CASE WHEN snapshot_date = month_last THEN available_units END) AS available_units_month_end,
       ROUND(SUM(CASE WHEN snapshot_date = month_last THEN available_retail_value END), 0) AS retail_value_month_end
FROM (SELECT *, MAX(snapshot_date) OVER (PARTITION BY snapshot_month) AS month_last FROM fact_inventory_daily) x
GROUP BY snapshot_month
ORDER BY snapshot_month;

-- @query g05_sell_through_rate: Weekly sell-through rate = gross units / (units sold + end-of-week available), by division
SELECT division,
       ROUND(AVG(gross_units / NULLIF(gross_units + eow_available_units, 0)) * 100, 2) AS avg_weekly_sell_through_pct,
       ROUND(PERCENTILE(gross_units / NULLIF(gross_units + eow_available_units, 0), 0.5) * 100, 2) AS median_pct
FROM mart_store_division_weekly
WHERE is_complete_week AND week_start >= DATE '2026-01-12'
GROUP BY division
ORDER BY avg_weekly_sell_through_pct DESC;

-- @query g06_running_ytd: Running cumulative net sales by division across weeks (window frame)
SELECT week_start, division,
       ROUND(SUM(net_sales), 0) AS week_net_sales,
       ROUND(SUM(SUM(net_sales)) OVER (PARTITION BY division ORDER BY week_start
                                       ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 0) AS cumulative_net_sales
FROM mart_store_division_weekly
GROUP BY week_start, division
ORDER BY division, week_start
LIMIT 8;

-- @query g07_risk_tier_value: Inventory risk tiers - store-SKUs, units and retail value at stake (as of data end)
SELECT risk_tier,
       COUNT(*)                                  AS store_skus,
       SUM(available_units)                      AS available_units,
       ROUND(SUM(available_retail_value), 0)     AS available_retail_value,
       ROUND(100 * SUM(available_units) / SUM(SUM(available_units)) OVER (), 1) AS share_of_units_pct
FROM mart_inventory_risk_store_sku
GROUP BY risk_tier
ORDER BY available_units DESC;

-- @query g08_out_of_stock_by_category: Store-SKUs out of stock despite demand in the last 4 weeks, by category
SELECT division, category,
       COUNT(*)                     AS out_of_stock_store_skus,
       SUM(units_last_4w)           AS units_sold_last_4w
FROM mart_inventory_risk_store_sku
WHERE risk_tier = 'Out of stock - recent demand'
GROUP BY division, category
ORDER BY out_of_stock_store_skus DESC
LIMIT 10;

-- @query g09_scd2_point_in_time: SCD Type 2 integrity - every fact row joins exactly one dimension version on its date
SELECT COUNT(*) AS fact_rows,
       SUM(CASE WHEN n_versions = 1 THEN 1 ELSE 0 END) AS rows_with_exactly_one_product_version
FROM (
    SELECT f.date_key, f.product_no, f.store_code, f.sales_type, f.is_return, COUNT(p.product_key) AS n_versions
    FROM fact_sales_line f
    LEFT JOIN dim_product p
      ON p.product_no = f.product_no
     AND f.transaction_date BETWEEN p.effective_from AND COALESCE(p.effective_to, DATE '9999-12-31')
    GROUP BY f.date_key, f.product_no, f.store_code, f.sales_type, f.is_return
) t;

-- @query g10_forecast_accuracy_summary: Test-window accuracy by model (from forecast_metrics)
SELECT model, n, ROUND(mae, 2) AS mae, ROUND(rmse, 2) AS rmse, ROUND(100 * wape, 1) AS wape_pct,
       ROUND(100 * bias, 1) AS bias_pct, is_champion
FROM forecast_metrics
WHERE level = 'overall' AND window = 'test'
ORDER BY wape;

-- @query g11_replenishment_actions: Planning actions by division (weeks of forecast cover)
SELECT division, planning_action, COUNT(*) AS store_series,
       SUM(eow_available_units) AS available_units,
       ROUND(SUM(forecast_units_next_3w), 0) AS forecast_units_next_3w,
       ROUND(PERCENTILE(weeks_of_cover_forecast, 0.5), 1) AS median_weeks_of_cover
FROM mart_replenishment_store_division
GROUP BY division, planning_action
ORDER BY division, available_units DESC;
