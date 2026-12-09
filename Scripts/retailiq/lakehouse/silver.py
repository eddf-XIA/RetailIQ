"""Silver layer: validated, typed, standardized and deduplicated entities.

Inputs: the current batch's Bronze partitions (incremental: earlier batches are not
re-read). Outputs (Delta):

``silver.sales_line``       one row per sales line; business key
                            (transaction_date, store, product_no, sales_channel, sales_type, is_return)
``silver.inventory_state``  one row per on-hand state; key (store, product_no, sales_channel, valid_from)
``silver.product``          one row per SKU with parsed hierarchy codes
``silver.store``            one row per store
``silver.quarantine``       rows failing a hard rule, with the failed rule (kept for audit, not promoted)

Cleaning decisions (see Docs/generated/profiling/data_profile.md):
* returns stay separate lines; ``gross_units`` excludes them, ``return_units`` counts them
* zero-quantity / zero-value / below-cost lines are kept and flagged
* the 9999-12-31 end-date sentinel becomes ``valid_to = NULL`` (open state)
* zero prices on zero-quantity states mean "not valued" -> NULL prices (no imputation)
* negative on-hand is kept as recorded; ``available_units`` clips it to 0 for planning
* residual / negative unit cost states are flagged ``has_cost_anomaly``
Rows are upserted with MERGE on the business key and a content hash. Reruns change nothing,
and a later batch that closes an open interval updates that state in place.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType

from retailiq.config import Settings
from retailiq.lakehouse import delta_io
from retailiq.logging_utils import get_logger, log
from retailiq.quality.contracts import OPEN_END_SENTINEL, PRICE_STATUSES

LOGGER = get_logger("silver")
MONEY = DecimalType(14, 4)
SALES_KEY = ["transaction_date", "store", "product_no", "sales_channel", "sales_type", "is_return"]
INVENTORY_KEY = ["store", "product_no", "sales_channel", "valid_from"]
LINEAGE = ["_batch_id", "_source_file", "_source_row_number"]


def _date(col: str) -> F.Column:
    """Parse an ISO date; NULL (not an exception) on malformed text, even with ANSI mode on."""
    return F.to_date(F.try_to_timestamp(F.col(col), F.lit("yyyy-MM-dd")))


def _trim_all(df: DataFrame, cols: list[str]) -> DataFrame:
    for c in cols:
        df = df.withColumn(c, F.trim(F.col(c)))
    return df


def _hash(cols: list[str]) -> F.Column:
    return F.sha2(F.concat_ws("||", *[F.coalesce(F.col(c).cast("string"), F.lit("<null>")) for c in cols]), 256)


def _dedupe(df: DataFrame, keys: list[str]) -> DataFrame:
    """Keep one row per business key (latest batch, then highest source row number)."""
    w = Window.partitionBy(*keys).orderBy(F.col("_batch_id").desc(), F.col("_source_row_number").desc())
    return df.withColumn("_rn", F.row_number().over(w)).where("_rn = 1").drop("_rn")


def _quarantine(df: DataFrame, entity: str, rules: dict[str, F.Column]) -> tuple[DataFrame, DataFrame]:
    """Split rows into (valid, quarantined). A row is quarantined if any hard rule fails."""
    failed = F.concat_ws(",", *[F.when(~cond, F.lit(name)) for name, cond in rules.items()])
    tagged = df.withColumn("_failed_rules", failed)
    bad = tagged.where(F.col("_failed_rules") != "").select(
        F.lit(entity).alias("entity"),
        "_batch_id",
        "_source_file",
        "_source_row_number",
        F.col("_failed_rules").alias("failed_rules"),
        F.to_json(F.struct(*[c for c in df.columns if not c.startswith("_")])).alias("record_json"),
    )
    good = tagged.where(F.col("_failed_rules") == "").drop("_failed_rules")
    return good, bad


def build_sales(bronze: DataFrame) -> tuple[DataFrame, DataFrame]:
    text_cols = [c for c in bronze.columns if not c.startswith("_")]
    df = _trim_all(bronze, text_cols)
    typed = (
        df.withColumn("transaction_date", _date("transaction_date"))
        .withColumn("is_return", F.col("is_return").try_cast("int") == 1)
        .withColumn("return_reason", F.when(F.col("return_reason") != "", F.col("return_reason")))
        .withColumn("qty_sold_num", F.col("qty_sold").try_cast("double"))
        .withColumn("qty_sold", F.col("qty_sold_num").try_cast("int"))
        .withColumn("sales_amount", F.col("sales_amount").try_cast(MONEY))
        .withColumn("cogs", F.col("cogs").try_cast(MONEY))
        .withColumn("transaction_count", F.col("number_of_transactions").try_cast("int"))
        .drop("number_of_transactions")
    )
    rules = {
        "date_parse": F.col("transaction_date").isNotNull(),
        "keys_present": F.col("store").isNotNull() & F.col("product_no").isNotNull(),
        "sales_type_domain": F.col("sales_type").isin(*PRICE_STATUSES),
        "numeric_parse": F.col("qty_sold").isNotNull() & F.col("sales_amount").isNotNull() & F.col("cogs").isNotNull(),
        "integral_units": F.coalesce(F.col("qty_sold_num") == F.col("qty_sold"), F.lit(False)),
        "return_sign": F.coalesce(
            (F.col("is_return") & (F.col("qty_sold") < 0)) | (~F.col("is_return") & (F.col("qty_sold") >= 0)),
            F.lit(False),
        ),
        "transactions_ge_1": F.coalesce(F.col("transaction_count") >= 1, F.lit(False)),
    }
    good, bad = _quarantine(typed, "sales", rules)
    silver = (
        _dedupe(good.drop("qty_sold_num"), SALES_KEY)
        .withColumn("gross_units", F.when(~F.col("is_return"), F.col("qty_sold")).otherwise(0))
        .withColumn("return_units", F.when(F.col("is_return"), -F.col("qty_sold")).otherwise(0))
        .withColumn("gross_margin", (F.col("sales_amount") - F.col("cogs")).cast(MONEY))
        .withColumn("is_discounted", F.col("sales_type") != "Full Price")
        .withColumn("is_zero_quantity", ~F.col("is_return") & (F.col("qty_sold") == 0))
        .withColumn("is_zero_value", ~F.col("is_return") & (F.col("qty_sold") > 0) & (F.col("sales_amount") == 0))
        .withColumn("is_below_cost", ~F.col("is_return") & (F.col("cogs") > F.col("sales_amount")))
        .withColumn("transaction_month", F.date_format("transaction_date", "yyyy-MM"))
    )
    payload = [
        "qty_sold",
        "sales_amount",
        "cogs",
        "transaction_count",
        "return_reason",
        "supplier",
        "product_description",
        "product_division",
        "product_category",
        "product_subcategory",
        "product_segment",
    ]
    silver = silver.withColumn("_record_hash", _hash(payload))
    columns = [
        *SALES_KEY,
        "return_reason",
        "supplier",
        "product_description",
        "product_division",
        "product_category",
        "product_subcategory",
        "product_segment",
        "qty_sold",
        "gross_units",
        "return_units",
        "sales_amount",
        "cogs",
        "gross_margin",
        "transaction_count",
        "is_discounted",
        "is_zero_quantity",
        "is_zero_value",
        "is_below_cost",
        "transaction_month",
        *LINEAGE,
        "_ingested_at",
        "_record_hash",
    ]
    return silver.select(*columns), bad


def build_inventory(bronze: DataFrame) -> tuple[DataFrame, DataFrame]:
    text_cols = [c for c in bronze.columns if not c.startswith("_")]
    df = _trim_all(bronze, text_cols)
    typed = (
        df.withColumn("is_open_interval", F.col("end_date") == OPEN_END_SENTINEL)
        .withColumn("valid_from", _date("start_date"))
        .withColumn("valid_to", F.when(F.col("end_date") != OPEN_END_SENTINEL, _date("end_date")))
        .withColumn("qty_on_hand", F.col("qty_on_hand").try_cast("int"))
        .withColumn("stocks_selling_amount", F.col("stocks_selling_amount").try_cast(MONEY))
        .withColumn("cost_of_stocks", F.col("cost_of_stocks").try_cast(MONEY))
        .withColumn("src_unit_selling_price", F.col("stock_unit_selling_price").try_cast(MONEY))
        .withColumn("src_unit_cost_price", F.col("stock_unit_cost_price").try_cast(MONEY))
    )
    rules = {
        "date_parse": F.col("valid_from").isNotNull() & (F.col("is_open_interval") | F.col("valid_to").isNotNull()),
        "interval_order": F.col("is_open_interval")
        | F.coalesce(F.col("valid_to") >= F.col("valid_from"), F.lit(False)),
        "keys_present": F.col("store").isNotNull() & F.col("product_no").isNotNull(),
        "status_domain": F.col("stock_status").isin(*PRICE_STATUSES),
        "numeric_parse": F.col("qty_on_hand").isNotNull() & F.col("src_unit_selling_price").isNotNull(),
    }
    good, bad = _quarantine(typed, "inventory", rules)
    not_valued = (
        (F.col("qty_on_hand") == 0) & (F.col("src_unit_selling_price") == 0) & (F.col("src_unit_cost_price") == 0)
    )
    residual = (F.col("qty_on_hand") == 0) & (F.col("cost_of_stocks") != 0)
    silver = (
        _dedupe(good, INVENTORY_KEY)
        .withColumn("is_not_valued", not_valued)
        .withColumn("unit_selling_price", F.when(~not_valued, F.col("src_unit_selling_price")))
        .withColumn("unit_cost_price", F.when(~not_valued, F.col("src_unit_cost_price")))
        .withColumn("is_negative_on_hand", F.col("qty_on_hand") < 0)
        .withColumn("available_units", F.greatest(F.col("qty_on_hand"), F.lit(0)))
        .withColumn("has_residual_cost", residual)
        .withColumn("has_cost_anomaly", residual | (F.col("src_unit_cost_price") < 0))
        .withColumn("is_discounted_status", F.col("stock_status") != "Full Price")
    )
    payload = [
        "valid_to",
        "is_open_interval",
        "stock_status",
        "qty_on_hand",
        "stocks_selling_amount",
        "cost_of_stocks",
        "src_unit_selling_price",
        "src_unit_cost_price",
        "store_type",
        "supplier",
        "product_description",
        "product_division",
        "product_category",
        "product_subcategory",
        "product_segment",
    ]
    silver = silver.withColumn("_record_hash", _hash(payload))
    columns = [
        *INVENTORY_KEY,
        "valid_to",
        "is_open_interval",
        "stock_status",
        "is_discounted_status",
        "store_type",
        "supplier",
        "product_description",
        "product_division",
        "product_category",
        "product_subcategory",
        "product_segment",
        "qty_on_hand",
        "available_units",
        "is_negative_on_hand",
        "stocks_selling_amount",
        "cost_of_stocks",
        "unit_selling_price",
        "unit_cost_price",
        "src_unit_selling_price",
        "src_unit_cost_price",
        "is_not_valued",
        "has_residual_cost",
        "has_cost_anomaly",
        *LINEAGE,
        "_ingested_at",
        "_record_hash",
    ]
    return silver.select(*columns), bad


def build_product(sales: DataFrame, inventory: DataFrame) -> DataFrame:
    cols = [
        "product_no",
        "product_description",
        "product_division",
        "product_category",
        "product_subcategory",
        "product_segment",
        "supplier",
    ]
    first_seen = (
        sales.groupBy("product_no")
        .agg(F.min("transaction_date").alias("d"))
        .unionByName(inventory.groupBy("product_no").agg(F.min("valid_from").alias("d")))
        .groupBy("product_no")
        .agg(F.min("d").alias("first_observed_date"))
    )
    union = sales.select(*cols, "_batch_id").unionByName(inventory.select(*cols, "_batch_id"))
    product = (
        _dedupe_simple(union, ["product_no"])
        .withColumn("segment_code", F.split("product_segment", " ").getItem(0))
        .withColumn("segment_label", F.expr("substring(product_segment, length(split(product_segment, ' ')[0]) + 2)"))
        .withColumn("style_reference_code", F.split("product_description", " ").getItem(0))
        .join(first_seen, "product_no")
    )
    attrs = [
        "product_description",
        "style_reference_code",
        "segment_code",
        "segment_label",
        "product_subcategory",
        "product_category",
        "product_division",
        "supplier",
    ]
    return product.select("product_no", *attrs, "first_observed_date", "_batch_id").withColumn(
        "_record_hash", _hash(attrs)
    )


def _dedupe_simple(df: DataFrame, keys: list[str]) -> DataFrame:
    w = Window.partitionBy(*keys).orderBy(F.col("_batch_id").desc())
    return df.withColumn("_rn", F.row_number().over(w)).where("_rn = 1").drop("_rn")


def build_store(sales: DataFrame, inventory: DataFrame) -> DataFrame:
    fmt = inventory.groupBy("store").agg(F.max("store_type").alias("store_format"))
    span = sales.groupBy("store").agg(
        F.min("transaction_date").alias("first_sale_date"),
        F.max("transaction_date").alias("last_sale_date"),
        F.max("sales_channel").alias("sales_channel"),
    )
    stores = sales.select("store", "_batch_id").unionByName(inventory.select("store", "_batch_id"))
    out = _dedupe_simple(stores, ["store"]).join(fmt, "store", "left").join(span, "store", "left")
    return out.withColumn("_record_hash", _hash(["store_format", "sales_channel"]))


def run(spark: SparkSession, settings: Settings, manifest: dict) -> dict:
    batch_id = manifest["batch_id"]
    bronze_sales = delta_io.read(spark, settings, "bronze", "sales_raw").where(F.col("_batch_id") == batch_id)
    bronze_inv = delta_io.read(spark, settings, "bronze", "inventory_raw").where(F.col("_batch_id") == batch_id)

    sales, bad_sales = build_sales(bronze_sales)
    inventory, bad_inv = build_inventory(bronze_inv)
    out: dict = {"batch_id": batch_id}
    out["sales_line"] = delta_io.merge_upsert(
        spark, sales, delta_io.path(settings, "silver", "sales_line"), SALES_KEY, partition_by=["transaction_month"]
    )
    out["inventory_state"] = delta_io.merge_upsert(
        spark, inventory, delta_io.path(settings, "silver", "inventory_state"), INVENTORY_KEY
    )

    all_sales = delta_io.read(spark, settings, "silver", "sales_line")
    all_inv = delta_io.read(spark, settings, "silver", "inventory_state")
    out["product"] = delta_io.merge_upsert(
        spark, build_product(all_sales, all_inv), delta_io.path(settings, "silver", "product"), ["product_no"]
    )
    out["store"] = delta_io.merge_upsert(
        spark, build_store(all_sales, all_inv), delta_io.path(settings, "silver", "store"), ["store"]
    )

    quarantine = bad_sales.unionByName(bad_inv)
    q_path = delta_io.path(settings, "silver", "quarantine")
    delta_io.overwrite(quarantine, q_path, replace_where=f"_batch_id = '{batch_id}'")
    out["quarantine_rows"] = quarantine.count()

    counts = {
        t: delta_io.read(spark, settings, "silver", t).count()
        for t in ("sales_line", "inventory_state", "product", "store")
    }
    out["row_counts"] = counts
    log(
        LOGGER,
        "Silver tables merged",
        batch_id=batch_id,
        counts=counts,
        quarantine=out["quarantine_rows"],
        merges={k: v for k, v in out.items() if isinstance(v, dict) and "operation" in v},
    )
    return out
