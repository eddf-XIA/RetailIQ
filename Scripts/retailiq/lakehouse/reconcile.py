"""Cross-layer reconciliation: source -> PostgreSQL -> Bronze -> Silver -> Gold.

Each metric is computed separately in every layer and compared with the expected value
(the source file profile). Results go to Delta ``ops/reconciliation`` (shown on the
dashboard's monitoring page) and to ``<reports_dir>/reconciliation/reconciliation.md``.
PostgreSQL is checked when reachable. In the Dataproc profile the OLTP database is
loaded by a separate Cloud Run job, and its checks are reported as ``NOT_CHECKED``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from retailiq.config import Settings
from retailiq.lakehouse import delta_io
from retailiq.logging_utils import get_logger, log

LOGGER = get_logger("reconcile")
TOLERANCE = 0.01  # currency rounding tolerance for summed amounts


def _postgres_metrics(settings: Settings) -> dict | None:
    try:
        from retailiq.oltp.load import connect

        with connect(settings) as conn:
            s = conn.execute("""SELECT count(*), sum(qty_sold), sum(sales_amount), sum(cogs),
                                       count(*) FILTER (WHERE is_return)
                                FROM retail.sales_line""").fetchone()
            i = conn.execute("""SELECT count(*), sum(qty_on_hand), count(*) FILTER (WHERE valid_to IS NULL),
                                       count(*) FILTER (WHERE qty_on_hand < 0)
                                FROM retail.inventory_state""").fetchone()
            p = conn.execute("SELECT count(*) FROM retail.product").fetchone()[0]
            st = conn.execute("SELECT count(*) FROM retail.store").fetchone()[0]
        return {
            "sales_rows": s[0],
            "net_units": float(s[1]),
            "net_sales": float(s[2]),
            "net_cogs": float(s[3]),
            "return_lines": s[4],
            "inventory_rows": i[0],
            "sum_qty_on_hand": float(i[1]),
            "open_intervals": i[2],
            "negative_on_hand_rows": i[3],
            "products": p,
            "stores": st,
        }
    except Exception as exc:  # noqa: BLE001 - absence of the OLTP store is reported, not fatal
        log(LOGGER, "PostgreSQL not reachable for reconciliation", error=str(exc)[:200])
        return None


def run(spark: SparkSession, settings: Settings, manifest: dict) -> dict:
    profile = json.loads(Path(settings.local_reports_dir, "profiling", "data_profile.json").read_text(encoding="utf-8"))
    ss, inv = profile["sales_semantics"], profile["inventory_semantics"]
    rows_src = {f["entity"]: f["data_rows"] for f in manifest["files"]}
    expected = {
        "sales_rows": rows_src["sales"],
        "inventory_rows": rows_src["inventory"],
        "net_units": ss["net_units"],
        "net_sales": ss["net_sales_amount"],
        "net_cogs": ss["net_cogs"],
        "return_lines": ss["return_lines"],
        "open_intervals": inv["open_interval_rows"],
        "negative_on_hand_rows": inv["negative_on_hand_rows"],
        "products": profile["integrity"]["products_sales"],
        "stores": profile["integrity"]["stores_sales"],
        "gross_units": ss["gross_units"],
    }
    batch = manifest["batch_id"]
    rd = lambda layer, t: delta_io.read(spark, settings, layer, t)  # noqa: E731

    layers: dict[str, dict] = {}
    pg = _postgres_metrics(settings)
    if pg:
        layers["postgres"] = pg

    b_s = rd("bronze", "sales_raw").where(F.col("_batch_id") == batch)
    b_i = rd("bronze", "inventory_raw").where(F.col("_batch_id") == batch)
    bs = b_s.agg(
        F.count("*"),
        F.sum(F.col("qty_sold").cast("double")),
        F.sum(F.col("sales_amount").cast("decimal(18,4)")),
        F.sum(F.col("cogs").cast("decimal(18,4)")),
        F.sum((F.col("is_return") == "1").cast("int")),
    ).collect()[0]
    bi = b_i.agg(
        F.count("*"),
        F.sum((F.col("end_date") == "9999-12-31").cast("int")),
        F.sum((F.col("qty_on_hand").cast("int") < 0).cast("int")),
    ).collect()[0]
    layers["bronze"] = {
        "sales_rows": bs[0],
        "net_units": float(bs[1]),
        "net_sales": float(bs[2]),
        "net_cogs": float(bs[3]),
        "return_lines": bs[4],
        "inventory_rows": bi[0],
        "open_intervals": bi[1],
        "negative_on_hand_rows": bi[2],
    }

    s_s = rd("silver", "sales_line")
    s_i = rd("silver", "inventory_state")
    ss_ = s_s.agg(
        F.count("*"),
        F.sum("qty_sold"),
        F.sum("sales_amount"),
        F.sum("cogs"),
        F.sum(F.col("is_return").cast("int")),
        F.sum("gross_units"),
    ).collect()[0]
    si = s_i.agg(
        F.count("*"), F.sum(F.col("is_open_interval").cast("int")), F.sum(F.col("is_negative_on_hand").cast("int"))
    ).collect()[0]
    layers["silver"] = {
        "sales_rows": ss_[0],
        "net_units": float(ss_[1]),
        "net_sales": float(ss_[2]),
        "net_cogs": float(ss_[3]),
        "return_lines": ss_[4],
        "gross_units": float(ss_[5]),
        "inventory_rows": si[0],
        "open_intervals": si[1],
        "negative_on_hand_rows": si[2],
        "products": rd("silver", "product").count(),
        "stores": rd("silver", "store").count(),
    }

    f = (
        rd("gold", "fact_sales_line")
        .agg(
            F.count("*"),
            F.sum("net_units"),
            F.sum("sales_amount"),
            F.sum("cogs"),
            F.sum(F.col("is_return").cast("int")),
            F.sum("gross_units"),
        )
        .collect()[0]
    )
    wk = rd("gold", "mart_store_division_weekly").agg(F.sum("gross_units"), F.sum("net_sales")).collect()[0]
    layers["gold"] = {
        "sales_rows": f[0],
        "net_units": float(f[1]),
        "net_sales": float(f[2]),
        "net_cogs": float(f[3]),
        "return_lines": f[4],
        "gross_units": float(f[5]),
        "products": rd("gold", "dim_product").where("is_current").count(),
        "stores": rd("gold", "dim_store").where("is_current").count(),
    }
    layers["gold_weekly_mart"] = {"gross_units": float(wk[0]), "net_sales": float(wk[1])}

    # Daily snapshot expansion must equal the summed interval lengths bounded at the data end date.
    data_end = s_s.agg(F.max("transaction_date")).collect()[0][0]
    expected_days = (
        s_i.where(F.col("valid_from") <= F.lit(data_end))
        .select(F.sum(F.datediff(F.least(F.coalesce("valid_to", F.lit(data_end)), F.lit(data_end)), "valid_from") + 1))
        .collect()[0][0]
    )
    layers["gold_inventory_daily"] = {"snapshot_rows": rd("gold", "fact_inventory_daily").count()}
    expected["snapshot_rows"] = int(expected_days)

    results = []
    now = datetime.now(UTC).replace(tzinfo=None)
    for layer, metrics in layers.items():
        for metric, value in metrics.items():
            exp = expected.get(metric)
            if exp is None:
                continue
            ok = abs(float(value) - float(exp)) <= (TOLERANCE if isinstance(exp, float) else 0)
            results.append(
                {
                    "batch_id": batch,
                    "layer": layer,
                    "metric": metric,
                    "value": float(value),
                    "expected": float(exp),
                    "difference": float(value) - float(exp),
                    "status": "PASS" if ok else "FAIL",
                    "checked_at": now,
                }
            )
    if not pg:
        results.append(
            {
                "batch_id": batch,
                "layer": "postgres",
                "metric": "all",
                "value": None,
                "expected": None,
                "difference": None,
                "status": "NOT_CHECKED",
                "checked_at": now,
            }
        )

    df = spark.createDataFrame(
        results,
        "batch_id string, layer string, metric string, value double, expected double, "
        "difference double, status string, checked_at timestamp",
    )
    delta_io.overwrite(df, delta_io.path(settings, "ops", "reconciliation"), replace_schema=True)
    out_dir = Path(settings.local_reports_dir, "reconciliation")
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Cross-layer reconciliation",
        "",
        f"Batch `{batch}`. Expected values come from the profile of the landed source files.",
        "Each layer is measured independently. Currency sums use a tolerance of 0.01.",
        "",
        "| Layer | Metric | Value | Expected | Difference | Status |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for r in results:
        fmt = lambda v: "" if v is None else f"{v:,.2f}"  # noqa: E731
        lines.append(
            f"| {r['layer']} | {r['metric']} | {fmt(r['value'])} | {fmt(r['expected'])} | "
            f"{fmt(r['difference'])} | **{r['status']}** |"
        )
    (out_dir / "reconciliation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    failed = [r for r in results if r["status"] == "FAIL"]
    summary = {"checks": len(results), "failed": len(failed), "postgres_checked": bool(pg)}
    log(LOGGER, "Reconciliation complete", **summary)
    if failed:
        raise RuntimeError(f"Reconciliation failures: {[(r['layer'], r['metric']) for r in failed]}")
    return summary
