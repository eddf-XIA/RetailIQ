# Lakehouse data dictionary (Delta Lake)

Generated from the Delta transaction logs under `E:\Academic\Academic\Uchicago\2026 Fall\31011\Final\RetailIQ\data\lakehouse`.

## bronze.sales_raw

- Grain: One row per source sales line per batch, all values as delivered text + lineage
- Rows: **125,751** · Delta version 1 · partitioned by _batch_id

| Column | Type | Nullable |
| --- | --- | --- |
| `transaction_date` | arro3.core.DataType<Utf8>
 | True |
| `sales_type` | arro3.core.DataType<Utf8>
 | True |
| `is_return` | arro3.core.DataType<Utf8>
 | True |
| `return_reason` | arro3.core.DataType<Utf8>
 | True |
| `supplier` | arro3.core.DataType<Utf8>
 | True |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `product_description` | arro3.core.DataType<Utf8>
 | True |
| `product_division` | arro3.core.DataType<Utf8>
 | True |
| `product_category` | arro3.core.DataType<Utf8>
 | True |
| `product_subcategory` | arro3.core.DataType<Utf8>
 | True |
| `product_segment` | arro3.core.DataType<Utf8>
 | True |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `sales_channel` | arro3.core.DataType<Utf8>
 | True |
| `qty_sold` | arro3.core.DataType<Utf8>
 | True |
| `sales_amount` | arro3.core.DataType<Utf8>
 | True |
| `cogs` | arro3.core.DataType<Utf8>
 | True |
| `number_of_transactions` | arro3.core.DataType<Utf8>
 | True |
| `_source_row_number` | arro3.core.DataType<Int32>
 | True |
| `_batch_id` | arro3.core.DataType<Utf8>
 | True |
| `_source_file` | arro3.core.DataType<Utf8>
 | True |
| `_source_sha256` | arro3.core.DataType<Utf8>
 | True |
| `_ingested_at` | arro3.core.DataType<Timestamp(µs, "UTC")>
 | True |

## bronze.inventory_raw

- Grain: One row per source inventory row per batch, text as delivered + lineage
- Rows: **284,755** · Delta version 1 · partitioned by _batch_id

| Column | Type | Nullable |
| --- | --- | --- |
| `start_date` | arro3.core.DataType<Utf8>
 | True |
| `end_date` | arro3.core.DataType<Utf8>
 | True |
| `stock_status` | arro3.core.DataType<Utf8>
 | True |
| `supplier` | arro3.core.DataType<Utf8>
 | True |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `product_description` | arro3.core.DataType<Utf8>
 | True |
| `product_division` | arro3.core.DataType<Utf8>
 | True |
| `product_category` | arro3.core.DataType<Utf8>
 | True |
| `product_subcategory` | arro3.core.DataType<Utf8>
 | True |
| `product_segment` | arro3.core.DataType<Utf8>
 | True |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `store_type` | arro3.core.DataType<Utf8>
 | True |
| `sales_channel` | arro3.core.DataType<Utf8>
 | True |
| `qty_on_hand` | arro3.core.DataType<Utf8>
 | True |
| `stocks_selling_amount` | arro3.core.DataType<Utf8>
 | True |
| `cost_of_stocks` | arro3.core.DataType<Utf8>
 | True |
| `stock_unit_selling_price` | arro3.core.DataType<Utf8>
 | True |
| `stock_unit_cost_price` | arro3.core.DataType<Utf8>
 | True |
| `_source_row_number` | arro3.core.DataType<Int32>
 | True |
| `_batch_id` | arro3.core.DataType<Utf8>
 | True |
| `_source_file` | arro3.core.DataType<Utf8>
 | True |
| `_source_sha256` | arro3.core.DataType<Utf8>
 | True |
| `_ingested_at` | arro3.core.DataType<Timestamp(µs, "UTC")>
 | True |

## silver.sales_line

- Grain: One typed sales line; key (transaction_date, store, product_no, sales_channel, sales_type, is_return)
- Rows: **125,751** · Delta version 1 · partitioned by transaction_month

| Column | Type | Nullable |
| --- | --- | --- |
| `transaction_date` | arro3.core.DataType<Date32>
 | True |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `sales_channel` | arro3.core.DataType<Utf8>
 | True |
