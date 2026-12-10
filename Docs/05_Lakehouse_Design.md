# Lakehouse design (Spark 4.2 + Delta Lake 4.4, Medallion architecture)

All tables are path-based Delta tables under `RETAILIQ_LAKEHOUSE_ROOT` (`data/lakehouse` locally, `gs://...` in
GCP). The complete generated schema listing is [`generated/catalog/lakehouse_data_dictionary.md`](generated/catalog/lakehouse_data_dictionary.md).

## 1. Layers

| Layer | Table | Grain | Key | Partitioning | Write mode | Rows |
| --- | --- | --- | --- | --- | --- | ---: |
| Bronze | `sales_raw` | source line x batch, text as delivered + lineage | (`_batch_id`, `_source_row_number`) | `_batch_id` | `replaceWhere` own batch | 125,751 |
| Bronze | `inventory_raw` | source row x batch | (`_batch_id`, `_source_row_number`) | `_batch_id` | `replaceWhere` own batch | 284,755 |
| Silver | `sales_line` | typed sales line | business key (6 cols) | `transaction_month` | MERGE + content hash | 125,751 |
| Silver | `inventory_state` | typed on-hand state | (store, product_no, channel, valid_from) | none | MERGE + content hash | 284,755 |
| Silver | `product`, `store` | SKU, store | natural key | none | MERGE | 2,326 / 40 |
| Silver | `quarantine` | rejected row + failed rules | (batch, file, row) | none | `replaceWhere` own batch | 0 |
| Gold | `dim_date` | calendar day | `date_key` | none | overwrite | 369 |
| Gold | `dim_store`, `dim_product` | entity version (**SCD Type 2**) | surrogate `xxhash64(natural key, effective_from)` | none | SCD2 MERGE | 40 / 2,326 |
| Gold | `dim_price_status` | price status | `price_status_key` | none | overwrite | 5 |
| Gold | `fact_sales_line` | atomic sales line | (date_key, store_key, product_key, price_status_key, is_return) | `sales_month` | overwrite | 125,751 |
| Gold | `fact_inventory_daily` | store x SKU x day with a recorded state (**periodic snapshot**) | (date_key, store_key, product_key) | `snapshot_month` | overwrite | 9,366,984 |
| Gold | `mart_store_division_weekly` | store x division x Monday-start week (zero-filled) | (store, division, week_start) | none | overwrite | 5,568 |
| Gold | `feature_store_division_weekly` | store x division x complete origin week | (store, division, origin_week) | none | overwrite | 5,336 |
| Gold | `mart_inventory_risk_store_sku` | store x SKU as of data end | (store, product_no) | none | overwrite | 60,968 |
| Gold | `forecast_backtest`, `forecast_metrics`, `forecast_future`, `forecast_model_registry`, `mart_replenishment_store_division` | see forecasting doc | | none | overwrite | 37,120 / ... |
| Gold/ops | `ops_dq_results`, `ops/pipeline_runs`, `ops/table_versions`, `ops/reconciliation` | monitoring | | none | overwrite / append | |

## 2. Transformations

**Bronze.** CSV read with an explicit all-string schema in `FAILFAST` mode (a malformed row stops ingestion), with
no trimming or casting. File order is preserved for `_source_row_number` (row_number over
`monotonically_increasing_id`, which follows byte offsets).

**Silver.**
1. Reads only the current batch's Bronze partition, so processing is incremental.
2. Trims text and casts with ANSI-safe `try_cast` / `try_to_timestamp`: under Spark 4's ANSI mode, malformed values
   become NULL and fail a rule instead of crashing the job.
3. Applies hard rules (date parse, keys present, domains, numeric parse, integral units, return sign, transactions >= 1,
   interval order). Failing rows go to `quarantine` with the rule names.
4. Deduplicates by business key (latest batch, highest source row).
5. Standardizes and enriches: `gross_units`, `return_units`, `gross_margin`, flags (`is_zero_quantity`,
   `is_zero_value`, `is_below_cost`, `is_negative_on_hand`, `is_not_valued`, `has_residual_cost`, `has_cost_anomaly`),
   `available_units = max(qty, 0)`, the `valid_to` NULL for the sentinel, and unvalued prices as NULL.
6. MERGEs on the business key, updating only when the SHA-256 content hash changed.

**Gold.**
- `dim_date`: US federal holidays + Black Friday, Christmas Eve and New Year's Eve; planned closures; back-to-school
  (Aug 1-Sep 7) and holiday-peak (Nov 24-Dec 31) windows; `has_observed_sales`.
- SCD Type 2: new keys open a version from first observation. Changed attribute hashes close the current version
  (`effective_to = change date - 1`) and insert a new current version. Facts join the version valid on their date
  (point-in-time join). The SCD2 logic is unit-tested with a synthetic attribute change. On this source no attribute
  changes, so each SKU has one version (verified by query g09: 125,751 / 125,751 fact rows join exactly one version).
- `fact_inventory_daily`: `explode(sequence(valid_from, least(coalesce(valid_to, data_end), data_end)))`. Its row
  count equals the summed interval lengths (reconciled).
- Weekly mart: complete store x division x week grid (zero-filled for weeks without sales), end-of-week
  available units and markdown share from the snapshot fact, sell-through events (positive state followed by no
  state the next day).
- Feature table: lags 0-3, rolling mean/std/max over 4 and 8 weeks, chain-division and store totals, price-mix and
  inventory-position features, all computed with backward-looking windows. Targets `y_lead_1..4` use `lead()`.

## 3. Partitioning decisions

- `fact_inventory_daily` (9.4M rows) by `snapshot_month`: monthly trend queries and the weekly mart's end-of-week
  filters prune to the needed months (11 partitions).
- `fact_sales_line` and `silver.sales_line` by month: aligned with reporting periods. Partitions are modest (about
  11k rows) because the dataset is a stratified sample; at production volume the same scheme scales linearly.
- Bronze by `_batch_id`: makes batch replacement atomic and idempotent, and keeps every batch replayable.
- Small dimensions and marts are not partitioned, because tiny files would cost more than pruning saves.

## 4. Analytical SQL on Gold

`Scripts/sql/lakehouse/gold_analytics.sql` runs 11 Spark SQL queries over the star schema: a monthly star join with
discount share, holiday lift, `DENSE_RANK` + `FIRST_VALUE` + `QUALIFY`, a partition-pruned month-end snapshot trend,
sell-through rate with `PERCENTILE`, a running cumulative window, risk-tier value with ratio-to-total, out-of-stock by
category, the SCD2 point-in-time integrity check, forecast accuracy and replenishment actions. Executed results:
[`generated/sql/lakehouse_analytics_results.md`](generated/sql/lakehouse_analytics_results.md).

## 5. Reconciliation

`retailiq.lakehouse.reconcile` measures 40 metrics independently in PostgreSQL, Bronze, Silver, Gold, the weekly mart
and the snapshot fact, and compares them with the source-file profile (row counts, net units, net sales, COGS,
returns, open intervals, negative stock, products, stores, gross units, snapshot rows). Result: **40/40 PASS**
([report](generated/reconciliation/reconciliation.md)).
