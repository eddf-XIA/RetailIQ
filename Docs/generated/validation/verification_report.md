# Independent verification report

Generated 2026-12-10T00:23:18+00:00 by `python -m verification.verify_all` for batch `mendeley-27x8mjm8k4-v1-a0e2ea857009` in 10.2s.

Reference values come from the raw source files through `verification/reference.py` (Python standard library only, no pipeline code). Delta tables are read with delta-rs instead of Spark; PostgreSQL is checked with independent SQL.

**Summary:** {'PASS': 58}

| Category | Check | Status | Expected | Actual | Method |
| --- | --- | --- | --- | --- | --- |
| source integrity | retail_sales_ml_apl.csv SHA-256 = pinned contract | **PASS** | da4763939baed1f46bfca7e893f9512a0294544494b1e794e5b8f2c59efbd2a1 | da4763939baed1f46bfca7e893f9512a0294544494b1e794e5b8f2c59efbd2a1 | hashlib over the landed bytes vs source_manifest.yaml |
| source integrity | retail_sales_ml_apl.csv data rows = pinned contract | **PASS** | 125751 | 125751 | csv module row count |
| source integrity | retail_inventory_ml_apl.csv SHA-256 = pinned contract | **PASS** | c765678a26c2d024e8300b8f5b4a67cb2e2bde6e24213f202914557d000ce37d | c765678a26c2d024e8300b8f5b4a67cb2e2bde6e24213f202914557d000ce37d | hashlib over the landed bytes vs source_manifest.yaml |
| source integrity | retail_inventory_ml_apl.csv data rows = pinned contract | **PASS** | 284755 | 284755 | csv module row count |
| source integrity | retail_sales_ml_apl.csv SHA-256 = Mendeley API (live) | **PASS** | da4763939baed1f46bfca7e893f9512a0294544494b1e794e5b8f2c59efbd2a1 | da4763939baed1f46bfca7e893f9512a0294544494b1e794e5b8f2c59efbd2a1 | public-api/datasets/27x8mjm8k4/files |
| source integrity | retail_inventory_ml_apl.csv SHA-256 = Mendeley API (live) | **PASS** | c765678a26c2d024e8300b8f5b4a67cb2e2bde6e24213f202914557d000ce37d | c765678a26c2d024e8300b8f5b4a67cb2e2bde6e24213f202914557d000ce37d | public-api/datasets/27x8mjm8k4/files |
| row counts | bronze.sales_raw rows = source sales rows | **PASS** | 125751 | 125751 | delta-rs row count |
| row counts | silver.sales_line rows = source sales rows | **PASS** | 125751 | 125751 | delta-rs row count |
| row counts | gold.fact_sales_line rows = source sales rows | **PASS** | 125751 | 125751 | delta-rs row count |
| row counts | bronze.inventory_raw rows = source inventory rows | **PASS** | 284755 | 284755 | delta-rs row count |
| row counts | silver.inventory_state rows = source inventory rows | **PASS** | 284755 | 284755 | delta-rs row count |
| row counts | gold.fact_inventory_daily rows = sum of interval days to data end | **PASS** | 9366984 | 9366984 | interval lengths summed with datetime arithmetic |
| schema | bronze.sales_raw columns map 1:1, in order, to the source header | **PASS** | ['transaction_date', 'sales_type', 'is_return', 'return_reason', 'supplier', 'product_n... | ['transaction_date', 'sales_type', 'is_return', 'return_reason', 'supplier', 'product_n... | normalised header + the single documented contract rename |
| schema | silver.sales_line typed columns | **PASS** | {'transaction_date': 'date32[day]', 'qty_sold': 'int32', 'sales_amount': 'decimal128(14... | {'transaction_date': 'date32[day]', 'qty_sold': 'int32', 'sales_amount': 'decimal128(14... | Arrow schema of the Delta table |
| duplicates | source exact duplicates (sales, inventory) | **PASS** | (0, 0) | (0, 0) | set of row tuples |
| duplicates | silver.sales_line business-key duplicates | **PASS** | 0 | 0 | pandas duplicated on the business key |
| duplicates | silver.inventory_state business-key duplicates | **PASS** | 0 | 0 | pandas duplicated on the business key |
| nulls | silver return_reason NULLs = empty source values | **PASS** | 125751 | 125751 | empty-string count in raw text |
| nulls | silver open intervals (valid_to NULL) = 9999-12-31 sentinels | **PASS** | 22701 | 22701 | sentinel count in raw text |
| lineage | every silver sales row traces to a distinct source row | **PASS** | 125751 | 125751 | (batch_id, source_row_number) pairs |
| aggregates | net sales (gold fact) | **PASS** | 10482110.25 | 10482110.25 | Decimal sum of raw Sales Amount |
| aggregates | net COGS (gold fact) | **PASS** | 5847751.10 | 5847751.10 | Decimal sum |
| aggregates | gross / return / net units (gold fact) | **PASS** | (124542, 7547, 116995) | (124542, 7547, 116995) | integer sums by Is Return |
| aggregates | monthly net sales, all months (gold fact) | **PASS** | {'2025-06': Decimal('706683.44'), '2025-07': Decimal('855571.55'), '2025-08': Decimal('... | {'2025-06': Decimal('706683.44'), '2025-07': Decimal('855571.55'), '2025-08': Decimal('... | Decimal sums by calendar month |
| aggregates | store x division x week gross units, every cell (gold weekly mart) | **PASS** | 4737 | 4737 | dictionary aggregation of raw lines by Monday-start week |
| aggregates | weekly mart has no non-zero cells missing from or extra to the source | **PASS** | 4737 | 4737 | key sets compared |
| joins | same-day interval matches (profiling) = bisect lookup | **PASS** | 92591 | 92591 | bisect over sorted intervals vs pandas merge_asof |
| joins | same-or-previous-day matches (profiling) = bisect lookup | **PASS** | 120752 | 120752 | bisect over sorted intervals vs pandas merge_asof |
| joins | fact -> dim_product join keeps grain and matches natural key | **PASS** | (125751, 0) | (125751, 0) | pandas merge |
| idempotency | bronze/silver row counts identical across all recorded pipeline runs | **PASS** | 7 | 7 | ops.table_versions history (one row per table per run) |
| idempotency | at least two completed lakehouse runs recorded | **PASS** | True | True | ops.pipeline_runs |
| forecast | no backtest model trained on targets after its origin | **PASS** | 0 | 0 | train_max_target_week <= origin_week for every forecast |
| forecast | target week = origin + 7 x horizon | **PASS** | 37120 | 37120 | date arithmetic |
| forecast | backtest actuals = raw weekly gross units | **PASS** | 37120 | 37120 | dictionary aggregation of raw lines |
| forecast | sampled lag and rolling features = raw weekly history up to the origin (no future data) | **PASS** | 400 | 400 | recomputed from raw weekly sums for 400 random rows |
| forecast | reported WAPE = sum|error| / sum(actual) recomputed from backtest rows | **PASS** | True | True | independent groupby over forecast_backtest |
| dashboard | Net sales KPI | **PASS** | 10482110.25 | 10482110.25 | raw Decimal sum |
| dashboard | Gross units KPI | **PASS** | 124542 | 124542 | raw integer sum |
| dashboard | Return rate KPI | **PASS** | 0.0605980312 | 0.0605980312 | return units / gross units |
| dashboard | Gross margin KPI | **PASS** | 0.4421208172 | 0.4421208172 | (sales - COGS) / sales |
| dashboard | Available units at data end | **PASS** | 37576 | 37576 | bisect lookup of the state covering the data end date, clipped at 0 |
| dashboard | Out-of-stock store-SKUs with demand in the last 4 weeks | **PASS** | 3191 | 3191 | state at data end <= 0 and raw units in last 28 days > 0 |
| dashboard | Negative book-stock store-SKUs | **PASS** | 321 | 321 | state at data end < 0 |
| dashboard | Out-of-stock store-SKUs whose SKU is idle at another store | **PASS** | 2893 | 2893 | set logic over bisect-derived end positions and raw 8-week sales |
| dashboard | Top-5 store ranking | **PASS** | ['STR-1006', 'STR-1229', 'STR-1080', 'STR-1194', 'STR-1010'] | ['STR-1006', 'STR-1229', 'STR-1080', 'STR-1194', 'STR-1010'] | sorted raw Decimal sums by store |
| dashboard | Division filter: Junior Apparel gross units | **PASS** | 18979 | 18979 | raw sum restricted to the division |
| postgres | sales_line rows | **PASS** | 125751 | 125751 | count(*) |
| postgres | inventory_state rows | **PASS** | 284755 | 284755 | count(*) |
| postgres | net sales | **PASS** | 10482110.25 | 10482110.25 | sum() |
| postgres | products / stores | **PASS** | (2326, 40) | (2326, 40) | count(*) |
| postgres | orphan foreign keys (sales->product, sales->store, inventory->product, product->segment) | **PASS** | (0, 0, 0, 0) | (0, 0, 0, 0) | LEFT JOIN ... IS NULL |
| postgres | overlapping inventory intervals | **PASS** | 0 | 0 | self-join on daterange && |
| postgres | sales_line business-key duplicates | **PASS** | 0 | 0 | count - count(DISTINCT key) |
| postgres | SQL weekly aggregation (3NF joins) = raw weekly units | **PASS** | 4737 | 4737 | GROUP BY over the normalized hierarchy |
| security | no secret or state files tracked in git | **PASS** | [] | [] | git ls-files |
| security | no credential patterns in tracked files | **PASS** | [] | [] | regex scan (AWS, GitHub, GCP keys) |
| security | raw source data not committed (retrieved from Mendeley instead) | **PASS** | [] | [] | git ls-files |
| security | compose passes the database password only as a secret file | **PASS** | True | True | parsed docker-compose.yml |
