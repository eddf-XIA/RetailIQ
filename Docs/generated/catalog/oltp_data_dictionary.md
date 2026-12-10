# OLTP data dictionary (PostgreSQL)

Generated from the live catalog of `retailiq` (PostgreSQL 17.12 on x86_64-windows).
PK = primary key, FK = foreign key, UK = single-column unique key.

## retail.category

Rows: **27**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `category_id` | smallint | NO | PK |  |  |  |
| `division_id` | smallint | NO | FK | division.division_id |  |  |
| `category_name` | text | NO | UK |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| category_category_name_key | UNIQUE | UNIQUE (category_name) |

Indexes:

| Index | Definition |
| --- | --- |
| category_category_name_key | btree (category_name) |
| category_pkey | btree (category_id) |
| ix_category_division | btree (division_id) |

## retail.division

Rows: **3**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `division_id` | smallint | NO | PK |  |  |  |
| `division_name` | text | NO | UK |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| division_division_name_key | UNIQUE | UNIQUE (division_name) |

Indexes:

| Index | Definition |
| --- | --- |
| division_division_name_key | btree (division_name) |
| division_pkey | btree (division_id) |

## retail.inventory_state

Rows: **284,755** · Grain: one end-of-day on-hand state per store x product x channel x validity interval; valid_to NULL = current

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `inventory_state_id` | bigint | NO | PK |  |  |  |
| `store_id` | smallint | NO | FK | store.store_id |  |  |
| `product_id` | integer | NO | FK | product.product_id |  |  |
| `channel_id` | smallint | NO | FK | sales_channel.channel_id |  |  |
| `price_status_id` | smallint | NO | FK | price_status.price_status_id |  |  |
| `valid_from` | date | NO |  |  |  |  |
| `valid_to` | date | YES |  |  |  |  |
| `qty_on_hand` | integer | NO |  |  |  | Book on-hand units; negative values are recorded as-is (profiling check INV-06) |
| `unit_selling_price` | numeric | NO |  |  |  |  |
| `unit_cost_price` | numeric | NO |  |  |  |  |
| `retail_value` | numeric | YES |  |  | GENERATED ((qty_on_hand)::numeric * unit_selling_price) |  |
| `cost_value` | numeric | NO |  |  |  |  |
| `batch_id` | text | NO | FK | ingestion_batch.batch_id |  |  |
| `source_row_number` | bigint | NO |  |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| ck_inventory_state_interval | CHECK | CHECK (((valid_to IS NULL) OR (valid_to >= valid_from))) |
| ex_inventory_state_no_overlap | EXCLUDE | EXCLUDE USING gist (store_id WITH =, product_id WITH =, channel_id WITH =, daterange(valid_from, valid_to, '[]'::text) WITH &&) |
| inventory_state_unit_selling_price_check | CHECK | CHECK ((unit_selling_price >= (0)::numeric)) |
| uq_inventory_state_business_key | UNIQUE | UNIQUE (store_id, product_id, channel_id, valid_from) |

Indexes:

| Index | Definition |
| --- | --- |
| ex_inventory_state_no_overlap | gist (store_id, product_id, channel_id, daterange(valid_from, valid_to, '[]'::text)) |
| inventory_state_pkey | btree (inventory_state_id) |
| ix_inventory_state_batch | btree (batch_id) |
| ix_inventory_state_current | btree (store_id, product_id) WHERE (valid_to IS NULL) |
| ix_inventory_state_product | btree (product_id) |
| uq_inventory_state_business_key | btree (store_id, product_id, channel_id, valid_from) |

## retail.price_status

Rows: **5**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `price_status_id` | smallint | NO | PK |  |  |  |
| `status_name` | text | NO | UK |  |  |  |
| `is_discounted` | boolean | NO |  |  |  |  |
| `discount_rank` | smallint | NO | UK |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| price_status_discount_rank_check | CHECK | CHECK (((discount_rank >= 0) AND (discount_rank <= 9))) |
| price_status_discount_rank_key | UNIQUE | UNIQUE (discount_rank) |
| price_status_status_name_key | UNIQUE | UNIQUE (status_name) |

Indexes:

