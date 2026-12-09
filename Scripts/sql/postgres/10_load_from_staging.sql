-- =============================================================================
-- 10: load staged raw rows into the normalized model
--
-- Run by retailiq.oltp.load inside ONE transaction after COPY into staging.*.
-- Each statement is set-based and idempotent:
--   * dimensions/lookups: INSERT ... ON CONFLICT on natural keys (type 1 refresh)
--   * sales lines:        ON CONFLICT on the verified business key DO NOTHING
--   * inventory states:   ON CONFLICT on (store, product, channel, valid_from) DO UPDATE,
--                         so an open interval later closed by the source is refreshed
-- Rerunning the same batch inserts 0 rows. A later batch adds only new keys.
-- Statements are separated by "-- @step <name>" markers; %(batch_id)s is bound by psycopg.
-- =============================================================================

-- @step product_union
CREATE TEMP TABLE tmp_product ON COMMIT DROP AS
SELECT DISTINCT product_no, product_description, product_division, product_category,
       product_subcategory, product_segment, supplier
FROM (
    SELECT product_no, product_description, product_division, product_category,
           product_subcategory, product_segment, supplier FROM staging.sales_raw
    UNION
    SELECT product_no, product_description, product_division, product_category,
           product_subcategory, product_segment, supplier FROM staging.inventory_raw
) u;

-- @step division
INSERT INTO retail.division (division_name)
SELECT DISTINCT product_division FROM tmp_product
ON CONFLICT (division_name) DO NOTHING;

-- @step category
INSERT INTO retail.category (division_id, category_name)
SELECT DISTINCT d.division_id, t.product_category
FROM tmp_product t JOIN retail.division d ON d.division_name = t.product_division
ON CONFLICT (category_name) DO UPDATE SET division_id = EXCLUDED.division_id
WHERE retail.category.division_id IS DISTINCT FROM EXCLUDED.division_id;

-- @step subcategory
INSERT INTO retail.subcategory (category_id, subcategory_name)
SELECT DISTINCT c.category_id, t.product_subcategory
FROM tmp_product t JOIN retail.category c ON c.category_name = t.product_category
ON CONFLICT (subcategory_name) DO UPDATE SET category_id = EXCLUDED.category_id
WHERE retail.subcategory.category_id IS DISTINCT FROM EXCLUDED.category_id;

-- @step segment
INSERT INTO retail.segment (segment_code, segment_label, subcategory_id)
SELECT DISTINCT split_part(t.product_segment, ' ', 1),
       substr(t.product_segment, length(split_part(t.product_segment, ' ', 1)) + 2),
       sc.subcategory_id
FROM tmp_product t JOIN retail.subcategory sc ON sc.subcategory_name = t.product_subcategory
ON CONFLICT (segment_code) DO UPDATE
    SET segment_label = EXCLUDED.segment_label, subcategory_id = EXCLUDED.subcategory_id
WHERE (retail.segment.segment_label, retail.segment.subcategory_id)
      IS DISTINCT FROM (EXCLUDED.segment_label, EXCLUDED.subcategory_id);

-- @step supplier
INSERT INTO retail.supplier (supplier_code)
SELECT DISTINCT supplier FROM tmp_product
ON CONFLICT (supplier_code) DO NOTHING;

-- @step product
INSERT INTO retail.product (product_no, product_description, segment_id, supplier_id)
SELECT t.product_no, t.product_description, sg.segment_id, su.supplier_id
FROM tmp_product t
JOIN retail.segment sg  ON sg.segment_code = split_part(t.product_segment, ' ', 1)
JOIN retail.supplier su ON su.supplier_code = t.supplier
ON CONFLICT (product_no) DO UPDATE
    SET product_description = EXCLUDED.product_description,
        segment_id          = EXCLUDED.segment_id,
        supplier_id         = EXCLUDED.supplier_id,
        updated_at          = now()
WHERE (retail.product.product_description, retail.product.segment_id, retail.product.supplier_id)
      IS DISTINCT FROM (EXCLUDED.product_description, EXCLUDED.segment_id, EXCLUDED.supplier_id);

