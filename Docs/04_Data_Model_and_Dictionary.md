# Relational data model (PostgreSQL OLTP) and data dictionaries

## 1. Entity-relationship diagram

Generated from the live PostgreSQL catalog by `Scripts/tools/generate_catalog_docs.py`, so it shows the implemented
database (crow's foot notation; PK, FK and single-column UK marked). Source: [`generated/catalog/oltp_erd.mmd`](generated/catalog/oltp_erd.mmd).

![RetailIQ OLTP ERD](generated/catalog/oltp_erd.png)

The two transactional tables also reference `audit.ingestion_batch(batch_id)` (lineage). The diagram omits that
relationship to keep the business model readable; the data dictionary lists it.

## 2. Normalization (3NF)

Profiling verified these functional dependencies on the full data (checks XRF-01..03, 0 violations):

```
product_no   -> product_description, segment_code, supplier
segment_code -> segment_label, subcategory
subcategory  -> category -> division
store        -> store_type (format)
```

| Normal form | How the schema satisfies it |
| --- | --- |
| 1NF | Atomic columns. The segment text `SEG-500351 Scholar Footwear ...` is split into `segment_code` (key) and `segment_label` |
| 2NF | Every table has a single-column surrogate PK; natural keys are UNIQUE; no attribute depends on part of a composite key |
| 3NF | Hierarchy attributes live in `division`, `category`, `subcategory` and `segment`, not on `product`. Supplier and store format are separate entities. Derived values are not stored independently: `retail_value` is a `GENERATED ALWAYS AS (qty_on_hand * unit_selling_price) STORED` column |

Deliberate exceptions: `cost_value` is stored because the source cost is **not** derivable (7,542 zero-quantity
states carry residual book cost). The style reference code is computed in the view `v_product_hierarchy` rather than
stored.

## 3. Table grains and keys

| Table | Grain | PK | Business key (UNIQUE) | Rows |
| --- | --- | --- | --- | ---: |
| `retail.sales_line` | source sales line | `sales_line_id` | (transaction_date, store_id, product_id, channel_id, price_status_id, is_return) | 125,751 |
| `retail.inventory_state` | on-hand state per store x product x channel x validity interval | `inventory_state_id` | (store_id, product_id, channel_id, valid_from) + `EXCLUDE` no overlapping `daterange` | 284,755 |
| `retail.product` | SKU | `product_id` | `product_no` | 2,326 |
| `retail.segment` / `subcategory` / `category` / `division` | hierarchy level | surrogate | code or name | 600 / 51 / 27 / 3 |
| `retail.store` / `store_format` / `sales_channel` / `supplier` | reference entity | surrogate | code or name | 40 / 1 / 1 / 30 |
| `retail.price_status` | price status (shared by sales and inventory) | `price_status_id` | `status_name` | 5 |
| `audit.ingestion_batch` / `ingestion_file` / `dq_check_result` | batch / landed file / DQ check per batch | `batch_id` / (batch_id, source_file) / (batch_id, check_id) | | |

Integrity constraints beyond keys: return sign rule `CHECK ((is_return AND qty_sold < 0) OR (NOT is_return AND qty_sold >= 0))`,
return reason only on returns, `transaction_count >= 1`, `valid_to >= valid_from`, code formats via regex `CHECK`s
(`^PROD-[0-9]{6}$`, `^STR-[0-9]{4}$`, `^SEG-[0-9]{6}$`, `^Vendor [0-9]{4}$`), and non-negative selling prices. The
integration tests prove that the exclusion, check and FK constraints reject bad rows.

## 4. SQL artifacts

| File | Content |
| --- | --- |
| `Scripts/sql/postgres/01_schemas_and_extensions.sql` | schemas, `btree_gist` |
| `Scripts/sql/postgres/02_ddl_audit_staging.sql` | lineage, DQ results, raw text staging |
| `Scripts/sql/postgres/03_ddl_retail_oltp.sql` | 3NF tables, constraints, indexes, comments |
| `Scripts/sql/postgres/04_dml_reference_data.sql` | price status reference data (upsert) |
| `Scripts/sql/postgres/05_views.sql` | `v_product_hierarchy`, `v_sales_enriched`, `v_current_on_hand` |
| `Scripts/sql/postgres/10_load_from_staging.sql` | 13 set-based, idempotent load steps |
| `Scripts/sql/postgres/20_analytics_examples.sql` | 12 analytical queries: ROLLUP, RANK, running share, 7-day moving average, LAG week-over-week, FILTER, ROW_NUMBER top-N, LATERAL interval join with `daterange @>`, PERCENTILE_CONT, DENSE_RANK |

Executed results with timings and an EXPLAIN plan: [`generated/sql/postgres_analytics_results.md`](generated/sql/postgres_analytics_results.md).

## 5. Data dictionaries (generated)

- [Source data dictionary](generated/catalog/source_data_dictionary.md): 35 source fields, meanings, types, null %, distinct counts
- [OLTP data dictionary](generated/catalog/oltp_data_dictionary.md): every PostgreSQL table, column, constraint, index and row count
- [Lakehouse data dictionary](generated/catalog/lakehouse_data_dictionary.md): every Delta table's grain, partitioning, version, rows and schema