| Index | Definition |
| --- | --- |
| price_status_discount_rank_key | btree (discount_rank) |
| price_status_pkey | btree (price_status_id) |
| price_status_status_name_key | btree (status_name) |

## retail.product

Rows: **2,326**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `product_id` | integer | NO | PK |  |  |  |
| `product_no` | text | NO | UK |  |  |  |
| `product_description` | text | NO |  |  |  |  |
| `segment_id` | integer | NO | FK | segment.segment_id |  |  |
| `supplier_id` | smallint | NO | FK | supplier.supplier_id |  |  |
| `updated_at` | timestamp with time zone | NO |  |  | now() |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| product_product_no_check | CHECK | CHECK ((product_no ~ '^PROD-[0-9]{6}$'::text)) |
| product_product_no_key | UNIQUE | UNIQUE (product_no) |

Indexes:

| Index | Definition |
| --- | --- |
| ix_product_segment | btree (segment_id) |
| ix_product_supplier | btree (supplier_id) |
| product_pkey | btree (product_id) |
| product_product_no_key | btree (product_no) |

## retail.sales_channel

Rows: **1**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `channel_id` | smallint | NO | PK |  |  |  |
| `channel_name` | text | NO | UK |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| sales_channel_channel_name_key | UNIQUE | UNIQUE (channel_name) |

Indexes:

| Index | Definition |
| --- | --- |
| sales_channel_channel_name_key | btree (channel_name) |
| sales_channel_pkey | btree (channel_id) |

## retail.sales_line

Rows: **125,751** · Grain: one row per source sales line (date x store x product x channel x price status x return flag)

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `sales_line_id` | bigint | NO | PK |  |  |  |
| `transaction_date` | date | NO |  |  |  |  |
| `store_id` | smallint | NO | FK | store.store_id |  |  |
| `product_id` | integer | NO | FK | product.product_id |  |  |
| `channel_id` | smallint | NO | FK | sales_channel.channel_id |  |  |
| `price_status_id` | smallint | NO | FK | price_status.price_status_id |  |  |
| `is_return` | boolean | NO |  |  |  |  |
| `return_reason` | text | YES |  |  |  | Empty for every row in source version 1 (profiling check SAL-10); retained for future feeds |
| `qty_sold` | numeric | NO |  |  |  |  |
| `sales_amount` | numeric | NO |  |  |  |  |
| `cogs` | numeric | NO |  |  |  |  |
| `transaction_count` | integer | NO |  |  |  |  |
| `batch_id` | text | NO | FK | ingestion_batch.batch_id |  |  |
| `source_row_number` | bigint | NO |  |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| ck_sales_line_reason_only_on_returns | CHECK | CHECK (((return_reason IS NULL) OR is_return)) |
| ck_sales_line_return_sign | CHECK | CHECK (((is_return AND (qty_sold < (0)::numeric)) OR ((NOT is_return) AND (qty_sold >= (0)::numeric)))) |
| sales_line_transaction_count_check | CHECK | CHECK ((transaction_count >= 1)) |
| uq_sales_line_business_key | UNIQUE | UNIQUE (transaction_date, store_id, product_id, channel_id, price_status_id, is_return) |

Indexes:

| Index | Definition |
| --- | --- |
| ix_sales_line_batch | btree (batch_id) |
| ix_sales_line_date | btree (transaction_date) |
| ix_sales_line_product | btree (product_id, store_id, transaction_date) |
| ix_sales_line_store_date | btree (store_id, transaction_date) |
| sales_line_pkey | btree (sales_line_id) |
| uq_sales_line_business_key | btree (transaction_date, store_id, product_id, channel_id, price_status_id, is_return) |

## retail.segment

Rows: **600**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `segment_id` | integer | NO | PK |  |  |  |
| `segment_code` | text | NO | UK |  |  |  |
| `segment_label` | text | NO |  |  |  |  |
| `subcategory_id` | smallint | NO | FK | subcategory.subcategory_id |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| segment_segment_code_check | CHECK | CHECK ((segment_code ~ '^SEG-[0-9]{6}$'::text)) |
| segment_segment_code_key | UNIQUE | UNIQUE (segment_code) |

Indexes:

