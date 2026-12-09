-- =============================================================================
-- 04: reference data (idempotent DML)
-- Price statuses form a closed vocabulary shared by sales lines and inventory states.
-- discount_rank orders statuses from full price (0) to deepest discount (4).
-- =============================================================================
INSERT INTO retail.price_status (price_status_id, status_name, is_discounted, discount_rank) VALUES
    (1, 'Full Price',      false, 0),
    (2, 'Promo',           true,  1),
    (3, 'Markdown Tier 1', true,  2),
    (4, 'Markdown Tier 2', true,  3),
    (5, 'Clearance',       true,  4)
ON CONFLICT (price_status_id) DO UPDATE
    SET status_name   = EXCLUDED.status_name,
        is_discounted = EXCLUDED.is_discounted,
        discount_rank = EXCLUDED.discount_rank;