-- @step store_format
INSERT INTO retail.store_format (format_name)
SELECT DISTINCT store_type FROM staging.inventory_raw
ON CONFLICT (format_name) DO NOTHING;

-- @step store
INSERT INTO retail.store (store_code)
SELECT store FROM staging.sales_raw UNION SELECT store FROM staging.inventory_raw
ON CONFLICT (store_code) DO NOTHING;

-- @step store_format_assignment
UPDATE retail.store s
SET store_format_id = f.store_format_id
FROM (SELECT DISTINCT store, store_type FROM staging.inventory_raw) r
JOIN retail.store_format f ON f.format_name = r.store_type
WHERE s.store_code = r.store
  AND s.store_format_id IS DISTINCT FROM f.store_format_id;

-- @step sales_channel
INSERT INTO retail.sales_channel (channel_name)
SELECT sales_channel FROM staging.sales_raw UNION SELECT sales_channel FROM staging.inventory_raw
ON CONFLICT (channel_name) DO NOTHING;

-- @step sales_line
INSERT INTO retail.sales_line (
    transaction_date, store_id, product_id, channel_id, price_status_id, is_return, return_reason,
    qty_sold, sales_amount, cogs, transaction_count, batch_id, source_row_number)
SELECT r.transaction_date::date,
       st.store_id,
       p.product_id,
       ch.channel_id,
       ps.price_status_id,
       r.is_return = '1',
       NULLIF(r.return_reason, ''),
       r.qty_sold::numeric,
       r.sales_amount::numeric,
       r.cogs::numeric,
       r.number_of_transactions::integer,
       %(batch_id)s,
       r.source_row_number
FROM staging.sales_raw r
JOIN retail.store st         ON st.store_code = r.store
JOIN retail.product p        ON p.product_no = r.product_no
JOIN retail.sales_channel ch ON ch.channel_name = r.sales_channel
JOIN retail.price_status ps  ON ps.status_name = r.sales_type
ON CONFLICT ON CONSTRAINT uq_sales_line_business_key DO NOTHING;

-- @step inventory_state
INSERT INTO retail.inventory_state (
    store_id, product_id, channel_id, price_status_id, valid_from, valid_to, qty_on_hand,
    unit_selling_price, unit_cost_price, cost_value, batch_id, source_row_number)
SELECT st.store_id,
       p.product_id,
       ch.channel_id,
       ps.price_status_id,
       r.start_date::date,
       NULLIF(r.end_date, '9999-12-31')::date,
       r.qty_on_hand::integer,
       r.stock_unit_selling_price::numeric,
       r.stock_unit_cost_price::numeric,
       r.cost_of_stocks::numeric,
       %(batch_id)s,
       r.source_row_number
FROM staging.inventory_raw r
JOIN retail.store st         ON st.store_code = r.store
JOIN retail.product p        ON p.product_no = r.product_no
JOIN retail.sales_channel ch ON ch.channel_name = r.sales_channel
JOIN retail.price_status ps  ON ps.status_name = r.stock_status
ON CONFLICT ON CONSTRAINT uq_inventory_state_business_key DO UPDATE
    SET valid_to           = EXCLUDED.valid_to,
        qty_on_hand        = EXCLUDED.qty_on_hand,
        price_status_id    = EXCLUDED.price_status_id,
        unit_selling_price = EXCLUDED.unit_selling_price,
        unit_cost_price    = EXCLUDED.unit_cost_price,
        cost_value         = EXCLUDED.cost_value
WHERE (retail.inventory_state.valid_to, retail.inventory_state.qty_on_hand,
       retail.inventory_state.price_status_id, retail.inventory_state.unit_selling_price,
       retail.inventory_state.unit_cost_price, retail.inventory_state.cost_value)
      IS DISTINCT FROM
      (EXCLUDED.valid_to, EXCLUDED.qty_on_hand, EXCLUDED.price_status_id,
       EXCLUDED.unit_selling_price, EXCLUDED.unit_cost_price, EXCLUDED.cost_value);
