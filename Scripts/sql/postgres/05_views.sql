-- =============================================================================
-- 05: read views over the normalized model (idempotent)
-- Views reassemble denormalized shapes for operational queries without storing
-- redundant attributes.
-- =============================================================================

CREATE OR REPLACE VIEW retail.v_product_hierarchy AS
SELECT p.product_id,
       p.product_no,
       p.product_description,
       split_part(p.product_description, ' ', 1) AS style_reference_code,
       sg.segment_code,
       sg.segment_label,
       sc.subcategory_name,
       c.category_name,
       d.division_name,
       su.supplier_code
FROM retail.product p
JOIN retail.segment sg     ON sg.segment_id = p.segment_id
JOIN retail.subcategory sc ON sc.subcategory_id = sg.subcategory_id
JOIN retail.category c     ON c.category_id = sc.category_id
JOIN retail.division d     ON d.division_id = c.division_id
JOIN retail.supplier su    ON su.supplier_id = p.supplier_id;

CREATE OR REPLACE VIEW retail.v_sales_enriched AS
SELECT sl.sales_line_id,
       sl.transaction_date,
       st.store_code,
       ph.product_no,
       ph.division_name,
       ph.category_name,
       ph.subcategory_name,
       ps.status_name            AS sales_type,
       ps.is_discounted,
       sl.is_return,
       sl.qty_sold,
       sl.sales_amount,
       sl.cogs,
       sl.sales_amount - sl.cogs AS gross_margin,
       sl.transaction_count
FROM retail.sales_line sl
JOIN retail.store st               ON st.store_id = sl.store_id
JOIN retail.v_product_hierarchy ph ON ph.product_id = sl.product_id
JOIN retail.price_status ps        ON ps.price_status_id = sl.price_status_id;

-- Current on-hand state per store-product (open interval), with flags used in planning.
CREATE OR REPLACE VIEW retail.v_current_on_hand AS
SELECT st.store_code,
       ph.product_no,
       ph.division_name,
       ph.category_name,
       ps.status_name AS stock_status,
       inv.valid_from,
       inv.qty_on_hand,
       GREATEST(inv.qty_on_hand, 0) AS available_units,
       inv.qty_on_hand < 0          AS is_negative_on_hand,
       inv.retail_value,
       inv.cost_value
FROM retail.inventory_state inv
JOIN retail.store st               ON st.store_id = inv.store_id
JOIN retail.v_product_hierarchy ph ON ph.product_id = inv.product_id
JOIN retail.price_status ps        ON ps.price_status_id = inv.price_status_id
WHERE inv.valid_to IS NULL;
