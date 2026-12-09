"""Bronze layer: source-faithful copies of the landed files with ingestion lineage.

Every source column is kept as text exactly as delivered (no casting, no trimming), so
Bronze can always be replayed into Silver. Lineage columns:

``_batch_id``           deterministic batch id from the landing manifest (content hash)
``_source_file``        landed file name
``_source_sha256``      SHA-256 of the landed file
``_source_row_number``  1-based data row number in the file
``_ingested_at``        ingestion timestamp (UTC)

Tables are partitioned by ``_batch_id``. Each run overwrites only its own batch partition
(``replaceWhere``): rerunning a batch is idempotent, and a new batch is appended
alongside earlier ones (incremental).
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from retailiq.config import Settings
from retailiq.lakehouse import delta_io
from retailiq.logging_utils import get_logger, log
from retailiq.quality.contracts import CONTRACTS

LOGGER = get_logger("bronze")
TABLES = {"sales": "sales_raw", "inventory": "inventory_raw"}


class BronzeCountError(RuntimeError):
    pass


def raw_schema(entity: str) -> StructType:
    return StructType([StructField(c.name, StringType(), True) for c in CONTRACTS[entity]])


def read_source(spark: SparkSession, file_meta: dict, batch_id: str) -> DataFrame:
    entity = file_meta["entity"]
    df = (spark.read.format("csv")
          .option("header", "true")
          .option("mode", "FAILFAST")          # malformed rows stop ingestion
          .option("ignoreLeadingWhiteSpace", "false")
          .option("ignoreTrailingWhiteSpace", "false")
          .option("nullValue", None)
          .option("emptyValue", "")
          .schema(raw_schema(entity))
          .load(file_meta["path"].replace("\\", "/")))
    # File order is preserved by the scan: monotonically increasing ids follow byte offsets,
    # so a row_number over them reproduces the 1-based data row number.
    order = Window.orderBy(F.monotonically_increasing_id())
    return (df.withColumn("_source_row_number", F.row_number().over(order))
              .withColumn("_batch_id", F.lit(batch_id))
              .withColumn("_source_file", F.lit(file_meta["name"]))
              .withColumn("_source_sha256", F.lit(file_meta["sha256"]))
              .withColumn("_ingested_at", F.current_timestamp()))


def run(spark: SparkSession, settings: Settings, manifest: dict) -> dict:
    batch_id = manifest["batch_id"]
    out: dict = {"batch_id": batch_id}
    for file_meta in manifest["files"]:
        entity = file_meta["entity"]
        table_path = delta_io.path(settings, "bronze", TABLES[entity])
        df = read_source(spark, file_meta, batch_id)
        delta_io.overwrite(df, table_path, partition_by=["_batch_id"],
                           replace_where=f"_batch_id = '{batch_id}'")
        written = (spark.read.format("delta").load(table_path)
                   .where(F.col("_batch_id") == batch_id).count())
        if written != file_meta["data_rows"]:
            raise BronzeCountError(f"bronze.{TABLES[entity]}: {written} rows != source {file_meta['data_rows']}")
        out[TABLES[entity]] = written
        log(LOGGER, "Bronze table written", table=TABLES[entity], rows=written, batch_id=batch_id)
    return out
