"""Integration tests: the pipeline on the fixture files with real Spark + Delta Lake.

Runs acquire -> profile -> lakehouse -> forecast -> reconcile into a temporary Lakehouse,
then checks layer contents, idempotency, SCD Type 2 behavior, quarantine routing and the
dashboard queries on the resulting Gold tables.
"""

from __future__ import annotations

import pandas as pd
import pytest

pytestmark = pytest.mark.spark


@pytest.fixture(scope="module")
def built(fixture_env):
    from retailiq import pipeline
    from retailiq.config import load_settings

    steps = ["acquire", "profile", "lakehouse", "forecast", "reconcile", "eda"]
    pipeline.run(steps)
    return load_settings()


@pytest.fixture(scope="module")
def spark(built):
    from retailiq.lakehouse.spark_session import get_spark

    session = get_spark(built)
    yield session
    session.stop()


def _count(spark, settings, layer, table):
    from retailiq.lakehouse import delta_io

    return delta_io.read(spark, settings, layer, table).count()


def test_layers_have_expected_counts(built, spark):
    from retailiq.ingest.acquire import read_landing_manifest

    rows = {f["entity"]: f["data_rows"] for f in read_landing_manifest(built)["files"]}
    assert _count(spark, built, "bronze", "sales_raw") == rows["sales"]
    assert _count(spark, built, "silver", "sales_line") == rows["sales"]
    assert _count(spark, built, "gold", "fact_sales_line") == rows["sales"]
    assert _count(spark, built, "silver", "inventory_state") == rows["inventory"]
    assert _count(spark, built, "silver", "quarantine") == 0
    assert _count(spark, built, "gold", "dim_store") == 3


def test_reconciliation_passes(built, spark):
    from retailiq.lakehouse import delta_io

    rec = delta_io.read(spark, built, "ops", "reconciliation").toPandas()
    assert (rec["status"] != "FAIL").all()
    assert (rec["status"] == "PASS").sum() >= 20


def test_rerun_is_idempotent(built, spark):
    from retailiq.ingest.acquire import read_landing_manifest
    from retailiq.lakehouse import bronze, silver

    manifest = read_landing_manifest(built)
    before = {t: _count(spark, built, "silver", t) for t in ("sales_line", "inventory_state", "product", "store")}
    bronze.run(spark, built, manifest)
    out = silver.run(spark, built, manifest)
    for table in ("sales_line", "inventory_state", "product", "store"):
        assert out[table]["inserted"] == 0 and out[table]["updated"] == 0
    assert {t: _count(spark, built, "silver", t) for t in before} == before
    assert _count(spark, built, "bronze", "sales_raw") == manifest["files"][0]["data_rows"]


def test_scd2_closes_and_opens_versions(built, spark, tmp_path):
    from datetime import date

    from pyspark.sql import functions as F
    from retailiq.lakehouse import gold

    path = str(tmp_path / "dim_test").replace("\\", "/")
    base = spark.createDataFrame(
        [("P1", "red", date(2025, 6, 1), "h1"), ("P2", "blue", date(2025, 6, 1), "h2")],
        "product_no string, colour string, first_observed_date date, attr_hash string",
    )
    gold.scd2_merge(spark, path, base, "product_no", ["colour"], date(2025, 6, 1))
    changed = spark.createDataFrame(
        [
            ("P1", "green", date(2025, 6, 1), "h1b"),
            ("P2", "blue", date(2025, 6, 1), "h2"),
            ("P3", "black", date(2026, 1, 5), "h3"),
        ],
        "product_no string, colour string, first_observed_date date, attr_hash string",
    )
    res = gold.scd2_merge(spark, path, changed, "product_no", ["colour"], date(2026, 1, 1))
    assert res == {"operation": "MERGE", "new_keys": 1, "changed_keys": 1}
    dim = spark.read.format("delta").load(path)
    p1 = dim.where(F.col("product_no") == "P1").orderBy("effective_from").collect()
    assert [r.colour for r in p1] == ["red", "green"]
    assert p1[0].effective_to == date(2025, 12, 31) and not p1[0].is_current and p1[1].is_current
    assert dim.where("is_current").count() == 3
    again = gold.scd2_merge(spark, path, changed, "product_no", ["colour"], date(2026, 1, 1))
    assert again["changed_keys"] == 0 and dim.count() == 4


def test_quarantine_routes_rule_failures(spark):

    from retailiq.lakehouse import silver
    from retailiq.quality.contracts import CONTRACTS

    cols = [c.name for c in CONTRACTS["sales"]]
    good = [
        "2025-06-02",
        "Full Price",
        "0",
        "",
        "Vendor 0001",
        "PROD-100001",
        "d",
        "Div",
        "Cat",
        "Sub",
        "SEG-500001 x",
        "STR-1000",
        "Channel Alpha",
        "1.0000",
        "10.0000",
        "5.0000",
        "1",
    ]
    bad_sign = good.copy()
    bad_sign[2] = "1"  # return with positive quantity
    bad_date = good.copy()
    bad_date[0] = "not-a-date"
    rows = [(*r, "b1", "f.csv", i + 1) for i, r in enumerate([good, bad_sign, bad_date])]
    df = spark.createDataFrame(rows, [*cols, "_batch_id", "_source_file", "_source_row_number"]).withColumn(
        "_ingested_at", __import__("pyspark.sql.functions", fromlist=["x"]).current_timestamp()
    )
    valid, quarantined = silver.build_sales(df)
    assert valid.count() == 1
    q = {r.failed_rules for r in quarantined.collect()}
    assert any("return_sign" in r for r in q) and any("date_parse" in r for r in q)


def test_features_are_backward_looking(built, spark):
    from retailiq.lakehouse import delta_io

    w = delta_io.read(spark, built, "gold", "mart_store_division_weekly").toPandas()
    f = delta_io.read(spark, built, "gold", "feature_store_division_weekly").toPandas()
    w = w[w["is_complete_week"]].sort_values("week_start")
    s = f.iloc[len(f) // 2]
    series = w[(w["store"] == s["store"]) & (w["division"] == s["division"])].set_index("week_start")["gross_units"]
    origin = pd.Timestamp(s["origin_week"])
    series.index = pd.to_datetime(series.index)
    assert s["units_lag_0"] == series.loc[origin]
    assert s["units_roll_mean_4"] == pytest.approx(series.loc[:origin].tail(4).mean())
    nxt = origin + pd.Timedelta(weeks=1)
    if nxt in series.index:
        assert s["y_lead_1"] == series.loc[nxt]


def test_forecast_outputs_and_dashboard_queries(built):
    from retailiq_bi import data
    from retailiq_bi import queries as Q

    con = data.connect(built.lakehouse_root)
    assert not {"fact_sales_line", "forecast_future", "mart_replenishment_store_division"} & set(
        data.missing_tables(con)
    )
    k = Q.sales_kpis(con, Q.Filters())
    assert k["gross_units"] > 0 and 0 < k["gross_margin_pct"] < 1
    fut = Q.forecast_forward(con, Q.Filters())
    assert list(fut["horizon"]) == [1, 2, 3, 4] and (fut["forecast"] >= 0).all()
    assert Q.champion(con) in {
        "naive_last_week",
        "moving_avg_4w",
        "moving_avg_8w",
        "hgb_demand_calendar",
        "hgb_demand_calendar_inventory",
    }
    assert len(Q.dq_checks(con)) >= 30 and len(Q.reconciliation(con)) > 0
