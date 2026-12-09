"""Gold layer: dimensional model, forecasting features and planning marts.

Star schema (grain in brackets):

``dim_date``              [calendar day] US holidays/retail events, planned closures, seasons
``dim_store``             [store version] SCD Type 2 (effective_from / effective_to / is_current)
``dim_product``           [SKU version]   SCD Type 2 over description, hierarchy and supplier
``dim_price_status``      [price status]  shared by sales and inventory
``fact_sales_line``       [source sales line] atomic transaction fact; partitioned by sales_month
``fact_inventory_daily``  [store x SKU x day with a recorded on-hand state] periodic snapshot,
                          expanded from validity intervals and bounded at the data end date;
                          partitioned by snapshot_month

Analytical tables:

``mart_store_division_weekly``    [store x division x Monday-start week] complete zero-filled grid of
                                  sales, returns, price mix, end-of-week inventory and sell-through events
``feature_store_division_weekly`` [store x division x origin week] leakage-safe lag/rolling features
                                  known at the end of the origin week, plus targets y_lead_1..4
``mart_inventory_risk_store_sku`` [store x SKU as of the data end date] on hand, recent sell-through,
                                  weeks of cover and a rule-based risk tier (decision support)
``ops_dq_results``                data-quality catalog of the batch (for monitoring)

Dimensions use deterministic surrogate keys (xxhash64 of natural key + effective_from), so
rebuilds are reproducible. Facts use partition-scoped overwrites, which are idempotent.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from retailiq.config import Settings
from retailiq.lakehouse import calendar, delta_io
from retailiq.logging_utils import get_logger, log

LOGGER = get_logger("gold")
FORECAST_HORIZON_WEEKS = 4
OPEN_END = F.lit("9999-12-31").cast("date")


# ----------------------------------------------------------------------------- SCD Type 2
def scd2_merge(
    spark: SparkSession, table_path: str, incoming: DataFrame, key: str, attrs: list[str], change_effective_date: date
) -> dict:
    """Maintain an SCD Type 2 dimension.

    ``incoming`` has the natural key, tracked attributes, ``first_observed_date`` and
    ``attr_hash``. New keys open a version effective from their first observation. A key
    whose ``attr_hash`` changed has its current version closed on the day before
    ``change_effective_date``, and a new current version is inserted.
    """
    surrogate = f"{key.replace('_code', '').replace('_no', '')}_key"

    def versioned(df: DataFrame, eff: F.Column) -> DataFrame:
        return (
            df.withColumn("effective_from", eff)
            .withColumn("effective_to", F.lit(None).cast("date"))
            .withColumn("is_current", F.lit(True))
            .withColumn(surrogate, F.xxhash64(F.col(key), F.col("effective_from")))
            .select(surrogate, key, *attrs, "effective_from", "effective_to", "is_current", "attr_hash")
        )

    if not delta_io.exists(spark, table_path):
        first = versioned(incoming, F.col("first_observed_date"))
        first.write.format("delta").mode("overwrite").save(table_path)
        return {"operation": "CREATE", "versions": first.count(), "changed_keys": 0}

    target = DeltaTable.forPath(spark, table_path)
    current = target.toDF().where("is_current").select(key, F.col("attr_hash").alias("current_hash"))
    joined = incoming.join(current, key, "left")
    new_keys = joined.where(F.col("current_hash").isNull()).drop("current_hash")
    changed = joined.where(F.col("current_hash").isNotNull() & (F.col("current_hash") != F.col("attr_hash"))).drop(
        "current_hash"
    )
    # The staged rows are derived from the target itself, so materialise them (and the change
    # counts) before the MERGE rewrites the target. Lazy evaluation would otherwise re-read
    # the post-merge table.
    new_keys = new_keys.localCheckpoint(eager=True)
    changed = changed.localCheckpoint(eager=True)
    n_new, n_changed = new_keys.count(), changed.count()
    staged = (
        versioned(new_keys, F.col("first_observed_date"))
        .unionByName(versioned(changed, F.lit(change_effective_date)))
        .withColumn("merge_key", F.lit(None).cast("string"))
        .unionByName(versioned(changed, F.lit(change_effective_date)).withColumn("merge_key", F.col(key)))
    )
    (
        target.alias("t")
        .merge(staged.alias("s"), f"t.{key} = s.merge_key AND t.is_current")
        .whenMatchedUpdate(
            condition="t.attr_hash <> s.attr_hash",
            set={"is_current": "false", "effective_to": "date_sub(s.effective_from, 1)"},
        )
        .whenNotMatchedInsert(
            condition="s.merge_key IS NULL", values={c: f"s.{c}" for c in staged.columns if c != "merge_key"}
        )
        .execute()
    )
    return {"operation": "MERGE", "new_keys": n_new, "changed_keys": n_changed}


def point_in_time(fact: DataFrame, dim: DataFrame, key: str, surrogate: str, date_col: str) -> DataFrame:
    """Attach the surrogate key of the dimension version valid on the fact date."""
    d = dim.select(F.col(key).alias("_k"), surrogate, "effective_from", "effective_to")
    cond = (
        (fact[key] == d["_k"])
        & (fact[date_col] >= d["effective_from"])
        & (fact[date_col] <= F.coalesce(d["effective_to"], OPEN_END))
    )
    return fact.join(F.broadcast(d), cond, "left").drop("_k", "effective_from", "effective_to")


# ----------------------------------------------------------------------------- dimensions
def build_dim_date(spark: SparkSession, sales: DataFrame, data_end: date) -> DataFrame:
    bounds = sales.agg(F.min("transaction_date").alias("lo")).collect()[0]
    start = bounds["lo"] - timedelta(days=bounds["lo"].weekday())  # Monday of first week
    end = data_end + timedelta(weeks=FORECAST_HORIZON_WEEKS + 1)  # room for forward forecasts
    observed = {r[0] for r in sales.select("transaction_date").distinct().collect()}
    pdf = calendar.build_dim_date(start, end, observed, coverage_start=bounds["lo"], coverage_end=data_end)
    schema = (
        "date_key int, calendar_date date, day_of_week int, day_name string, is_weekend boolean, "
        "week_start date, iso_year int, iso_week int, month int, month_name string, quarter int, year int, "
        "year_month string, holiday_name string, is_holiday_or_event boolean, is_planned_closure boolean, "
        "is_back_to_school boolean, is_holiday_peak boolean, has_observed_sales boolean, "
        "is_in_data_coverage boolean"
    )
    records = [
        tuple(None if pd.isna(v) else v for v in row) for row in pdf.astype(object).itertuples(index=False, name=None)
    ]
    return spark.createDataFrame(records, schema)


def build_dim_price_status(spark: SparkSession) -> DataFrame:
    rows = [
        (1, "Full Price", False, 0),
        (2, "Promo", True, 1),
        (3, "Markdown Tier 1", True, 2),
        (4, "Markdown Tier 2", True, 3),
        (5, "Clearance", True, 4),
    ]
    return spark.createDataFrame(
        rows, "price_status_key int, price_status string, is_discounted boolean, discount_rank int"
    )


# ----------------------------------------------------------------------------- facts
def build_fact_sales(sales: DataFrame, dim_store: DataFrame, dim_product: DataFrame, dim_price: DataFrame) -> DataFrame:
    f = point_in_time(
        sales, dim_store.withColumnRenamed("store_code", "store"), "store", "store_key", "transaction_date"
    )
    f = point_in_time(f, dim_product, "product_no", "product_key", "transaction_date")
    f = f.join(
        F.broadcast(dim_price.select("price_status_key", F.col("price_status").alias("sales_type"))),
        "sales_type",
        "left",
    )
    return f.select(
        F.date_format("transaction_date", "yyyyMMdd").cast("int").alias("date_key"),
        "transaction_date",
        "store_key",
        "product_key",
        "price_status_key",
        "is_return",
        F.col("qty_sold").alias("net_units"),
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
        F.col("store").alias("store_code"),
        "product_no",
        "sales_type",
        F.col("transaction_month").alias("sales_month"),
        "_batch_id",
    )


def build_fact_inventory_daily(
    inventory: DataFrame, dim_store: DataFrame, dim_product: DataFrame, dim_price: DataFrame, data_end: date
) -> DataFrame:
    end = F.least(F.coalesce(F.col("valid_to"), F.lit(data_end)), F.lit(data_end))
    states = inventory.where(F.col("valid_from") <= F.lit(data_end)).withColumn(
        "snapshot_date", F.explode(F.sequence(F.col("valid_from"), end))
    )
    f = point_in_time(states, dim_store.withColumnRenamed("store_code", "store"), "store", "store_key", "snapshot_date")
    f = point_in_time(f, dim_product, "product_no", "product_key", "snapshot_date")
    f = f.join(
        F.broadcast(dim_price.select("price_status_key", F.col("price_status").alias("stock_status"))),
        "stock_status",
        "left",
    )
    return f.select(
        F.date_format("snapshot_date", "yyyyMMdd").cast("int").alias("date_key"),
        "snapshot_date",
        "store_key",
        "product_key",
        "price_status_key",
        F.col("qty_on_hand").alias("on_hand_units"),
        "available_units",
        "is_negative_on_hand",
        (F.col("available_units") * F.coalesce(F.col("unit_selling_price"), F.lit(0)))
        .cast("decimal(14,4)")
        .alias("available_retail_value"),
        F.col("store").alias("store_code"),
        "product_no",
        "product_division",
        "is_discounted_status",
        F.date_format("snapshot_date", "yyyy-MM").alias("snapshot_month"),
    )


# ----------------------------------------------------------------------------- marts
def build_weekly_mart(
    spark: SparkSession,
    sales: DataFrame,
    inv_daily: DataFrame,
    inventory: DataFrame,
    dim_date: DataFrame,
    data_end: date,
) -> DataFrame:
    week = F.date_trunc("week", F.col("transaction_date")).cast("date")
    s = (
        sales.withColumn("week_start", week)
        .groupBy("store", F.col("product_division").alias("division"), "week_start")
        .agg(
            F.sum("gross_units").alias("gross_units"),
            F.sum("return_units").alias("return_units"),
            F.sum("qty_sold").alias("net_units"),
            F.sum("sales_amount").alias("net_sales"),
            F.sum("cogs").alias("net_cogs"),
            F.sum(F.when(F.col("is_discounted"), F.col("gross_units")).otherwise(0)).alias("discounted_units"),
            F.sum(F.when(~F.col("is_return"), F.col("sales_amount")).otherwise(0)).alias("gross_sales"),
            F.countDistinct(F.when(F.col("gross_units") > 0, F.col("product_no"))).alias("skus_sold"),
        )
    )

    weeks = (
        dim_date.where("is_in_data_coverage")
        .groupBy("week_start")
        .agg(F.count("*").alias("days_in_data"), F.sum(F.col("has_observed_sales").cast("int")).alias("trading_days"))
    )
    series = s.select("store", "division").distinct()
    grid = series.crossJoin(weeks)

    # End-of-week (Sunday, or the data end date for the trailing partial week) inventory position.
    eow = (
        inv_daily.withColumn("week_start", F.date_trunc("week", "snapshot_date").cast("date"))
        .withColumn("eow_date", F.least(F.date_add("week_start", 6), F.lit(data_end)))
        .where(F.col("snapshot_date") == F.col("eow_date"))
        .groupBy(F.col("store_code").alias("store"), F.col("product_division").alias("division"), "week_start")
        .agg(
            F.sum("available_units").alias("eow_available_units"),
            F.sum(F.when(F.col("is_discounted_status"), F.col("available_units")).otherwise(0)).alias(
                "eow_discounted_units"
            ),
            F.sum("available_retail_value").alias("eow_available_retail_value"),
            F.countDistinct(F.when(F.col("available_units") > 0, F.col("product_no"))).alias("eow_skus_in_stock"),
            F.sum(F.when(F.col("on_hand_units") < 0, 1).otherwise(0)).alias("eow_negative_states"),
        )
    )

    # Sell-through events: a positive on-hand state followed by no recorded state the next day.
    w = Window.partitionBy("store", "product_no", "sales_channel").orderBy("valid_from")
    nxt = inventory.withColumn("next_from", F.lead("valid_from").over(w))
    events = (
        nxt.where(
            (F.col("qty_on_hand") > 0)
            & F.col("valid_to").isNotNull()
            & (F.col("valid_to") < F.lit(data_end))
            & (F.col("next_from").isNull() | (F.col("next_from") > F.date_add("valid_to", 1)))
        )
        .withColumn("event_date", F.date_add("valid_to", 1))
        .withColumn("week_start", F.date_trunc("week", "event_date").cast("date"))
        .groupBy("store", F.col("product_division").alias("division"), "week_start")
        .agg(F.count("*").alias("sellout_events"))
    )

    m = (
        grid.join(s, ["store", "division", "week_start"], "left")
        .join(eow, ["store", "division", "week_start"], "left")
        .join(events, ["store", "division", "week_start"], "left")
    )
    zero_cols = [
        "gross_units",
        "return_units",
        "net_units",
        "discounted_units",
        "skus_sold",
        "sellout_events",
        "eow_available_units",
        "eow_discounted_units",
        "eow_skus_in_stock",
        "eow_negative_states",
    ]
    for c in zero_cols:
        m = m.withColumn(c, F.coalesce(F.col(c), F.lit(0)).cast("long"))
    for c in ["net_sales", "net_cogs", "gross_sales", "eow_available_retail_value"]:
        m = m.withColumn(c, F.coalesce(F.col(c), F.lit(0)).cast("decimal(16,4)"))
    return (
        m.withColumn("is_complete_week", F.col("days_in_data") == 7)
        .withColumn(
            "discounted_unit_share", F.when(F.col("gross_units") > 0, F.col("discounted_units") / F.col("gross_units"))
        )
        .withColumn(
            "avg_gross_unit_price",
            F.when(F.col("gross_units") > 0, F.col("gross_sales") / F.col("gross_units")).cast("double"),
        )
        .withColumn(
            "eow_discounted_share",
            F.when(F.col("eow_available_units") > 0, F.col("eow_discounted_units") / F.col("eow_available_units")),
        )
    )


def build_features(mart: DataFrame) -> DataFrame:
    """Features known at the END of origin week t; targets are gross units of weeks t+1..t+4.

    Every window looks backwards (lag / rowsBetween(-k, 0)), so no feature uses information
    after the origin week. Targets use lead(). Only complete weeks are used.
    """
    m = mart.where("is_complete_week")
    chain = m.groupBy("division", "week_start").agg(F.sum("gross_units").alias("chain_division_units"))
    store_tot = m.groupBy("store", "week_start").agg(F.sum("gross_units").alias("store_total_units"))
    m = m.join(chain, ["division", "week_start"]).join(store_tot, ["store", "week_start"])
    w = Window.partitionBy("store", "division").orderBy("week_start")
    y = F.col("gross_units").cast("double")
    out = m
    out = out.withColumn("units_lag_0", y)
    for k in range(1, 4):
        out = out.withColumn(f"units_lag_{k}", F.lag(y, k).over(w))
    out = (
        out.withColumn("units_roll_mean_4", F.avg(y).over(w.rowsBetween(-3, 0)))
        .withColumn("units_roll_mean_8", F.avg(y).over(w.rowsBetween(-7, 0)))
        .withColumn("units_roll_std_8", F.stddev_samp(y).over(w.rowsBetween(-7, 0)))
        .withColumn("units_roll_max_8", F.max(y).over(w.rowsBetween(-7, 0)))
        .withColumn("chain_division_units_lag_0", F.col("chain_division_units").cast("double"))
        .withColumn("chain_division_roll_mean_4", F.avg("chain_division_units").over(w.rowsBetween(-3, 0)))
        .withColumn("store_total_units_lag_0", F.col("store_total_units").cast("double"))
        .withColumn("returns_lag_0", F.col("return_units").cast("double"))
        .withColumn("discounted_share_lag_0", F.col("discounted_unit_share"))
        .withColumn("avg_unit_price_lag_0", F.col("avg_gross_unit_price"))
        .withColumn("eow_available_units_lag_0", F.col("eow_available_units").cast("double"))
        .withColumn("eow_discounted_share_lag_0", F.col("eow_discounted_share"))
        .withColumn("eow_skus_in_stock_lag_0", F.col("eow_skus_in_stock").cast("double"))
        .withColumn("sellout_events_lag_0", F.col("sellout_events").cast("double"))
        .withColumn("weeks_of_history", F.row_number().over(w))
    )
    for h in range(1, FORECAST_HORIZON_WEEKS + 1):
        out = out.withColumn(f"y_lead_{h}", F.lead(y, h).over(w))
    feature_cols = [
        c
        for c in out.columns
        if c.endswith(("_lag_0", "_lag_1", "_lag_2", "_lag_3")) or c.startswith(("units_roll", "chain_division_roll"))
    ]
    return out.select(
        F.col("week_start").alias("origin_week"),
        "store",
        "division",
        "weeks_of_history",
        *sorted(set(feature_cols)),
        *[f"y_lead_{h}" for h in range(1, FORECAST_HORIZON_WEEKS + 1)],
    )


def build_inventory_risk(inventory: DataFrame, sales: DataFrame, product: DataFrame, data_end: date) -> DataFrame:
    """Current position per store-SKU and rule-based risk tier (decision support, not an outcome)."""
    pairs = inventory.groupBy("store", "product_no").agg(
        F.max(F.coalesce("valid_to", F.lit(data_end))).alias("last_state_date")
    )
    current = inventory.where(
        (F.col("valid_from") <= F.lit(data_end)) & (F.col("valid_to").isNull() | (F.col("valid_to") >= F.lit(data_end)))
    ).select(
        "store",
        "product_no",
        "qty_on_hand",
        "available_units",
        "stock_status",
        "unit_selling_price",
        F.col("valid_from").alias("state_since"),
    )
    s = sales.groupBy("store", "product_no").agg(
        F.sum(
            F.when(F.col("transaction_date") > F.date_sub(F.lit(data_end), 28), F.col("gross_units")).otherwise(0)
        ).alias("units_last_4w"),
        F.sum(
            F.when(F.col("transaction_date") > F.date_sub(F.lit(data_end), 56), F.col("gross_units")).otherwise(0)
        ).alias("units_last_8w"),
        F.max(F.when(F.col("gross_units") > 0, F.col("transaction_date"))).alias("last_sale_date"),
    )
    r = (
        pairs.join(current, ["store", "product_no"], "left")
        .join(s, ["store", "product_no"], "left")
        .join(
            product.select(
                "product_no", F.col("product_division").alias("division"), F.col("product_category").alias("category")
            ),
            "product_no",
            "left",
        )
    )
    r = (
        r.withColumn(
            "on_hand_source",
            F.when(F.col("qty_on_hand").isNotNull(), F.lit("recorded")).otherwise(F.lit("inferred_zero")),
        )
        .withColumn("qty_on_hand", F.coalesce("qty_on_hand", F.lit(0)))
        .withColumn("available_units", F.coalesce("available_units", F.lit(0)))
        .withColumn("units_last_4w", F.coalesce("units_last_4w", F.lit(0)))
        .withColumn("units_last_8w", F.coalesce("units_last_8w", F.lit(0)))
        .withColumn("weekly_rate_8w", F.col("units_last_8w") / 8.0)
        .withColumn(
            "weeks_of_cover", F.when(F.col("weekly_rate_8w") > 0, F.col("available_units") / F.col("weekly_rate_8w"))
        )
        .withColumn("days_since_last_sale", F.datediff(F.lit(data_end), "last_sale_date"))
        .withColumn(
            "available_retail_value",
            (F.col("available_units") * F.coalesce("unit_selling_price", F.lit(0))).cast("decimal(14,2)"),
        )
    )
    tier = (
        F.when(F.col("qty_on_hand") < 0, "Negative book stock")
        .when((F.col("available_units") <= 0) & (F.col("units_last_4w") > 0), "Out of stock - recent demand")
        .when(F.col("available_units") <= 0, "No stock - no recent demand")
        .when(F.col("units_last_8w") == 0, "No sales in 8 weeks")
        .when(F.col("weeks_of_cover") < 2, "Low cover (<2 wks)")
        .when(F.col("weeks_of_cover") > 26, "Excess cover (>26 wks)")
        .otherwise("Healthy")
    )
    return r.withColumn("risk_tier", tier).withColumn("as_of_date", F.lit(data_end))


def build_dq_results(spark: SparkSession, profile_stats: dict | None, batch_id: str) -> DataFrame | None:
    if not profile_stats:
        return None
    pdf = pd.DataFrame(profile_stats["checks"]).assign(batch_id=batch_id)
    return spark.createDataFrame(
        pdf[
            [
                "batch_id",
                "check_id",
                "entity",
                "dimension",
                "rule",
                "severity",
                "status",
                "failed_rows",
                "total_rows",
                "failed_pct",
                "handling",
            ]
        ]
    )


# ----------------------------------------------------------------------------- orchestration
def run(spark: SparkSession, settings: Settings, profile_stats: dict | None) -> dict:
    sales = delta_io.read(spark, settings, "silver", "sales_line")
    inventory = delta_io.read(spark, settings, "silver", "inventory_state")
    product = delta_io.read(spark, settings, "silver", "product")
    store = delta_io.read(spark, settings, "silver", "store")
    data_end = sales.agg(F.max("transaction_date")).collect()[0][0]
    batch_id = sales.agg(F.max("_batch_id")).collect()[0][0]
    out: dict = {"data_end_date": str(data_end)}
    p = lambda t: delta_io.path(settings, "gold", t)  # noqa: E731

    dim_date = build_dim_date(spark, sales, data_end)
    delta_io.overwrite(dim_date, p("dim_date"))
    delta_io.overwrite(build_dim_price_status(spark), p("dim_price_status"))

    store_first = (
        sales.groupBy("store")
        .agg(F.min("transaction_date").alias("a"))
        .unionByName(inventory.groupBy("store").agg(F.min("valid_from").alias("a")))
        .groupBy("store")
        .agg(F.min("a").alias("first_observed_date"))
    )
    store_in = (
        store.join(store_first, "store")
        .select(
            F.col("store").alias("store_code"),
            "store_format",
            "sales_channel",
            "first_sale_date",
            "last_sale_date",
            "first_observed_date",
        )
        .withColumn("attr_hash", F.sha2(F.concat_ws("||", "store_format", "sales_channel"), 256))
    )
    batch_start = sales.where(F.col("_batch_id") == batch_id).agg(F.min("transaction_date")).collect()[0][0]
    out["dim_store"] = scd2_merge(
        spark,
        p("dim_store"),
        store_in,
        "store_code",
        ["store_format", "sales_channel", "first_sale_date", "last_sale_date"],
        batch_start,
    )
    prod_attrs = [
        "product_description",
        "style_reference_code",
        "segment_code",
        "segment_label",
        "product_subcategory",
        "product_category",
        "product_division",
        "supplier",
    ]
    prod_in = product.select("product_no", *prod_attrs, "first_observed_date", F.col("_record_hash").alias("attr_hash"))
    out["dim_product"] = scd2_merge(spark, p("dim_product"), prod_in, "product_no", prod_attrs, batch_start)

    dim_store = delta_io.read(spark, settings, "gold", "dim_store")
    dim_product = delta_io.read(spark, settings, "gold", "dim_product")
    dim_price = delta_io.read(spark, settings, "gold", "dim_price_status")

    fact_sales = build_fact_sales(sales, dim_store, dim_product, dim_price)
    delta_io.overwrite(fact_sales, p("fact_sales_line"), partition_by=["sales_month"])

    inv_daily = build_fact_inventory_daily(inventory, dim_store, dim_product, dim_price, data_end)
    delta_io.overwrite(inv_daily, p("fact_inventory_daily"), partition_by=["snapshot_month"])
    inv_daily = delta_io.read(spark, settings, "gold", "fact_inventory_daily")

    dim_date = delta_io.read(spark, settings, "gold", "dim_date")
    weekly = build_weekly_mart(spark, sales, inv_daily, inventory, dim_date, data_end)
    delta_io.overwrite(weekly, p("mart_store_division_weekly"))
    weekly = delta_io.read(spark, settings, "gold", "mart_store_division_weekly")
    delta_io.overwrite(build_features(weekly), p("feature_store_division_weekly"))
    delta_io.overwrite(build_inventory_risk(inventory, sales, product, data_end), p("mart_inventory_risk_store_sku"))

    dq = build_dq_results(spark, profile_stats, batch_id)
    if dq is not None:
        delta_io.overwrite(dq, p("ops_dq_results"))

    tables = [
        "dim_date",
        "dim_store",
        "dim_product",
        "dim_price_status",
        "fact_sales_line",
        "fact_inventory_daily",
        "mart_store_division_weekly",
        "feature_store_division_weekly",
        "mart_inventory_risk_store_sku",
    ]
    out["row_counts"] = {t: delta_io.read(spark, settings, "gold", t).count() for t in tables}
    unmatched = fact_sales.where(
        F.col("store_key").isNull() | F.col("product_key").isNull() | F.col("price_status_key").isNull()
    ).count()
    if unmatched:
        raise RuntimeError(f"fact_sales_line has {unmatched} rows without a dimension key")
    log(LOGGER, "Gold tables written", counts=out["row_counts"], data_end=str(data_end))
    return out
