-- =============================================================================
-- 20: analytical SQL over the OLTP model (aggregations and window functions)
--
-- Executed by `python -m retailiq.oltp.analytics`, which runs every query below, times
-- it and writes the results to Docs/generated/sql/postgres_analytics_results.md.
-- Queries are separated by "-- @query <name>: <business question>".
-- =============================================================================

-- @query q01_division_month_rollup: Net sales, units and gross margin by division and month, with subtotals
SELECT COALESCE(ph.division_name, 'ALL DIVISIONS')                 AS division,
       COALESCE(to_char(date_trunc('month', sl.transaction_date), 'YYYY-MM'), 'ALL MONTHS') AS month,
       SUM(sl.qty_sold)::int                                       AS net_units,
       ROUND(SUM(sl.sales_amount), 2)                              AS net_sales,
       ROUND(SUM(sl.sales_amount - sl.cogs), 2)                    AS gross_margin,
       ROUND(100 * SUM(sl.sales_amount - sl.cogs) / NULLIF(SUM(sl.sales_amount), 0), 2) AS margin_pct
FROM retail.sales_line sl
JOIN retail.v_product_hierarchy ph ON ph.product_id = sl.product_id
GROUP BY ROLLUP (ph.division_name, date_trunc('month', sl.transaction_date))
ORDER BY ph.division_name NULLS LAST, date_trunc('month', sl.transaction_date) NULLS LAST
LIMIT 15;

-- @query q02_store_ranking: Rank stores by net sales, with share of chain total and cumulative share (Pareto)
WITH store_sales AS (
    SELECT st.store_code, SUM(sl.sales_amount) AS net_sales
    FROM retail.sales_line sl JOIN retail.store st ON st.store_id = sl.store_id
    GROUP BY st.store_code
)
SELECT store_code,
       ROUND(net_sales, 2)                                                         AS net_sales,
       RANK() OVER (ORDER BY net_sales DESC)                                       AS sales_rank,
       ROUND(100 * net_sales / SUM(net_sales) OVER (), 2)                          AS share_pct,
       ROUND(100 * SUM(net_sales) OVER (ORDER BY net_sales DESC
                                        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
             / SUM(net_sales) OVER (), 2)                                          AS cumulative_share_pct
FROM store_sales
ORDER BY sales_rank
LIMIT 12;

-- @query q03_rolling_7day_units: Daily gross units per division with a trailing 7-day moving average
WITH daily AS (
    SELECT ph.division_name, sl.transaction_date,
           SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return) AS gross_units
    FROM retail.sales_line sl JOIN retail.v_product_hierarchy ph ON ph.product_id = sl.product_id
    GROUP BY ph.division_name, sl.transaction_date
)
SELECT division_name, transaction_date, gross_units::int,
       ROUND(AVG(gross_units) OVER (PARTITION BY division_name ORDER BY transaction_date
                                    ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 2) AS units_7d_avg
FROM daily
WHERE transaction_date BETWEEN DATE '2025-12-15' AND DATE '2025-12-24'
ORDER BY division_name, transaction_date
LIMIT 12;

-- @query q04_week_over_week: Weekly net sales with week-over-week change (LAG)
WITH weekly AS (
    SELECT date_trunc('week', transaction_date)::date AS week_start, SUM(sales_amount) AS net_sales
    FROM retail.sales_line GROUP BY 1
)
SELECT week_start, ROUND(net_sales, 2) AS net_sales,
       ROUND(net_sales - LAG(net_sales) OVER (ORDER BY week_start), 2) AS wow_change,
       ROUND(100 * (net_sales / NULLIF(LAG(net_sales) OVER (ORDER BY week_start), 0) - 1), 1) AS wow_pct
FROM weekly
ORDER BY week_start
LIMIT 12;

-- @query q05_return_rate_by_category: Return rate (return units / gross units) by category, top 10
SELECT ph.division_name, ph.category_name,
       SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return)::int  AS gross_units,
       (-SUM(sl.qty_sold) FILTER (WHERE sl.is_return))::int   AS return_units,
       ROUND(100 * -SUM(sl.qty_sold) FILTER (WHERE sl.is_return)
             / NULLIF(SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return), 0), 2) AS return_rate_pct
FROM retail.sales_line sl JOIN retail.v_product_hierarchy ph ON ph.product_id = sl.product_id
GROUP BY ph.division_name, ph.category_name
HAVING SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return) >= 500
ORDER BY return_rate_pct DESC
LIMIT 10;

-- @query q06_price_status_mix: Unit and revenue mix by price status (sales type) per division
SELECT ph.division_name, ps.status_name AS sales_type,
       SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return)::int AS gross_units,
       ROUND(100.0 * SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return)
             / SUM(SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return)) OVER (PARTITION BY ph.division_name), 2)
             AS unit_share_pct,
       ROUND(SUM(sl.sales_amount) / NULLIF(SUM(sl.qty_sold), 0), 2) AS avg_net_unit_price
FROM retail.sales_line sl
JOIN retail.v_product_hierarchy ph ON ph.product_id = sl.product_id
JOIN retail.price_status ps        ON ps.price_status_id = sl.price_status_id
GROUP BY ph.division_name, ps.status_name, ps.discount_rank
ORDER BY ph.division_name, ps.discount_rank;