| Index | Definition |
| --- | --- |
| ix_segment_subcategory | btree (subcategory_id) |
| segment_pkey | btree (segment_id) |
| segment_segment_code_key | btree (segment_code) |

## retail.store

Rows: **40**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `store_id` | smallint | NO | PK |  |  |  |
| `store_code` | text | NO | UK |  |  |  |
| `store_format_id` | smallint | YES | FK | store_format.store_format_id |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| store_store_code_check | CHECK | CHECK ((store_code ~ '^STR-[0-9]{4}$'::text)) |
| store_store_code_key | UNIQUE | UNIQUE (store_code) |

Indexes:

| Index | Definition |
| --- | --- |
| store_pkey | btree (store_id) |
| store_store_code_key | btree (store_code) |

## retail.store_format

Rows: **1**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `store_format_id` | smallint | NO | PK |  |  |  |
| `format_name` | text | NO | UK |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| store_format_format_name_key | UNIQUE | UNIQUE (format_name) |

Indexes:

| Index | Definition |
| --- | --- |
| store_format_format_name_key | btree (format_name) |
| store_format_pkey | btree (store_format_id) |

## retail.subcategory

Rows: **51**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `subcategory_id` | smallint | NO | PK |  |  |  |
| `category_id` | smallint | NO | FK | category.category_id |  |  |
| `subcategory_name` | text | NO | UK |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| subcategory_subcategory_name_key | UNIQUE | UNIQUE (subcategory_name) |

Indexes:

| Index | Definition |
| --- | --- |
| ix_subcategory_category | btree (category_id) |
| subcategory_pkey | btree (subcategory_id) |
| subcategory_subcategory_name_key | btree (subcategory_name) |

## retail.supplier

Rows: **30**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `supplier_id` | smallint | NO | PK |  |  |  |
| `supplier_code` | text | NO | UK |  |  |  |

Constraints:

| Name | Type | Definition |
| --- | --- | --- |
| supplier_supplier_code_check | CHECK | CHECK ((supplier_code ~ '^Vendor [0-9]{4}$'::text)) |
| supplier_supplier_code_key | UNIQUE | UNIQUE (supplier_code) |

Indexes:

| Index | Definition |
| --- | --- |
| supplier_pkey | btree (supplier_id) |
| supplier_supplier_code_key | btree (supplier_code) |

## audit.dq_check_result

Rows: **36**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `batch_id` | text | NO | PK,FK | ingestion_batch.batch_id |  |  |
| `check_id` | text | NO | PK |  |  |  |
| `entity` | text | NO |  |  |  |  |
| `dimension` | text | NO |  |  |  |  |
| `rule` | text | NO |  |  |  |  |
| `severity` | text | NO |  |  |  |  |
| `status` | text | NO |  |  |  |  |
| `failed_rows` | integer | NO |  |  |  |  |
| `total_rows` | integer | NO |  |  |  |  |
| `handling` | text | NO |  |  |  |  |
| `recorded_at` | timestamp with time zone | NO |  |  | now() |  |

## audit.ingestion_batch

Rows: **1**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `batch_id` | text | NO | PK |  |  |  |
| `dataset_doi` | text | NO |  |  |  |  |
| `source_license` | text | NO |  |  |  |  |
| `first_loaded_at` | timestamp with time zone | NO |  |  | now() |  |
| `last_loaded_at` | timestamp with time zone | NO |  |  | now() |  |
| `load_count` | integer | NO |  |  | 1 |  |

## audit.ingestion_file

Rows: **2**

| Column | Type | Nullable | Key | References | Default / generated | Comment |
| --- | --- | --- | --- | --- | --- | --- |
| `batch_id` | text | NO | PK,FK | ingestion_batch.batch_id |  |  |
| `source_file` | text | NO | PK |  |  |  |
| `entity` | text | NO |  |  |  |  |
| `sha256` | character | NO |  |  |  |  |
| `byte_size` | bigint | NO |  |  |  |  |
| `source_rows` | integer | NO |  |  |  |  |
| `staged_rows` | integer | NO |  |  |  |  |
| `inserted_rows` | integer | NO |  |  |  |  |
| `loaded_at` | timestamp with time zone | NO |  |  | now() |  |
