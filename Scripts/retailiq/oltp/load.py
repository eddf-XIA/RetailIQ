"""Load the landed source files into the normalized PostgreSQL OLTP model.

Steps (``run``):

1. Apply idempotent DDL/DML scripts ``Scripts/sql/postgres/0*.sql`` in order.
2. In ONE transaction: truncate staging, stream both CSVs with ``COPY ... FROM STDIN``,
   verify staged row counts against the landing manifest, run the set-based load steps
   from ``10_load_from_staging.sql``, reconcile staged rows against loaded rows by business
   key, and record audit lineage plus data-quality results.
3. ``ANALYZE`` the loaded tables.

Any failure rolls the whole load back. Rerunning the same batch inserts zero rows.
"""

from __future__ import annotations

import re
from pathlib import Path

import fsspec
import psycopg

from retailiq.config import REPO_ROOT, Settings
from retailiq.logging_utils import get_logger, log
from retailiq.quality.contracts import CONTRACTS

LOGGER = get_logger("oltp")
SQL_DIR = REPO_ROOT / "Scripts" / "sql" / "postgres"
STAGING_TABLE = {"sales": "staging.sales_raw", "inventory": "staging.inventory_raw"}
CORE_TABLES = (
    "division",
    "category",
    "subcategory",
    "segment",
    "supplier",
    "product",
    "store_format",
    "store",
    "sales_channel",
    "price_status",
    "sales_line",
    "inventory_state",
)

RECONCILE_SALES = """
SELECT count(*) FROM staging.sales_raw r
LEFT JOIN retail.store st         ON st.store_code = r.store
LEFT JOIN retail.product p        ON p.product_no = r.product_no
LEFT JOIN retail.sales_channel ch ON ch.channel_name = r.sales_channel
LEFT JOIN retail.price_status ps  ON ps.status_name = r.sales_type
LEFT JOIN retail.sales_line sl
       ON sl.transaction_date = r.transaction_date::date AND sl.store_id = st.store_id
      AND sl.product_id = p.product_id AND sl.channel_id = ch.channel_id
      AND sl.price_status_id = ps.price_status_id AND sl.is_return = (r.is_return = '1')
WHERE sl.sales_line_id IS NULL
"""

RECONCILE_INVENTORY = """
SELECT count(*) FROM staging.inventory_raw r
LEFT JOIN retail.store st         ON st.store_code = r.store
LEFT JOIN retail.product p        ON p.product_no = r.product_no
LEFT JOIN retail.sales_channel ch ON ch.channel_name = r.sales_channel
LEFT JOIN retail.inventory_state i
       ON i.store_id = st.store_id AND i.product_id = p.product_id AND i.channel_id = ch.channel_id
      AND i.valid_from = r.start_date::date
WHERE i.inventory_state_id IS NULL
"""


class LoadReconciliationError(RuntimeError):
    """Raised when staged rows are not fully represented in the normalized tables."""


def connect(settings: Settings) -> psycopg.Connection:
    return psycopg.connect(settings.postgres.conninfo(), autocommit=False, connect_timeout=15)


def schema_scripts() -> list[Path]:
    return sorted(p for p in SQL_DIR.glob("0*.sql"))


def load_steps() -> list[tuple[str, str]]:
    text = (SQL_DIR / "10_load_from_staging.sql").read_text(encoding="utf-8")
    parts = re.split(r"^-- @step (\w+)\s*$", text, flags=re.MULTILINE)
    return [(parts[i], parts[i + 1].strip()) for i in range(1, len(parts), 2)]


def apply_schema(conn: psycopg.Connection) -> list[str]:
    applied = []
    with conn.transaction():
        for script in schema_scripts():
            conn.execute(script.read_text(encoding="utf-8"))
            applied.append(script.name)
    log(LOGGER, "Schema scripts applied", scripts=applied)
    return applied


def _copy(cur: psycopg.Cursor, entity: str, path: str) -> None:
    columns = ", ".join(c.name for c in CONTRACTS[entity])
    sql = f"COPY {STAGING_TABLE[entity]} ({columns}) FROM STDIN WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')"
    with fsspec.open(path, "rb") as handle, cur.copy(sql) as copy:
        while chunk := handle.read(1 << 20):
            copy.write(chunk)


