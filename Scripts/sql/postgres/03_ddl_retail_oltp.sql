-- =============================================================================
-- 03: RetailIQ normalized operational model (Third Normal Form, idempotent)
--
-- Functional dependencies verified by profiling (checks XRF-01..03):
--   product_no   -> description, segment, supplier
--   segment_code -> segment_label, subcategory
--   subcategory  -> category -> division
-- Each dependency gets its own relation, so no non-key attribute depends on another
-- non-key attribute. Derived values (retail value = qty x unit price) are GENERATED,
-- not stored independently.
-- =============================================================================

-- ---------- Product hierarchy: division > category > subcategory > segment ----------
CREATE TABLE IF NOT EXISTS retail.division (
    division_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    division_name text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS retail.category (
    category_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    division_id   smallint NOT NULL REFERENCES retail.division (division_id),
    category_name text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS retail.subcategory (
    subcategory_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id      smallint NOT NULL REFERENCES retail.category (category_id),
    subcategory_name text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS retail.segment (
    segment_id     integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    segment_code   text NOT NULL UNIQUE CHECK (segment_code ~ '^SEG-[0-9]{6}$'),
    segment_label  text NOT NULL,
    subcategory_id smallint NOT NULL REFERENCES retail.subcategory (subcategory_id)
);

CREATE TABLE IF NOT EXISTS retail.supplier (
    supplier_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    supplier_code text NOT NULL UNIQUE CHECK (supplier_code ~ '^Vendor [0-9]{4}$')
);

CREATE TABLE IF NOT EXISTS retail.product (
    product_id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_no          text NOT NULL UNIQUE CHECK (product_no ~ '^PROD-[0-9]{6}$'),
    product_description text NOT NULL,
    segment_id          integer  NOT NULL REFERENCES retail.segment (segment_id),
    supplier_id         smallint NOT NULL REFERENCES retail.supplier (supplier_id),
    updated_at          timestamptz NOT NULL DEFAULT now()
);

-- ---------- Locations, channels and price statuses ----------
CREATE TABLE IF NOT EXISTS retail.store_format (
    store_format_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    format_name     text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS retail.store (
    store_id        smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_code      text NOT NULL UNIQUE CHECK (store_code ~ '^STR-[0-9]{4}$'),
    -- Store format is only reported in the inventory feed; NULL until observed there.
    store_format_id smallint REFERENCES retail.store_format (store_format_id)
);

CREATE TABLE IF NOT EXISTS retail.sales_channel (
    channel_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    channel_name text NOT NULL UNIQUE
);

-- Shared domain for sales "Sales Type" and inventory "Stock Status" (identical vocabularies).
CREATE TABLE IF NOT EXISTS retail.price_status (
    price_status_id smallint PRIMARY KEY,
    status_name     text NOT NULL UNIQUE,
    is_discounted   boolean NOT NULL,
    discount_rank   smallint NOT NULL UNIQUE CHECK (discount_rank BETWEEN 0 AND 9)
);

-- ---------- Transactions: one row per source sales line ----------
-- Grain: business date x store x product x channel x price status x return flag
-- (verified unique, check SAL-05). Returns are separate negative lines.
CREATE TABLE IF NOT EXISTS retail.sales_line (
    sales_line_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transaction_date  date     NOT NULL,
    store_id          smallint NOT NULL REFERENCES retail.store (store_id),
    product_id        integer  NOT NULL REFERENCES retail.product (product_id),
    channel_id        smallint NOT NULL REFERENCES retail.sales_channel (channel_id),
    price_status_id   smallint NOT NULL REFERENCES retail.price_status (price_status_id),
    is_return         boolean  NOT NULL,
    return_reason     text,
    qty_sold          numeric(10, 4) NOT NULL,
    sales_amount      numeric(12, 4) NOT NULL,
    cogs              numeric(12, 4) NOT NULL,
    transaction_count integer  NOT NULL CHECK (transaction_count >= 1),
    batch_id          text     NOT NULL REFERENCES audit.ingestion_batch (batch_id),
    source_row_number bigint   NOT NULL,
    CONSTRAINT uq_sales_line_business_key
        UNIQUE (transaction_date, store_id, product_id, channel_id, price_status_id, is_return),
    CONSTRAINT ck_sales_line_return_sign
        CHECK ((is_return AND qty_sold < 0) OR (NOT is_return AND qty_sold >= 0)),
    CONSTRAINT ck_sales_line_reason_only_on_returns
        CHECK (return_reason IS NULL OR is_return)
);

-- ---------- Inventory: on-hand states with validity intervals ----------
-- Grain: store x product x channel x validity interval. Each row is the end-of-day
-- on-hand state from valid_from to valid_to inclusive. valid_to IS NULL marks the current
-- (open) state; the source encodes this with the sentinel 9999-12-31.
CREATE TABLE IF NOT EXISTS retail.inventory_state (
    inventory_state_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    store_id           smallint NOT NULL REFERENCES retail.store (store_id),
    product_id         integer  NOT NULL REFERENCES retail.product (product_id),
    channel_id         smallint NOT NULL REFERENCES retail.sales_channel (channel_id),
    price_status_id    smallint NOT NULL REFERENCES retail.price_status (price_status_id),
    valid_from         date     NOT NULL,
    valid_to           date,
    qty_on_hand        integer  NOT NULL,
    unit_selling_price numeric(10, 4) NOT NULL CHECK (unit_selling_price >= 0),
    unit_cost_price    numeric(12, 4) NOT NULL,
    retail_value       numeric(14, 4) GENERATED ALWAYS AS (qty_on_hand * unit_selling_price) STORED,
    -- Book cost as reported. Not derivable: zero-quantity records can carry residual cost.
    cost_value         numeric(14, 4) NOT NULL,
    batch_id           text   NOT NULL REFERENCES audit.ingestion_batch (batch_id),
    source_row_number  bigint NOT NULL,
    CONSTRAINT uq_inventory_state_business_key UNIQUE (store_id, product_id, channel_id, valid_from),
    CONSTRAINT ck_inventory_state_interval CHECK (valid_to IS NULL OR valid_to >= valid_from),
    CONSTRAINT ex_inventory_state_no_overlap EXCLUDE USING gist (
        store_id WITH =, product_id WITH =, channel_id WITH =,
        daterange(valid_from, valid_to, '[]') WITH &&)
);

-- ---------- Indexes for foreign keys and common access paths ----------
CREATE INDEX IF NOT EXISTS ix_category_division      ON retail.category (division_id);
CREATE INDEX IF NOT EXISTS ix_subcategory_category   ON retail.subcategory (category_id);
CREATE INDEX IF NOT EXISTS ix_segment_subcategory    ON retail.segment (subcategory_id);
CREATE INDEX IF NOT EXISTS ix_product_segment        ON retail.product (segment_id);
CREATE INDEX IF NOT EXISTS ix_product_supplier       ON retail.product (supplier_id);
CREATE INDEX IF NOT EXISTS ix_sales_line_date        ON retail.sales_line (transaction_date);
CREATE INDEX IF NOT EXISTS ix_sales_line_store_date  ON retail.sales_line (store_id, transaction_date);
CREATE INDEX IF NOT EXISTS ix_sales_line_product     ON retail.sales_line (product_id, store_id, transaction_date);
CREATE INDEX IF NOT EXISTS ix_sales_line_batch       ON retail.sales_line (batch_id);
CREATE INDEX IF NOT EXISTS ix_inventory_state_product ON retail.inventory_state (product_id);
CREATE INDEX IF NOT EXISTS ix_inventory_state_current ON retail.inventory_state (store_id, product_id)
    WHERE valid_to IS NULL;
CREATE INDEX IF NOT EXISTS ix_inventory_state_batch  ON retail.inventory_state (batch_id);

COMMENT ON TABLE retail.sales_line IS
    'Grain: one row per source sales line (date x store x product x channel x price status x return flag)';
COMMENT ON TABLE retail.inventory_state IS
    'Grain: one end-of-day on-hand state per store x product x channel x validity interval; valid_to NULL = current';
COMMENT ON COLUMN retail.inventory_state.qty_on_hand IS
    'Book on-hand units; negative values are recorded as-is (profiling check INV-06)';
COMMENT ON COLUMN retail.sales_line.return_reason IS
    'Empty for every row in source version 1 (profiling check SAL-10); retained for future feeds';
