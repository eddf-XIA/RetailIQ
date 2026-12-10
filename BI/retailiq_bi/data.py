"""Data access for the RetailIQ dashboard.

Gold and ops Delta tables are opened with delta-rs (``deltalake``, no JVM) and exposed to an
in-process DuckDB connection as Arrow datasets. Every number on the dashboard comes from a
SQL query in ``queries.py`` over these tables. Nothing is hard-coded.

``RETAILIQ_LAKEHOUSE_ROOT`` selects the Lakehouse: a local path (Local Execution Environment)
or ``gs://<bucket>/lakehouse`` (Production Deployment Profile, read with the Cloud Run
service account through Application Default Credentials).
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import duckdb
import pandas as pd
from deltalake import DeltaTable

REPO_ROOT = Path(__file__).resolve().parents[2]
TABLES = {
    "dim_date": "gold",
    "dim_store": "gold",
    "dim_product": "gold",
    "dim_price_status": "gold",
    "fact_sales_line": "gold",
    "mart_store_division_weekly": "gold",
    "mart_inventory_risk_store_sku": "gold",
    "forecast_backtest": "gold",
    "forecast_metrics": "gold",
    "forecast_future": "gold",
    "forecast_model_registry": "gold",
    "mart_replenishment_store_division": "gold",
    "ops_dq_results": "gold",
    "pipeline_runs": "ops",
    "table_versions": "ops",
    "reconciliation": "ops",
}


def lakehouse_root() -> str:
    return os.environ.get("RETAILIQ_LAKEHOUSE_ROOT") or str(REPO_ROOT / "data" / "lakehouse")


def _table_uri(root: str, layer: str, table: str) -> str:
    if "://" in root:
        return f"{root.rstrip('/')}/{layer}/{table}"
    return str(Path(root, layer, table))


def connect(root: str | None = None) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection with every available Lakehouse table registered as a view."""
    root = root or lakehouse_root()
    con = duckdb.connect(database=":memory:")
    missing = []
    for table, layer in TABLES.items():
        uri = _table_uri(root, layer, table)
        try:
            dataset = DeltaTable(uri).to_pyarrow_dataset()
        except Exception:  # noqa: BLE001 - table not yet materialised
            missing.append(table)
            continue
        # Materialise into the in-memory database (serving tables are small) so that every
        # cursor sees them. register() alone is connection-local.
        con.register(f"{table}_arrow", dataset)
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM {table}_arrow")
        con.unregister(f"{table}_arrow")
    con.execute("CREATE OR REPLACE TABLE _missing AS SELECT unnest(?::VARCHAR[]) AS table_name", [missing])
    return con


def missing_tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    return [r[0] for r in con.execute("SELECT table_name FROM _missing").fetchall()]


def query(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> pd.DataFrame:
    # A cursor is an independent connection to the same in-memory database, so concurrent
    # Streamlit sessions never share one connection's state.
    cur = con.cursor()
    try:
        return cur.execute(sql, params or []).df()
    finally:
        cur.close()


def table_version(root: str, layer: str, table: str) -> int | None:
    try:
        return DeltaTable(_table_uri(root, layer, table)).version()
    except Exception:  # noqa: BLE001
        return None


def lakehouse_fingerprint(root: str | None = None) -> str:
    """Identify the current state of every served table by its Delta version.

    Every pipeline write (overwrite, MERGE, append) commits a new Delta version, so the
    fingerprint changes whenever the Lakehouse changes. It only reads the transaction logs.
    """
    root = root or lakehouse_root()
    parts = [f"{layer}.{table}={table_version(root, layer, table)}" for table, layer in sorted(TABLES.items())]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]