def table_counts(conn: psycopg.Connection) -> dict[str, int]:
    return {t: conn.execute(f"SELECT count(*) FROM retail.{t}").fetchone()[0] for t in CORE_TABLES}


def run(settings: Settings, manifest: dict, dq_checks: list[dict] | None = None) -> dict:
    batch_id = manifest["batch_id"]
    files = {f["entity"]: f for f in manifest["files"]}
    with connect(settings) as conn:
        apply_schema(conn)
        before = table_counts(conn)
        conn.commit()
        step_rows: dict[str, int] = {}
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("TRUNCATE staging.sales_raw, staging.inventory_raw RESTART IDENTITY")
            staged = {}
            for entity, meta in files.items():
                _copy(cur, entity, meta["path"])
                staged[entity] = cur.execute(f"SELECT count(*) FROM {STAGING_TABLE[entity]}").fetchone()[0]
                if staged[entity] != meta["data_rows"]:
                    raise LoadReconciliationError(
                        f"{entity}: staged {staged[entity]} rows, manifest has {meta['data_rows']}"
                    )
            log(LOGGER, "Source files staged with COPY", batch_id=batch_id, staged=staged)

            dataset = manifest["dataset"]
            cur.execute(
                """INSERT INTO audit.ingestion_batch (batch_id, dataset_doi, source_license)
                   VALUES (%s, %s, %s)
                   ON CONFLICT (batch_id) DO UPDATE
                   SET last_loaded_at = now(), load_count = audit.ingestion_batch.load_count + 1""",
                (batch_id, dataset["doi"], dataset["license"]),
            )

            for name, statement in load_steps():
                params = {"batch_id": batch_id} if "%(batch_id)s" in statement else None
                cur.execute(statement, params)
                step_rows[name] = cur.rowcount
            unmatched = {
                "sales": cur.execute(RECONCILE_SALES).fetchone()[0],
                "inventory": cur.execute(RECONCILE_INVENTORY).fetchone()[0],
            }
            if any(unmatched.values()):
                raise LoadReconciliationError(f"Staged rows missing from retail tables: {unmatched}")

            for entity, meta in files.items():
                inserted = step_rows["sales_line" if entity == "sales" else "inventory_state"]
                cur.execute(
                    """INSERT INTO audit.ingestion_file
                         (batch_id, source_file, entity, sha256, byte_size, source_rows, staged_rows, inserted_rows)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (batch_id, source_file) DO UPDATE
                       SET staged_rows = EXCLUDED.staged_rows, inserted_rows = EXCLUDED.inserted_rows,
                           loaded_at = now()""",
                    (
                        batch_id,
                        meta["name"],
                        entity,
                        meta["sha256"],
                        meta["bytes"],
                        meta["data_rows"],
                        staged[entity],
                        max(inserted, 0),
                    ),
                )
            for check in dq_checks or []:
                cur.execute(
                    """INSERT INTO audit.dq_check_result
                         (batch_id, check_id, entity, dimension, rule, severity, status, failed_rows,
                          total_rows, handling)
                       VALUES (%(batch_id)s, %(check_id)s, %(entity)s, %(dimension)s, %(rule)s, %(severity)s,
                               %(status)s, %(failed_rows)s, %(total_rows)s, %(handling)s)
                       ON CONFLICT (batch_id, check_id) DO UPDATE
                       SET status = EXCLUDED.status, failed_rows = EXCLUDED.failed_rows,
                           total_rows = EXCLUDED.total_rows, handling = EXCLUDED.handling,
                           recorded_at = now()""",
                    {**check, "batch_id": batch_id},
                )
            cur.execute("TRUNCATE staging.sales_raw, staging.inventory_raw")
        after = table_counts(conn)
        conn.commit()
        conn.autocommit = True
        for table in ("sales_line", "inventory_state", "product", "store"):
            conn.execute(f"ANALYZE retail.{table}")
    summary = {
        "batch_id": batch_id,
        "staged": staged,
        "step_rows": step_rows,
        "counts_before": before,
        "counts_after": after,
        "unmatched_after_load": unmatched,
    }
    log(
        LOGGER,
        "OLTP load committed",
        batch_id=batch_id,
        inserted_sales=step_rows["sales_line"],
        upserted_inventory=step_rows["inventory_state"],
        counts=after,
    )
    return summary