| `sales_type` | arro3.core.DataType<Utf8>
 | True |
| `is_return` | arro3.core.DataType<Boolean>
 | True |
| `return_reason` | arro3.core.DataType<Utf8>
 | True |
| `supplier` | arro3.core.DataType<Utf8>
 | True |
| `product_description` | arro3.core.DataType<Utf8>
 | True |
| `product_division` | arro3.core.DataType<Utf8>
 | True |
| `product_category` | arro3.core.DataType<Utf8>
 | True |
| `product_subcategory` | arro3.core.DataType<Utf8>
 | True |
| `product_segment` | arro3.core.DataType<Utf8>
 | True |
| `qty_sold` | arro3.core.DataType<Int32>
 | True |
| `gross_units` | arro3.core.DataType<Int32>
 | True |
| `return_units` | arro3.core.DataType<Int32>
 | True |
| `sales_amount` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `cogs` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `gross_margin` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `transaction_count` | arro3.core.DataType<Int32>
 | True |
| `is_discounted` | arro3.core.DataType<Boolean>
 | True |
| `is_zero_quantity` | arro3.core.DataType<Boolean>
 | True |
| `is_zero_value` | arro3.core.DataType<Boolean>
 | True |
| `is_below_cost` | arro3.core.DataType<Boolean>
 | True |
| `transaction_month` | arro3.core.DataType<Utf8>
 | True |
| `_batch_id` | arro3.core.DataType<Utf8>
 | True |
| `_source_file` | arro3.core.DataType<Utf8>
 | True |
| `_source_row_number` | arro3.core.DataType<Int32>
 | True |
| `_ingested_at` | arro3.core.DataType<Timestamp(µs, "UTC")>
 | True |
| `_record_hash` | arro3.core.DataType<Utf8>
 | True |

## silver.inventory_state

- Grain: One typed on-hand state; key (store, product_no, sales_channel, valid_from)
- Rows: **284,755** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `sales_channel` | arro3.core.DataType<Utf8>
 | True |
| `valid_from` | arro3.core.DataType<Date32>
 | True |
| `valid_to` | arro3.core.DataType<Date32>
 | True |
| `is_open_interval` | arro3.core.DataType<Boolean>
 | True |
| `stock_status` | arro3.core.DataType<Utf8>
 | True |
| `is_discounted_status` | arro3.core.DataType<Boolean>
 | True |
| `store_type` | arro3.core.DataType<Utf8>
 | True |
| `supplier` | arro3.core.DataType<Utf8>
 | True |
| `product_description` | arro3.core.DataType<Utf8>
 | True |
| `product_division` | arro3.core.DataType<Utf8>
 | True |
| `product_category` | arro3.core.DataType<Utf8>
 | True |
| `product_subcategory` | arro3.core.DataType<Utf8>
 | True |
| `product_segment` | arro3.core.DataType<Utf8>
 | True |
| `qty_on_hand` | arro3.core.DataType<Int32>
 | True |
| `available_units` | arro3.core.DataType<Int32>
 | True |
| `is_negative_on_hand` | arro3.core.DataType<Boolean>
 | True |
| `stocks_selling_amount` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `cost_of_stocks` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `unit_selling_price` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `unit_cost_price` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `src_unit_selling_price` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `src_unit_cost_price` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `is_not_valued` | arro3.core.DataType<Boolean>
 | True |
| `has_residual_cost` | arro3.core.DataType<Boolean>
 | True |
| `has_cost_anomaly` | arro3.core.DataType<Boolean>
 | True |
| `_batch_id` | arro3.core.DataType<Utf8>
 | True |
| `_source_file` | arro3.core.DataType<Utf8>
 | True |
| `_source_row_number` | arro3.core.DataType<Int32>
 | True |
| `_ingested_at` | arro3.core.DataType<Timestamp(µs, "UTC")>
 | True |
| `_record_hash` | arro3.core.DataType<Utf8>
 | True |

## silver.product

- Grain: One row per SKU (product_no) with parsed hierarchy codes
- Rows: **2,326** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `product_description` | arro3.core.DataType<Utf8>
 | True |
| `style_reference_code` | arro3.core.DataType<Utf8>
 | True |
