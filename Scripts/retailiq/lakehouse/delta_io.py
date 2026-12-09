"""Small Delta Lake helpers shared by the Medallion layers."""

from __future__ import annotations

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession

from retailiq.config import Settings


def path(settings: Settings, layer: str, table: str) -> str:
    return settings.lake_path(layer, table).replace("\\", "/")


def exists(spark: SparkSession, table_path: str) -> bool:
    return DeltaTable.isDeltaTable(spark, table_path)


def read(spark: SparkSession, settings: Settings, layer: str, table: str) -> DataFrame:
    return spark.read.format("delta").load(path(settings, layer, table))


def overwrite(
    df: DataFrame,
    table_path: str,
    partition_by: list[str] | None = None,
    replace_where: str | None = None,
    description: str | None = None,
    replace_schema: bool = False,
) -> None:
    """Deterministic full or partition-scoped overwrite (idempotent on rerun).

    Schema enforcement stays on by default. ``replace_schema`` is used only for fully
    recomputed derived outputs (forecast tables), never for Bronze/Silver/Gold facts.
    """
    writer = df.write.format("delta").mode("overwrite").option("overwriteSchema", "true" if replace_schema else "false")
    if replace_where:
        writer = writer.option("replaceWhere", replace_where)
    if partition_by:
        writer = writer.partitionBy(*partition_by)
    if description:
        writer = writer.option("userMetadata", description)
    writer.save(table_path)


def merge_upsert(
    spark: SparkSession,
    df: DataFrame,
    table_path: str,
    keys: list[str],
    hash_col: str = "_record_hash",
    partition_by: list[str] | None = None,
) -> dict:
    """MERGE on business keys: insert new keys, update rows whose content hash changed."""
    if not exists(spark, table_path):
        writer = df.write.format("delta").mode("overwrite")
        if partition_by:
            writer = writer.partitionBy(*partition_by)
        writer.save(table_path)
        return {"operation": "CREATE", "inserted": df.count(), "updated": 0}
    target = DeltaTable.forPath(spark, table_path)
    condition = " AND ".join(f"t.`{k}` <=> s.`{k}`" for k in keys)
    (
        target.alias("t")
        .merge(df.alias("s"), condition)
        .whenMatchedUpdateAll(condition=f"t.`{hash_col}` <> s.`{hash_col}`")
        .whenNotMatchedInsertAll()
        .execute()
    )
    metrics = target.history(1).select("operationMetrics").collect()[0][0]
    return {
        "operation": "MERGE",
        "inserted": int(metrics.get("numTargetRowsInserted", 0)),
        "updated": int(metrics.get("numTargetRowsUpdated", 0)),
    }


def register_views(spark: SparkSession, settings: Settings, tables: dict[str, tuple[str, str]]) -> None:
    """Expose Delta tables as temp views (name -> (layer, table)) for Spark SQL scripts."""
    for name, (layer, table) in tables.items():
        table_path = path(settings, layer, table)
        if exists(spark, table_path):
            spark.read.format("delta").load(table_path).createOrReplaceTempView(name)
