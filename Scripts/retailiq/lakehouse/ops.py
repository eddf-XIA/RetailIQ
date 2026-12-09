"""Operational metadata tables (``ops`` layer) for pipeline monitoring.

``ops/pipeline_runs``   one row per pipeline run: steps, status, timing
``ops/table_versions``  per Delta table and run: current version, last operation, row count
"""

from __future__ import annotations

from datetime import UTC, datetime

from delta.tables import DeltaTable
from pyspark.sql import SparkSession

from retailiq.config import Settings
from retailiq.lakehouse import delta_io
from retailiq.logging_utils import get_logger, log

LOGGER = get_logger("ops")
TRACKED = {
    "bronze": ["sales_raw", "inventory_raw"],
    "silver": ["sales_line", "inventory_state", "product", "store", "quarantine"],
    "gold": [
        "dim_date",
        "dim_store",
        "dim_product",
        "dim_price_status",
        "fact_sales_line",
        "fact_inventory_daily",
        "mart_store_division_weekly",
        "feature_store_division_weekly",
        "mart_inventory_risk_store_sku",
        "forecast_backtest",
        "forecast_metrics",
        "forecast_future",
        "mart_replenishment_store_division",
        "ops_dq_results",
    ],
}


def table_versions(spark: SparkSession, settings: Settings, run_id: str) -> list[dict]:
    rows = []
    for layer, tables in TRACKED.items():
        for table in tables:
            path = delta_io.path(settings, layer, table)
            if not delta_io.exists(spark, path):
                continue
            last = DeltaTable.forPath(spark, path).history(1).collect()[0]
            rows.append(
                {
                    "run_id": run_id,
                    "layer": layer,
                    "table_name": table,
                    "delta_version": int(last["version"]),
                    "last_operation": last["operation"],
                    "last_commit_ts": last["timestamp"],
                    "row_count": spark.read.format("delta").load(path).count(),
                }
            )
    return rows


def record_run(
    spark: SparkSession, settings: Settings, run_id: str, steps: list[str], status: str = "completed"
) -> None:
    try:
        now = datetime.now(UTC).replace(tzinfo=None)
        runs = spark.createDataFrame(
            [(run_id, ",".join(steps), status, now)],
            "run_id string, steps string, status string, recorded_at timestamp",
        )
        runs.write.format("delta").mode("append").save(delta_io.path(settings, "ops", "pipeline_runs"))
        versions = table_versions(spark, settings, run_id)
        if versions:
            (
                spark.createDataFrame(
                    versions,
                    "run_id string, layer string, table_name string, delta_version long, "
                    "last_operation string, last_commit_ts timestamp, row_count long",
                )
                .write.format("delta")
                .mode("append")
                .save(delta_io.path(settings, "ops", "table_versions"))
            )
        log(LOGGER, "Run recorded in ops tables", run_id=run_id, tables=len(versions))
    except Exception as exc:  # monitoring must never mask the pipeline's own outcome
        log(LOGGER, "Could not record run metadata", error=str(exc))