| `segment_code` | arro3.core.DataType<Utf8>
 | True |
| `segment_label` | arro3.core.DataType<Utf8>
 | True |
| `product_subcategory` | arro3.core.DataType<Utf8>
 | True |
| `product_category` | arro3.core.DataType<Utf8>
 | True |
| `product_division` | arro3.core.DataType<Utf8>
 | True |
| `supplier` | arro3.core.DataType<Utf8>
 | True |
| `first_observed_date` | arro3.core.DataType<Date32>
 | True |
| `_batch_id` | arro3.core.DataType<Utf8>
 | True |
| `_record_hash` | arro3.core.DataType<Utf8>
 | True |

## silver.store

- Grain: One row per store
- Rows: **40** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `_batch_id` | arro3.core.DataType<Utf8>
 | True |
| `store_format` | arro3.core.DataType<Utf8>
 | True |
| `first_sale_date` | arro3.core.DataType<Date32>
 | True |
| `last_sale_date` | arro3.core.DataType<Date32>
 | True |
| `sales_channel` | arro3.core.DataType<Utf8>
 | True |
| `_record_hash` | arro3.core.DataType<Utf8>
 | True |

## silver.quarantine

- Grain: One row per source row that failed a hard rule (with failed_rules)
- Rows: **0** · Delta version 0 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `entity` | arro3.core.DataType<Utf8>
 | True |
| `_batch_id` | arro3.core.DataType<Utf8>
 | True |
| `_source_file` | arro3.core.DataType<Utf8>
 | True |
| `_source_row_number` | arro3.core.DataType<Int32>
 | True |
| `failed_rules` | arro3.core.DataType<Utf8>
 | True |
| `record_json` | arro3.core.DataType<Utf8>
 | True |

## gold.dim_date

- Grain: One row per calendar day (data coverage + forecast horizon)
- Rows: **369** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `date_key` | arro3.core.DataType<Int32>
 | True |
| `calendar_date` | arro3.core.DataType<Date32>
 | True |
| `day_of_week` | arro3.core.DataType<Int32>
 | True |
| `day_name` | arro3.core.DataType<Utf8>
 | True |
| `is_weekend` | arro3.core.DataType<Boolean>
 | True |
| `week_start` | arro3.core.DataType<Date32>
 | True |
| `iso_year` | arro3.core.DataType<Int32>
 | True |
| `iso_week` | arro3.core.DataType<Int32>
 | True |
| `month` | arro3.core.DataType<Int32>
 | True |
| `month_name` | arro3.core.DataType<Utf8>
 | True |
| `quarter` | arro3.core.DataType<Int32>
 | True |
| `year` | arro3.core.DataType<Int32>
 | True |
| `year_month` | arro3.core.DataType<Utf8>
 | True |
| `holiday_name` | arro3.core.DataType<Utf8>
 | True |
| `is_holiday_or_event` | arro3.core.DataType<Boolean>
 | True |
| `is_planned_closure` | arro3.core.DataType<Boolean>
 | True |
| `is_back_to_school` | arro3.core.DataType<Boolean>
 | True |
| `is_holiday_peak` | arro3.core.DataType<Boolean>
 | True |
| `has_observed_sales` | arro3.core.DataType<Boolean>
 | True |
| `is_in_data_coverage` | arro3.core.DataType<Boolean>
 | True |

## gold.dim_store

- Grain: One row per store version (SCD Type 2)
- Rows: **40** · Delta version 0 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `store_key` | arro3.core.DataType<Int64>
 | True |
| `store_code` | arro3.core.DataType<Utf8>
 | True |
| `store_format` | arro3.core.DataType<Utf8>
 | True |
| `sales_channel` | arro3.core.DataType<Utf8>
 | True |
| `first_sale_date` | arro3.core.DataType<Date32>
 | True |
| `last_sale_date` | arro3.core.DataType<Date32>
 | True |
| `effective_from` | arro3.core.DataType<Date32>
 | True |
| `effective_to` | arro3.core.DataType<Date32>
 | True |
| `is_current` | arro3.core.DataType<Boolean>
 | True |
| `attr_hash` | arro3.core.DataType<Utf8>
 | True |

## gold.dim_product

