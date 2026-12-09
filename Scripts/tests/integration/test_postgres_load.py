"""Integration tests against a real PostgreSQL test database (RETAILIQ_TEST_PG_DATABASE)."""

from __future__ import annotations

import psycopg
import pytest

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="module")
def loaded(fixture_env):
    from retailiq.config import load_settings
    from retailiq.ingest.acquire import acquire
    from retailiq.oltp import load

    settings = load_settings()
    with load.connect(settings) as conn:  # start from an empty test database
        conn.execute(
            "DROP SCHEMA IF EXISTS retail CASCADE; DROP SCHEMA IF EXISTS staging CASCADE; "
            "DROP SCHEMA IF EXISTS audit CASCADE;"
        )
        conn.commit()
    manifest = acquire(settings)
    first = load.run(settings, manifest, [])
    second = load.run(settings, manifest, [])
    return settings, manifest, first, second


def test_first_load_inserts_every_row(loaded):
    _, manifest, first, _ = loaded
    rows = {f["entity"]: f["data_rows"] for f in manifest["files"]}
    assert first["step_rows"]["sales_line"] == rows["sales"]
    assert first["step_rows"]["inventory_state"] == rows["inventory"]
    assert first["unmatched_after_load"] == {"sales": 0, "inventory": 0}


def test_rerun_inserts_nothing(loaded):
    _, _, first, second = loaded
    assert second["step_rows"]["sales_line"] == 0 and second["step_rows"]["inventory_state"] == 0
    assert second["counts_after"] == first["counts_after"]


def test_constraints_reject_bad_rows(loaded):
    from retailiq.oltp import load

    settings = loaded[0]
    with load.connect(settings) as conn:
        r = conn.execute("""SELECT store_id, product_id, channel_id, price_status_id, valid_from, batch_id
                            FROM retail.inventory_state ORDER BY inventory_state_id LIMIT 1""").fetchone()
        with pytest.raises(psycopg.errors.ExclusionViolation):
            conn.execute(
                """INSERT INTO retail.inventory_state (store_id, product_id, channel_id, price_status_id,
                                valid_from, valid_to, qty_on_hand, unit_selling_price, unit_cost_price, cost_value,
                                batch_id, source_row_number)
                            VALUES (%s, %s, %s, %s, %s - 1, %s + 1, 1, 10, 5, 5, %s, 0)""",
                (r[0], r[1], r[2], r[3], r[4], r[4], r[5]),
            )
        conn.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                """INSERT INTO retail.sales_line (transaction_date, store_id, product_id, channel_id,
                                price_status_id, is_return, qty_sold, sales_amount, cogs, transaction_count, batch_id,
                                source_row_number)
                            VALUES ('2030-01-01', %s, %s, %s, 1, true, 1, 10, 5, 1, %s, 0)""",
                (r[0], r[1], r[2], r[5]),
            )
        conn.rollback()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute("""INSERT INTO retail.product (product_no, product_description, segment_id, supplier_id)
                            VALUES ('PROD-999999', 'x', -1, -1)""")
        conn.rollback()


def test_generated_retail_value_and_views(loaded):
    from retailiq.oltp import load

    with load.connect(loaded[0]) as conn:
        bad = conn.execute("""SELECT count(*) FROM retail.inventory_state
                              WHERE retail_value <> qty_on_hand * unit_selling_price""").fetchone()[0]
        assert bad == 0
        assert conn.execute("SELECT count(*) FROM retail.v_sales_enriched").fetchone()[0] > 0
        assert conn.execute("SELECT count(*) FROM retail.v_current_on_hand").fetchone()[0] > 0
