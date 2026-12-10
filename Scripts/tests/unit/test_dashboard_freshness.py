"""Unit tests: the dashboard serves new data after a pipeline rerun (Delta-version cache keys)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from deltalake import write_deltalake
from retailiq_bi import data
from retailiq_bi import queries as Q


def _fact(n: int, batch: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "transaction_date": [date(2026, 4, 1 + i % 20) for i in range(n)],
            "store_code": [f"STR-{1000 + i % 3}" for i in range(n)],
            "product_no": [f"PROD-{100000 + i}" for i in range(n)],
            "_batch_id": [batch] * n,
        }
    )


@pytest.fixture
def lakehouse(tmp_path):
    root = tmp_path / "lakehouse"
    write_deltalake(str(root / "gold" / "fact_sales_line"), _fact(2, "b1"))
    return root


def test_fingerprint_changes_only_when_a_table_changes(lakehouse):
    first = data.lakehouse_fingerprint(str(lakehouse))
    assert data.lakehouse_fingerprint(str(lakehouse)) == first  # reading does not change it
    write_deltalake(str(lakehouse / "gold" / "fact_sales_line"), _fact(3, "b2"), mode="overwrite")
    assert data.lakehouse_fingerprint(str(lakehouse)) != first  # any new Delta version does


def test_materialized_connection_is_a_snapshot(lakehouse):
    old = data.connect(str(lakehouse))
    write_deltalake(str(lakehouse / "gold" / "fact_sales_line"), _fact(1, "b2"), mode="append")
    new = data.connect(str(lakehouse))
    count = "SELECT count(*) AS n FROM fact_sales_line"
    # The old in-memory copy is stale by design; that is why the cache must be keyed on the version.
    assert data.query(old, count)["n"][0] == 2
    assert data.query(new, count)["n"][0] == 3


def test_dashboard_cache_picks_up_a_rerun(lakehouse, monkeypatch):
    monkeypatch.setenv("RETAILIQ_LAKEHOUSE_ROOT", str(lakehouse))
    from retailiq_bi import state

    state.refresh()
    state.run.clear()
    assert int(state.q(Q.coverage)["sales_lines"]) == 2
    key_before = state.current_key()

    write_deltalake(str(lakehouse / "gold" / "fact_sales_line"), _fact(5, "b2"), mode="overwrite")
    # Within the freshness interval the previous result may still be served ...
    assert state.current_key() == key_before
    # ... and once the version is re-read (interval elapsed or "Refresh data"), the new data is served.
    state.refresh()
    assert state.current_key() != key_before
    cov = state.q(Q.coverage)
    assert int(cov["sales_lines"]) == 5 and cov["batch_id"] == "b2"