- Grain: One row per SKU version (SCD Type 2)
- Rows: **2,326** · Delta version 0 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `product_key` | arro3.core.DataType<Int64>
 | True |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `product_description` | arro3.core.DataType<Utf8>
 | True |
| `style_reference_code` | arro3.core.DataType<Utf8>
 | True |
| `segment_code` | arro3.core.DataType<Utf8>
 | True |
| `segment_label` | arro3.core.DataType<Utf8>
 | True |
| `product_subcategory` | arro3.core.DataType<Utf8>
 | True |
| `product_category` | arro3.core.DataType<Utf8>
 | True |
| `product_division` | arro3.core.DataType<Utf8>
 | True |
| `supplier` | arro3.core.DataType<Utf8>
 | True |
| `effective_from` | arro3.core.DataType<Date32>
 | True |
| `effective_to` | arro3.core.DataType<Date32>
 | True |
| `is_current` | arro3.core.DataType<Boolean>
 | True |
| `attr_hash` | arro3.core.DataType<Utf8>
 | True |

## gold.dim_price_status

- Grain: One row per price status
- Rows: **5** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `price_status_key` | arro3.core.DataType<Int32>
 | True |
| `price_status` | arro3.core.DataType<Utf8>
 | True |
| `is_discounted` | arro3.core.DataType<Boolean>
 | True |
| `discount_rank` | arro3.core.DataType<Int32>
 | True |

## gold.fact_sales_line

- Grain: One row per source sales line (atomic transaction fact)
- Rows: **125,751** · Delta version 1 · partitioned by sales_month

| Column | Type | Nullable |
| --- | --- | --- |
| `date_key` | arro3.core.DataType<Int32>
 | True |
| `transaction_date` | arro3.core.DataType<Date32>
 | True |
| `store_key` | arro3.core.DataType<Int64>
 | True |
| `product_key` | arro3.core.DataType<Int64>
 | True |
| `price_status_key` | arro3.core.DataType<Int32>
 | True |
| `is_return` | arro3.core.DataType<Boolean>
 | True |
| `net_units` | arro3.core.DataType<Int32>
 | True |
| `gross_units` | arro3.core.DataType<Int32>
 | True |
| `return_units` | arro3.core.DataType<Int32>
 | True |
| `sales_amount` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `cogs` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `gross_margin` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `transaction_count` | arro3.core.DataType<Int32>
 | True |
| `is_discounted` | arro3.core.DataType<Boolean>
 | True |
| `is_zero_quantity` | arro3.core.DataType<Boolean>
 | True |
| `is_zero_value` | arro3.core.DataType<Boolean>
 | True |
| `is_below_cost` | arro3.core.DataType<Boolean>
 | True |
| `store_code` | arro3.core.DataType<Utf8>
 | True |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `sales_type` | arro3.core.DataType<Utf8>
 | True |
| `sales_month` | arro3.core.DataType<Utf8>
 | True |
| `_batch_id` | arro3.core.DataType<Utf8>
 | True |

## gold.fact_inventory_daily

- Grain: One row per store x SKU x day with a recorded on-hand state (periodic snapshot)
- Rows: **9,366,984** · Delta version 1 · partitioned by snapshot_month

| Column | Type | Nullable |
| --- | --- | --- |
| `date_key` | arro3.core.DataType<Int32>
 | True |
| `snapshot_date` | arro3.core.DataType<Date32>
 | True |
| `store_key` | arro3.core.DataType<Int64>
 | True |
| `product_key` | arro3.core.DataType<Int64>
 | True |
| `price_status_key` | arro3.core.DataType<Int32>
 | True |
| `on_hand_units` | arro3.core.DataType<Int32>
 | True |
| `available_units` | arro3.core.DataType<Int32>
 | True |
| `is_negative_on_hand` | arro3.core.DataType<Boolean>
 | True |
| `available_retail_value` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `store_code` | arro3.core.DataType<Utf8>
 | True |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `product_division` | arro3.core.DataType<Utf8>
 | True |
| `is_discounted_status` | arro3.core.DataType<Boolean>
 | True |
| `snapshot_month` | arro3.core.DataType<Utf8>
 | True |

## gold.mart_store_division_weekly

- Grain: One row per store x division x Monday-start week (zero-filled grid)
- Rows: **5,568** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `division` | arro3.core.DataType<Utf8>
 | True |