-- @query q07_top_skus_per_category: Top 3 SKUs by gross units within each of the 5 largest categories
WITH sku AS (
    SELECT ph.category_name, ph.product_no,
           SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return) AS gross_units
    FROM retail.sales_line sl JOIN retail.v_product_hierarchy ph ON ph.product_id = sl.product_id
    GROUP BY ph.category_name, ph.product_no
), ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY category_name ORDER BY gross_units DESC, product_no) AS rn,
           SUM(gross_units) OVER (PARTITION BY category_name) AS category_units
    FROM sku
)
SELECT category_name, rn AS sku_rank, product_no, gross_units::int,
       ROUND(100 * gross_units / category_units, 2) AS share_of_category_pct
FROM ranked
WHERE rn <= 3 AND category_name IN (SELECT category_name FROM ranked GROUP BY category_name
                                    ORDER BY MAX(category_units) DESC LIMIT 5)
ORDER BY category_units DESC, rn;

-- @query q08_opening_stock_join: Link each sales line to its opening on-hand state (state covering d-1)
-- Interval containment join; the GiST exclusion index supports the range predicate.
SELECT COUNT(*)                                                      AS sales_lines,
       COUNT(open_state.qty_on_hand)                                 AS lines_with_opening_state,
       ROUND(100.0 * COUNT(open_state.qty_on_hand) / COUNT(*), 2)    AS opening_state_match_pct,
       COUNT(*) FILTER (WHERE open_state.qty_on_hand <= 0)           AS lines_sold_from_zero_or_negative_book_stock
FROM retail.sales_line sl
LEFT JOIN LATERAL (
    SELECT i.qty_on_hand
    FROM retail.inventory_state i
    WHERE i.store_id = sl.store_id AND i.product_id = sl.product_id AND i.channel_id = sl.channel_id
      AND daterange(i.valid_from, i.valid_to, '[]') @> (sl.transaction_date - 1)
) open_state ON true;

-- @query q09_current_weeks_of_cover: Current on-hand vs trailing 8-week sell-through by division (weeks of cover)
WITH last_day AS (SELECT MAX(transaction_date) AS d FROM retail.sales_line),
recent AS (
    SELECT ph.division_name, SUM(sl.qty_sold) FILTER (WHERE NOT sl.is_return) / 8.0 AS avg_weekly_units
    FROM retail.sales_line sl JOIN retail.v_product_hierarchy ph ON ph.product_id = sl.product_id, last_day
    WHERE sl.transaction_date > last_day.d - 56
    GROUP BY ph.division_name
),
on_hand AS (
    SELECT division_name, SUM(available_units) AS available_units, ROUND(SUM(retail_value), 2) AS retail_value
    FROM retail.v_current_on_hand GROUP BY division_name
)
SELECT o.division_name, o.available_units, o.retail_value, ROUND(r.avg_weekly_units, 1) AS avg_weekly_units_8w,
       ROUND(o.available_units / NULLIF(r.avg_weekly_units, 0), 1) AS weeks_of_cover
FROM on_hand o JOIN recent r USING (division_name)
ORDER BY weeks_of_cover DESC;

-- @query q10_interval_duration_profile: Inventory state duration percentiles by price status
SELECT ps.status_name AS stock_status,
       COUNT(*) AS closed_states,
       PERCENTILE_CONT(0.5)  WITHIN GROUP (ORDER BY i.valid_to - i.valid_from + 1) AS median_days,
       PERCENTILE_CONT(0.9)  WITHIN GROUP (ORDER BY i.valid_to - i.valid_from + 1) AS p90_days,
       ROUND(AVG(i.qty_on_hand), 2) AS avg_qty_on_hand
FROM retail.inventory_state i JOIN retail.price_status ps ON ps.price_status_id = i.price_status_id
WHERE i.valid_to IS NOT NULL
GROUP BY ps.status_name, ps.discount_rank
ORDER BY ps.discount_rank;

-- @query q11_negative_stock_exceptions: Stores with the most negative book-stock states (exceptions queue)
SELECT st.store_code,
       COUNT(*) FILTER (WHERE i.qty_on_hand < 0)                        AS negative_states,
       COUNT(*)                                                         AS total_states,
       ROUND(100.0 * COUNT(*) FILTER (WHERE i.qty_on_hand < 0) / COUNT(*), 2) AS negative_pct,
       DENSE_RANK() OVER (ORDER BY COUNT(*) FILTER (WHERE i.qty_on_hand < 0) DESC) AS exception_rank
FROM retail.inventory_state i JOIN retail.store st ON st.store_id = i.store_id
GROUP BY st.store_code
ORDER BY exception_rank, st.store_code
LIMIT 8;

-- @query q12_audit_lineage: Batch lineage and data-quality status recorded with the load
SELECT b.batch_id, f.source_file, f.entity, f.source_rows, f.staged_rows, b.load_count,
       (SELECT COUNT(*) FROM audit.dq_check_result d WHERE d.batch_id = b.batch_id AND d.status = 'FAIL') AS hard_failures,
       (SELECT COUNT(*) FROM audit.dq_check_result d WHERE d.batch_id = b.batch_id AND d.status = 'WARN') AS warnings
FROM audit.ingestion_batch b JOIN audit.ingestion_file f USING (batch_id)
ORDER BY f.entity;
