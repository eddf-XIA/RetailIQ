-- =============================================================================
-- 02: audit and staging tables (idempotent)
-- =============================================================================

-- One row per ingestion batch (a verified set of source files).
CREATE TABLE IF NOT EXISTS audit.ingestion_batch (
    batch_id        text        PRIMARY KEY,
    dataset_doi     text        NOT NULL,
    source_license  text        NOT NULL,
    first_loaded_at timestamptz NOT NULL DEFAULT now(),
    last_loaded_at  timestamptz NOT NULL DEFAULT now(),
    load_count      integer     NOT NULL DEFAULT 1 CHECK (load_count >= 1)
);

-- One row per landed source file within a batch.
CREATE TABLE IF NOT EXISTS audit.ingestion_file (
    batch_id     text    NOT NULL REFERENCES audit.ingestion_batch (batch_id),
    source_file  text    NOT NULL,
    entity       text    NOT NULL CHECK (entity IN ('sales', 'inventory')),
    sha256       char(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    byte_size    bigint  NOT NULL CHECK (byte_size > 0),
    source_rows  integer NOT NULL CHECK (source_rows >= 0),
    staged_rows  integer NOT NULL CHECK (staged_rows >= 0),
    inserted_rows integer NOT NULL CHECK (inserted_rows >= 0),
    loaded_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, source_file)
);

-- Data-quality results produced by retailiq.quality.profiling for a batch.
CREATE TABLE IF NOT EXISTS audit.dq_check_result (
    batch_id    text    NOT NULL REFERENCES audit.ingestion_batch (batch_id),
    check_id    text    NOT NULL,
    entity      text    NOT NULL,
    dimension   text    NOT NULL,
    rule        text    NOT NULL,
    severity    text    NOT NULL CHECK (severity IN ('hard', 'soft', 'info')),
    status      text    NOT NULL CHECK (status IN ('PASS', 'WARN', 'FAIL', 'INFO')),
    failed_rows integer NOT NULL CHECK (failed_rows >= 0),
    total_rows  integer NOT NULL CHECK (total_rows >= 0),
    handling    text    NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, check_id)
);

-- Raw text staging. Column names mirror the source contract; every value is text so
-- COPY never rejects a row and casting happens explicitly in SQL.
CREATE TABLE IF NOT EXISTS staging.sales_raw (
    source_row_number      bigint GENERATED ALWAYS AS IDENTITY,
    transaction_date       text, sales_type text, is_return text, return_reason text,
    supplier               text, product_no text, product_description text,
    product_division       text, product_category text, product_subcategory text,
    product_segment        text, store text, sales_channel text,
    qty_sold               text, sales_amount text, cogs text, number_of_transactions text
);

CREATE TABLE IF NOT EXISTS staging.inventory_raw (
    source_row_number        bigint GENERATED ALWAYS AS IDENTITY,
    start_date               text, end_date text, stock_status text, supplier text,
    product_no               text, product_description text, product_division text,
    product_category         text, product_subcategory text, product_segment text,
    store                    text, store_type text, sales_channel text,
    qty_on_hand              text, stocks_selling_amount text, cost_of_stocks text,
    stock_unit_selling_price text, stock_unit_cost_price text
);