| `week_start` | arro3.core.DataType<Date32>
 | True |
| `days_in_data` | arro3.core.DataType<Int64>
 | True |
| `trading_days` | arro3.core.DataType<Int64>
 | True |
| `gross_units` | arro3.core.DataType<Int64>
 | True |
| `return_units` | arro3.core.DataType<Int64>
 | True |
| `net_units` | arro3.core.DataType<Int64>
 | True |
| `net_sales` | arro3.core.DataType<Decimal128(16, 4)>
 | True |
| `net_cogs` | arro3.core.DataType<Decimal128(16, 4)>
 | True |
| `discounted_units` | arro3.core.DataType<Int64>
 | True |
| `gross_sales` | arro3.core.DataType<Decimal128(16, 4)>
 | True |
| `skus_sold` | arro3.core.DataType<Int64>
 | True |
| `eow_available_units` | arro3.core.DataType<Int64>
 | True |
| `eow_discounted_units` | arro3.core.DataType<Int64>
 | True |
| `eow_available_retail_value` | arro3.core.DataType<Decimal128(16, 4)>
 | True |
| `eow_skus_in_stock` | arro3.core.DataType<Int64>
 | True |
| `eow_negative_states` | arro3.core.DataType<Int64>
 | True |
| `sellout_events` | arro3.core.DataType<Int64>
 | True |
| `is_complete_week` | arro3.core.DataType<Boolean>
 | True |
| `discounted_unit_share` | arro3.core.DataType<Float64>
 | True |
| `avg_gross_unit_price` | arro3.core.DataType<Float64>
 | True |
| `eow_discounted_share` | arro3.core.DataType<Float64>
 | True |

## gold.feature_store_division_weekly

- Grain: One row per store x division x complete origin week (features + targets y_lead_1..4)
- Rows: **5,336** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `origin_week` | arro3.core.DataType<Date32>
 | True |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `division` | arro3.core.DataType<Utf8>
 | True |
| `weeks_of_history` | arro3.core.DataType<Int32>
 | True |
| `avg_unit_price_lag_0` | arro3.core.DataType<Float64>
 | True |
| `chain_division_roll_mean_4` | arro3.core.DataType<Float64>
 | True |
| `chain_division_units_lag_0` | arro3.core.DataType<Float64>
 | True |
| `discounted_share_lag_0` | arro3.core.DataType<Float64>
 | True |
| `eow_available_units_lag_0` | arro3.core.DataType<Float64>
 | True |
| `eow_discounted_share_lag_0` | arro3.core.DataType<Float64>
 | True |
| `eow_skus_in_stock_lag_0` | arro3.core.DataType<Float64>
 | True |
| `returns_lag_0` | arro3.core.DataType<Float64>
 | True |
| `sellout_events_lag_0` | arro3.core.DataType<Float64>
 | True |
| `store_total_units_lag_0` | arro3.core.DataType<Float64>
 | True |
| `units_lag_0` | arro3.core.DataType<Float64>
 | True |
| `units_lag_1` | arro3.core.DataType<Float64>
 | True |
| `units_lag_2` | arro3.core.DataType<Float64>
 | True |
| `units_lag_3` | arro3.core.DataType<Float64>
 | True |
| `units_roll_max_8` | arro3.core.DataType<Float64>
 | True |
| `units_roll_mean_4` | arro3.core.DataType<Float64>
 | True |
| `units_roll_mean_8` | arro3.core.DataType<Float64>
 | True |
| `units_roll_std_8` | arro3.core.DataType<Float64>
 | True |
| `y_lead_1` | arro3.core.DataType<Float64>
 | True |
| `y_lead_2` | arro3.core.DataType<Float64>
 | True |
| `y_lead_3` | arro3.core.DataType<Float64>
 | True |
| `y_lead_4` | arro3.core.DataType<Float64>
 | True |

## gold.mart_inventory_risk_store_sku

- Grain: One row per store x SKU as of the data end date
- Rows: **60,968** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `product_no` | arro3.core.DataType<Utf8>
 | True |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `last_state_date` | arro3.core.DataType<Date32>
 | True |
| `qty_on_hand` | arro3.core.DataType<Int32>
 | True |
| `available_units` | arro3.core.DataType<Int32>
 | True |
| `stock_status` | arro3.core.DataType<Utf8>
 | True |
| `unit_selling_price` | arro3.core.DataType<Decimal128(14, 4)>
 | True |
| `state_since` | arro3.core.DataType<Date32>
 | True |
| `units_last_4w` | arro3.core.DataType<Int64>
 | True |
| `units_last_8w` | arro3.core.DataType<Int64>
 | True |
| `last_sale_date` | arro3.core.DataType<Date32>
 | True |
| `division` | arro3.core.DataType<Utf8>
 | True |
| `category` | arro3.core.DataType<Utf8>
 | True |
| `on_hand_source` | arro3.core.DataType<Utf8>
 | True |
| `weekly_rate_8w` | arro3.core.DataType<Float64>
 | True |
| `weeks_of_cover` | arro3.core.DataType<Float64>
 | True |
| `days_since_last_sale` | arro3.core.DataType<Int32>
 | True |
| `available_retail_value` | arro3.core.DataType<Decimal128(14, 2)>
 | True |
| `risk_tier` | arro3.core.DataType<Utf8>
 | True |
| `as_of_date` | arro3.core.DataType<Date32>
 | True |

## gold.forecast_backtest

- Grain: One row per window x origin x target week x horizon x series x model
- Rows: **37,120** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `origin_week` | arro3.core.DataType<Date32>
 | True |
| `target_week` | arro3.core.DataType<Date32>
 | True |
| `horizon` | arro3.core.DataType<Int64>
 | True |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `division` | arro3.core.DataType<Utf8>
 | True |
| `actual` | arro3.core.DataType<Float64>
 | True |
| `model` | arro3.core.DataType<Utf8>
 | True |
| `forecast` | arro3.core.DataType<Float64>
 | True |
| `window` | arro3.core.DataType<Utf8>
 | True |
| `train_rows` | arro3.core.DataType<Int64>
 | True |
| `train_max_target_week` | arro3.core.DataType<Date32>
 | True |

## gold.forecast_metrics

- Grain: One row per window x model x breakdown level x segment
- Rows: **510** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `window` | arro3.core.DataType<Utf8>
 | True |
| `model` | arro3.core.DataType<Utf8>
 | True |
| `n` | arro3.core.DataType<Int64>
 | True |
| `actual_units` | arro3.core.DataType<Float64>
 | True |
| `forecast_units` | arro3.core.DataType<Float64>
 | True |
| `mae` | arro3.core.DataType<Float64>
 | True |
| `rmse` | arro3.core.DataType<Float64>
 | True |
| `wape` | arro3.core.DataType<Float64>
 | True |
| `bias` | arro3.core.DataType<Float64>
 | True |
| `level` | arro3.core.DataType<Utf8>
 | True |
| `segment` | arro3.core.DataType<Utf8>
 | True |
| `is_champion` | arro3.core.DataType<Boolean>
 | True |

## gold.forecast_future

- Grain: One row per series x forward target week (champion model)
- Rows: **464** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `origin_week` | arro3.core.DataType<Date32>
 | True |
| `target_week` | arro3.core.DataType<Date32>
 | True |
| `horizon` | arro3.core.DataType<Int64>
 | True |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `division` | arro3.core.DataType<Utf8>
 | True |
| `model` | arro3.core.DataType<Utf8>
 | True |
| `forecast` | arro3.core.DataType<Float64>
 | True |
| `lo80` | arro3.core.DataType<Float64>
 | True |
| `hi80` | arro3.core.DataType<Float64>
 | True |
| `partial_actual_units` | arro3.core.DataType<Float64>
 | True |
| `partial_actual_days` | arro3.core.DataType<Float64>
 | True |

## gold.forecast_model_registry

- Grain: One row per evaluated model
- Rows: **5** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `model` | arro3.core.DataType<Utf8>
 | True |
| `kind` | arro3.core.DataType<Utf8>
 | True |
| `description` | arro3.core.DataType<Utf8>
 | True |
| `features` | arro3.core.DataType<Utf8>
 | True |
| `params` | arro3.core.DataType<Utf8>
 | True |
| `is_champion` | arro3.core.DataType<Boolean>
 | True |
| `selection_rule` | arro3.core.DataType<Utf8>
 | True |
| `validation_window` | arro3.core.DataType<Utf8>
 | True |
| `test_window` | arro3.core.DataType<Utf8>
 | True |
| `random_seed` | arro3.core.DataType<Int64>
 | True |
| `forecast_origin` | arro3.core.DataType<Utf8>
 | True |

## gold.mart_replenishment_store_division

- Grain: One row per store x division as of the data end date
- Rows: **116** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `store` | arro3.core.DataType<Utf8>
 | True |
| `division` | arro3.core.DataType<Utf8>
 | True |
| `eow_available_units` | arro3.core.DataType<Int64>
 | True |
| `eow_available_retail_value` | arro3.core.DataType<Float64>
 | True |
| `eow_skus_in_stock` | arro3.core.DataType<Int64>
 | True |
| `forecast_units_next_4w` | arro3.core.DataType<Float64>
 | True |
| `forecast_weekly_units` | arro3.core.DataType<Float64>
 | True |
| `forecast_lo80_next_4w` | arro3.core.DataType<Float64>
 | True |
| `forecast_hi80_next_4w` | arro3.core.DataType<Float64>
 | True |
| `actual_weekly_units_8w` | arro3.core.DataType<Float64>
 | True |
| `weeks_of_cover_forecast` | arro3.core.DataType<Float64>
 | True |
| `units_short_vs_4w_forecast` | arro3.core.DataType<Float64>
 | True |
| `planning_action` | arro3.core.DataType<Utf8>
 | True |
| `as_of_date` | arro3.core.DataType<Date32>
 | True |

## gold.ops_dq_results

- Grain: One row per data-quality check of the batch
- Rows: **36** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `batch_id` | arro3.core.DataType<Utf8>
 | True |
| `check_id` | arro3.core.DataType<Utf8>
 | True |
| `entity` | arro3.core.DataType<Utf8>
 | True |
| `dimension` | arro3.core.DataType<Utf8>
 | True |
| `rule` | arro3.core.DataType<Utf8>
 | True |
| `severity` | arro3.core.DataType<Utf8>
 | True |
| `status` | arro3.core.DataType<Utf8>
 | True |
| `failed_rows` | arro3.core.DataType<Int64>
 | True |
| `total_rows` | arro3.core.DataType<Int64>
 | True |
| `failed_pct` | arro3.core.DataType<Float64>
 | True |
| `handling` | arro3.core.DataType<Utf8>
 | True |

## ops.pipeline_runs

- Grain: One row per pipeline run
- Rows: **2** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `run_id` | arro3.core.DataType<Utf8>
 | True |
| `steps` | arro3.core.DataType<Utf8>
 | True |
| `status` | arro3.core.DataType<Utf8>
 | True |
| `recorded_at` | arro3.core.DataType<Timestamp(µs, "UTC")>
 | True |

## ops.table_versions

- Grain: One row per Delta table per pipeline run
- Rows: **42** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `run_id` | arro3.core.DataType<Utf8>
 | True |
| `layer` | arro3.core.DataType<Utf8>
 | True |
| `table_name` | arro3.core.DataType<Utf8>
 | True |
| `delta_version` | arro3.core.DataType<Int64>
 | True |
| `last_operation` | arro3.core.DataType<Utf8>
 | True |
| `last_commit_ts` | arro3.core.DataType<Timestamp(µs, "UTC")>
 | True |
| `row_count` | arro3.core.DataType<Int64>
 | True |

## ops.reconciliation

- Grain: One row per layer x reconciled metric
- Rows: **40** · Delta version 1 · partitioned by none

| Column | Type | Nullable |
| --- | --- | --- |
| `batch_id` | arro3.core.DataType<Utf8>
 | True |
| `layer` | arro3.core.DataType<Utf8>
 | True |
| `metric` | arro3.core.DataType<Utf8>
 | True |
| `value` | arro3.core.DataType<Float64>
 | True |
| `expected` | arro3.core.DataType<Float64>
 | True |
| `difference` | arro3.core.DataType<Float64>
 | True |
| `status` | arro3.core.DataType<Utf8>
 | True |
| `checked_at` | arro3.core.DataType<Timestamp(µs, "UTC")>
 | True |
