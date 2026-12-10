"""RetailIQ independent verification suite.

    python -m verification.verify_all [--env-file .local/postgres.env] [--skip-postgres]

Compares what the pipeline produced (PostgreSQL, Delta Bronze/Silver/Gold, forecasts and the
dashboard's queries) with reference values recomputed from the raw source files by
``verification.reference`` (standard library only). Delta tables are read with delta-rs
rather than Spark, and PostgreSQL is checked with independent SQL. Writes
``<reports>/validation/verification_report.md`` and ``.json``; exits 1 if any check fails.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pyarrow as pa
import yaml
from deltalake import DeltaTable
from retailiq.config import REPO_ROOT, load_settings
from retailiq.ingest.acquire import load_source_manifest, read_landing_manifest

from verification import reference as R

CENT = Decimal("0.01")

OVERLAP_SQL = """
SELECT count(*)
FROM retail.inventory_state a
JOIN retail.inventory_state b
  ON a.store_id = b.store_id AND a.product_id = b.product_id AND a.channel_id = b.channel_id
 AND a.inventory_state_id < b.inventory_state_id
 AND daterange(a.valid_from, a.valid_to, '[]') && daterange(b.valid_from, b.valid_to, '[]')
"""

PG_WEEKLY_SQL = """
SELECT st.store_code, d.division_name, date_trunc('week', sl.transaction_date)::date, sum(sl.qty_sold)
FROM retail.sales_line sl
JOIN retail.store st USING (store_id)
JOIN retail.product p USING (product_id)
JOIN retail.segment USING (segment_id)
JOIN retail.subcategory USING (subcategory_id)
JOIN retail.category USING (category_id)
JOIN retail.division d USING (division_id)
WHERE NOT sl.is_return
GROUP BY 1, 2, 3
"""


@dataclass
class Result:
    category: str
    check: str
    status: str  # PASS | FAIL | SKIP
    expected: str
    actual: str
    method: str


class Verifier:
    def __init__(self) -> None:
        self.results: list[Result] = []

    def check(self, category: str, check: str, expected, actual, method: str, ok: bool | None = None) -> None:
        if ok is None:
            ok = expected == actual
        self.results.append(
            Result(category, check, "PASS" if ok else "FAIL", str(expected)[:300], str(actual)[:300], method)
        )

    def skip(self, category: str, check: str, reason: str) -> None:
        self.results.append(Result(category, check, "SKIP", "", "", reason))


def _delta(settings, layer: str, table: str, columns: list[str] | None = None) -> pd.DataFrame:
    dt = DeltaTable(settings.lake_path(layer, table).replace("\\", "/"))
    return dt.to_pyarrow_dataset().to_table(columns=columns).to_pandas()


def _money(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT)


def run(skip_postgres: bool = False) -> int:
    settings = load_settings()
    v = Verifier()
    t0 = time.perf_counter()
    manifest = read_landing_manifest(settings)
    pinned = load_source_manifest()
    ref = R.build(manifest)
    ref_weekly = {k: x for k, x in ref.weekly_units.items() if x}  # cells with units sold

    # 1. Source file integrity ----------------------------------------------------------
    for f in pinned["files"]:
        v.check(
            "source integrity",
            f"{f['name']} SHA-256 = pinned contract",
            f["sha256"],
            ref.sha256[f["entity"]],
            "hashlib over the landed bytes vs source_manifest.yaml",
        )
        v.check(
            "source integrity",
            f"{f['name']} data rows = pinned contract",
            f["expected_rows"],
            ref.sales_rows if f["entity"] == "sales" else ref.inventory_rows,
            "csv module row count",
        )
    if os.environ.get("RETAILIQ_VERIFY_OFFLINE") != "1" and pinned["files"][0]["mendeley_file_id"] != "fixture":
        try:
            import requests

            listing = requests.get(pinned["dataset"]["api_files_url"], timeout=30).json()
            api = {i["filename"]: i["content_details"]["sha256_hash"] for i in listing}
            for f in pinned["files"]:
                v.check(
                    "source integrity",
                    f"{f['name']} SHA-256 = Mendeley API (live)",
                    api.get(f["name"]),
                    ref.sha256[f["entity"]],
                    "public-api/datasets/27x8mjm8k4/files",
                )
        except Exception as exc:  # noqa: BLE001
            v.skip("source integrity", "Mendeley API live hash comparison", f"API unreachable: {exc}")

    # 2. Row counts across layers --------------------------------------------------------
    counts = {
        "bronze.sales_raw": len(
            _delta(settings, "bronze", "sales_raw", ["_batch_id"]).query("_batch_id == @manifest['batch_id']")
        ),
        "silver.sales_line": len(_delta(settings, "silver", "sales_line", ["store"])),
        "gold.fact_sales_line": len(_delta(settings, "gold", "fact_sales_line", ["store_code"])),
    }
    for name, n in counts.items():
        v.check("row counts", f"{name} rows = source sales rows", ref.sales_rows, n, "delta-rs row count")
    inv_counts = {
        "bronze.inventory_raw": len(
            _delta(settings, "bronze", "inventory_raw", ["_batch_id"]).query("_batch_id == @manifest['batch_id']")
        ),
        "silver.inventory_state": len(_delta(settings, "silver", "inventory_state", ["store"])),
    }
    for name, n in inv_counts.items():
        v.check("row counts", f"{name} rows = source inventory rows", ref.inventory_rows, n, "delta-rs row count")
    v.check(
        "row counts",
        "gold.fact_inventory_daily rows = sum of interval days to data end",
        ref.snapshot_days,
        len(_delta(settings, "gold", "fact_inventory_daily", ["store_key"])),
        "interval lengths summed with datetime arithmetic",
    )

    # 3. Schema --------------------------------------------------------------------------
    def arrow_schema(layer: str, table: str) -> pa.Schema:
        return pa.schema(DeltaTable(settings.lake_path(layer, table).replace("\\", "/")).schema().to_arrow())

    bronze_cols = [c for c in arrow_schema("bronze", "sales_raw").names if not c.startswith("_")]
    normalised = [re.sub(r"[^a-z0-9]+", "_", h.lower()).strip("_") for h in ref.header["sales"]]
    # The data contract documents exactly one rename: "Reason of Return" -> return_reason.
    documented = {"reason_of_return": "return_reason"}
    v.check(
        "schema",
        "bronze.sales_raw columns map 1:1, in order, to the source header",
        [documented.get(c, c) for c in normalised],
        bronze_cols,
        "normalised header + the single documented contract rename",
    )
    types = {f.name: str(f.type) for f in arrow_schema("silver", "sales_line")}
    v.check(
        "schema",
        "silver.sales_line typed columns",
        {
            "transaction_date": "date32[day]",
            "qty_sold": "int32",
            "sales_amount": "decimal128(14, 4)",
            "is_return": "bool",
        },
        {k: types.get(k) for k in ("transaction_date", "qty_sold", "sales_amount", "is_return")},
        "Arrow schema of the Delta table",
    )

    # 4. Keys, nulls and duplicates ------------------------------------------------------
    s_sil = _delta(settings, "silver", "sales_line")
    i_sil = _delta(settings, "silver", "inventory_state")
    v.check(
        "duplicates",
        "source exact duplicates (sales, inventory)",
        (0, 0),
        (ref.exact_dup_sales, ref.exact_dup_inventory),
        "set of row tuples",
    )
    v.check(
        "duplicates",
        "silver.sales_line business-key duplicates",
        ref.bk_dup_sales,
        int(
            s_sil.duplicated(
                ["transaction_date", "store", "product_no", "sales_channel", "sales_type", "is_return"]
            ).sum()
        ),
        "pandas duplicated on the business key",
    )
    v.check(
        "duplicates",
        "silver.inventory_state business-key duplicates",
        ref.bk_dup_inventory,
        int(i_sil.duplicated(["store", "product_no", "sales_channel", "valid_from"]).sum()),
        "pandas duplicated on the business key",
    )
    v.check(
        "nulls",
        "silver return_reason NULLs = empty source values",
        ref.empty_return_reason,
        int(s_sil["return_reason"].isna().sum()),
        "empty-string count in raw text",
    )
    v.check(
        "nulls",
        "silver open intervals (valid_to NULL) = 9999-12-31 sentinels",
        ref.open_intervals,
        int(i_sil["valid_to"].isna().sum()),
        "sentinel count in raw text",
    )
    lineage = set(zip(s_sil["_batch_id"], s_sil["_source_row_number"], strict=True))
    v.check(
        "lineage",
        "every silver sales row traces to a distinct source row",
        ref.sales_rows,
        len(lineage),
        "(batch_id, source_row_number) pairs",
    )

    # 5. Aggregates ----------------------------------------------------------------------
    fact = _delta(settings, "gold", "fact_sales_line")
    v.check(
        "aggregates",
        "net sales (gold fact)",
        _money(ref.net_sales),
        _money(fact["sales_amount"].sum()),
        "Decimal sum of raw Sales Amount",
    )
    v.check("aggregates", "net COGS (gold fact)", _money(ref.net_cogs), _money(fact["cogs"].sum()), "Decimal sum")
    v.check(
        "aggregates",
        "gross / return / net units (gold fact)",
        (ref.gross_units, ref.return_units, ref.net_units),
        (int(fact["gross_units"].sum()), int(fact["return_units"].sum()), int(fact["net_units"].sum())),
        "integer sums by Is Return",
    )
    fm = fact.assign(m=pd.to_datetime(fact["transaction_date"]).dt.strftime("%Y-%m")).groupby("m")["sales_amount"].sum()
    v.check(
        "aggregates",
        "monthly net sales, all months (gold fact)",
        {k: _money(x) for k, x in sorted(ref.monthly_net_sales.items())},
        {k: _money(x) for k, x in fm.items()},
        "Decimal sums by calendar month",
    )
    wk = _delta(settings, "gold", "mart_store_division_weekly")
    wk_map = {
        (r.store, r.division, pd.Timestamp(r.week_start).date()): int(r.gross_units)
        for r in wk.itertuples()
        if r.gross_units
    }
    v.check(
        "aggregates",
        "store x division x week gross units, every cell (gold weekly mart)",
        len(ref_weekly),
        sum(1 for k, x in ref_weekly.items() if wk_map.get(k) == x),
        "dictionary aggregation of raw lines by Monday-start week",
    )
    v.check(
        "aggregates",
        "weekly mart has no non-zero cells missing from or extra to the source",
        len(ref_weekly),
        len(set(ref_weekly) & set(wk_map)),
        "key sets compared",
        ok=set(ref_weekly) == set(wk_map),
    )

    # 6. Join correctness ----------------------------------------------------------------
    link = R.linkage(ref)
    profile_path = Path(settings.local_reports_dir, "profiling", "data_profile.json")
    prof = json.loads(profile_path.read_text(encoding="utf-8"))["linkage"]
    v.check(
        "joins",
        "same-day interval matches (profiling) = bisect lookup",
        link["same_day"],
        prof["same_day_interval_match_rows"],
        "bisect over sorted intervals vs pandas merge_asof",
    )
    v.check(
        "joins",
        "same-or-previous-day matches (profiling) = bisect lookup",
        link["same_or_previous"],
        prof["same_or_previous_day_match_rows"],
        "bisect over sorted intervals vs pandas merge_asof",
    )
    joined = fact.merge(
        _delta(settings, "gold", "dim_product", ["product_key", "product_no"]),
        on="product_key",
        how="left",
        suffixes=("", "_dim"),
    )
    v.check(
        "joins",
        "fact -> dim_product join keeps grain and matches natural key",
        (len(fact), 0),
        (len(joined), int((joined["product_no"] != joined["product_no_dim"]).sum())),
        "pandas merge",
    )

    # 7. Bronze/Silver/Gold consistency + idempotency evidence -------------------------------
    tv = _delta(settings, "ops", "table_versions")
    stable = [
        t
        for t, g in tv.groupby(["layer", "table_name"])
        if t[0] in ("bronze", "silver") and g["row_count"].nunique() == 1
    ]
    bronze_silver = tv[tv["layer"].isin(["bronze", "silver"])]
    v.check(
        "idempotency",
        "bronze/silver row counts identical across all recorded pipeline runs",
        bronze_silver.groupby(["layer", "table_name"]).ngroups,
        len(stable),
        "ops.table_versions history (one row per table per run)",
    )
    runs = _delta(settings, "ops", "pipeline_runs")
    v.check(
        "idempotency",
        "at least two completed lakehouse runs recorded",
        True,
        int(((runs["status"] == "completed") & runs["steps"].str.contains("lakehouse")).sum()) >= 2,
        "ops.pipeline_runs",
        ok=int(((runs["status"] == "completed") & runs["steps"].str.contains("lakehouse")).sum()) >= 2,
    )

    # 8. Forecast leakage and evaluation ---------------------------------------------------
    bt = _delta(settings, "gold", "forecast_backtest")
    leak = int((pd.to_datetime(bt["train_max_target_week"]) > pd.to_datetime(bt["origin_week"])).sum())
    v.check(
        "forecast",
        "no backtest model trained on targets after its origin",
        0,
        leak,
        "train_max_target_week <= origin_week for every forecast",
    )
    horizon_ok = int(
        (
            pd.to_datetime(bt["target_week"]) - pd.to_datetime(bt["origin_week"])
            == pd.to_timedelta(bt["horizon"] * 7, unit="D")
        ).sum()
    )
    v.check("forecast", "target week = origin + 7 x horizon", len(bt), horizon_ok, "date arithmetic")
    actual_ok = sum(
        1
        for r in bt.itertuples()
        if ref.weekly_units.get((r.store, r.division, pd.Timestamp(r.target_week).date()), 0) == r.actual
    )
    v.check(
        "forecast",
        "backtest actuals = raw weekly gross units",
        len(bt),
        actual_ok,
        "dictionary aggregation of raw lines",
    )
    feats = _delta(settings, "gold", "feature_store_division_weekly")
    sample = feats.sample(min(400, len(feats)), random_state=7)
    lag_ok = 0
    first = ref.first_date
    first_complete = R.monday(first) if first.weekday() == 0 else R.monday(first) + timedelta(weeks=1)
    for r in sample.itertuples():
        o = pd.Timestamp(r.origin_week).date()
        expected = [
            ref.weekly_units.get((r.store, r.division, o - timedelta(weeks=k)), 0)
            if o - timedelta(weeks=k) >= first_complete
            else None
            for k in range(4)
        ]
        got = [r.units_lag_0, r.units_lag_1, r.units_lag_2, r.units_lag_3]
        lags = all((e is None and pd.isna(g)) or (e is not None and g == e) for g, e in zip(got, expected, strict=True))
        known = [e for e in expected if e is not None]
        roll = abs(r.units_roll_mean_4 - sum(known) / len(known)) < 1e-9
        lag_ok += lags and roll
    v.check(
        "forecast",
        "sampled lag and rolling features = raw weekly history up to the origin (no future data)",
        len(sample),
        lag_ok,
        "recomputed from raw weekly sums for 400 random rows",
    )
    m = _delta(settings, "gold", "forecast_metrics")
    ov = m[(m["level"] == "overall")].set_index(["window", "model"])
    recomputed = (
        bt.assign(e=(bt["forecast"] - bt["actual"]).abs())
        .groupby(["window", "model"])
        .agg(e=("e", "sum"), a=("actual", "sum"))
    )
    wape_ok = all(abs(recomputed.loc[k, "e"] / recomputed.loc[k, "a"] - ov.loc[k, "wape"]) < 1e-9 for k in ov.index)
    v.check(
        "forecast",
        "reported WAPE = sum|error| / sum(actual) recomputed from backtest rows",
        True,
        wape_ok,
        "independent groupby over forecast_backtest",
        ok=wape_ok,
    )

    # 9. Dashboard metric reconciliation ---------------------------------------------------
    sys.path.insert(0, str(REPO_ROOT / "BI"))
    from retailiq_bi import data as bi_data
    from retailiq_bi import queries as Q

    con = bi_data.connect(settings.lakehouse_root)
    k = Q.sales_kpis(con, Q.Filters())
    v.check("dashboard", "Net sales KPI", _money(ref.net_sales), _money(k["net_sales"]), "raw Decimal sum")
    v.check("dashboard", "Gross units KPI", ref.gross_units, int(k["gross_units"]), "raw integer sum")
    v.check(
        "dashboard",
        "Return rate KPI",
        round(ref.return_units / ref.gross_units, 10),
        round(float(k["return_rate"]), 10),
        "return units / gross units",
    )
    v.check(
        "dashboard",
        "Gross margin KPI",
        round(float(ref.margin / ref.net_sales), 10),
        round(float(k["gross_margin_pct"]), 10),
        "(sales - COGS) / sales",
    )
    pos = R.position_at_end(ref)
    inv = Q.inventory_position(con, Q.Filters())
    v.check(
        "dashboard",
        "Available units at data end",
        pos["available_units"],
        int(inv["available_units"]),
        "bisect lookup of the state covering the data end date, clipped at 0",
    )
    v.check(
        "dashboard",
        "Out-of-stock store-SKUs with demand in the last 4 weeks",
        pos["oos_recent_demand"],
        int(inv["oos_recent_demand"]),
        "state at data end <= 0 and raw units in last 28 days > 0",
    )
    v.check(
        "dashboard",
        "Negative book-stock store-SKUs",
        pos["negative_book_stock"],
        int(inv["negative_book_stock"]),
        "state at data end < 0",
    )
    v.check(
        "dashboard",
        "Out-of-stock store-SKUs whose SKU is idle at another store",
        pos["oos_with_idle_elsewhere"],
        int(Q.transfer_summary(con, Q.Filters())["with_idle_elsewhere"]),
        "set logic over bisect-derived end positions and raw 8-week sales",
    )
    rank = Q.store_ranking(con, Q.Filters())
    top = sorted(ref.store_net_sales.items(), key=lambda kv: kv[1], reverse=True)[:5]
    v.check(
        "dashboard",
        "Top-5 store ranking",
        [s for s, _ in top],
        rank["store"].head(5).tolist(),
        "sorted raw Decimal sums by store",
    )
    div_filter = Q.Filters(divisions=("Junior Apparel",))
    jr = sum(x for (s, d, w), x in ref.weekly_units.items() if d == "Junior Apparel")
    v.check(
        "dashboard",
        "Division filter: Junior Apparel gross units",
        jr,
        int(Q.sales_kpis(con, div_filter)["gross_units"]),
        "raw sum restricted to the division",
    )

    # 10. PostgreSQL -------------------------------------------------------------------------
    if skip_postgres:
        v.skip("postgres", "all PostgreSQL checks", "--skip-postgres")
    else:
        try:
            import psycopg

            with psycopg.connect(settings.postgres.conninfo(), connect_timeout=10) as conn:
                q = lambda sql: conn.execute(sql).fetchone()  # noqa: E731
                v.check(
                    "postgres",
                    "sales_line rows",
                    ref.sales_rows,
                    q("SELECT count(*) FROM retail.sales_line")[0],
                    "count(*)",
                )
                v.check(
                    "postgres",
                    "inventory_state rows",
                    ref.inventory_rows,
                    q("SELECT count(*) FROM retail.inventory_state")[0],
                    "count(*)",
                )
                v.check(
                    "postgres",
                    "net sales",
                    _money(ref.net_sales),
                    _money(q("SELECT sum(sales_amount) FROM retail.sales_line")[0]),
                    "sum()",
                )
                v.check(
                    "postgres",
                    "products / stores",
                    (len(ref.products), len(ref.stores)),
                    q("SELECT (SELECT count(*) FROM retail.product), (SELECT count(*) FROM retail.store)"),
                    "count(*)",
                    ok=q("SELECT (SELECT count(*) FROM retail.product)")[0] >= len(ref.products)
                    and q("SELECT count(*) FROM retail.store")[0] == len(ref.stores),
                )
                orphans = q("""SELECT
                    (SELECT count(*) FROM retail.sales_line s LEFT JOIN retail.product p USING (product_id)
                       WHERE p.product_id IS NULL),
                    (SELECT count(*) FROM retail.sales_line s LEFT JOIN retail.store t USING (store_id)
                       WHERE t.store_id IS NULL),
                    (SELECT count(*) FROM retail.inventory_state i LEFT JOIN retail.product p USING (product_id)
                       WHERE p.product_id IS NULL),
                    (SELECT count(*) FROM retail.product p LEFT JOIN retail.segment g USING (segment_id)
                       WHERE g.segment_id IS NULL)""")
                v.check(
                    "postgres",
                    "orphan foreign keys (sales->product, sales->store, inventory->product, product->segment)",
                    (0, 0, 0, 0),
                    tuple(orphans),
                    "LEFT JOIN ... IS NULL",
                )
                overlaps = q(OVERLAP_SQL)[0]
                v.check("postgres", "overlapping inventory intervals", 0, overlaps, "self-join on daterange &&")
                pk = q("""SELECT count(*) - count(DISTINCT (transaction_date, store_id, product_id, channel_id,
                                 price_status_id, is_return)) FROM retail.sales_line""")[0]
                v.check("postgres", "sales_line business-key duplicates", 0, pk, "count - count(DISTINCT key)")
                weekly = conn.execute(PG_WEEKLY_SQL).fetchall()
                pg_map = {(a, b, c): int(x) for a, b, c, x in weekly if x}
                v.check(
                    "postgres",
                    "SQL weekly aggregation (3NF joins) = raw weekly units",
                    len(ref_weekly),
                    sum(1 for kk, x in ref_weekly.items() if pg_map.get(kk) == x),
                    "GROUP BY over the normalized hierarchy",
                )
        except Exception as exc:  # noqa: BLE001
            v.check("postgres", "PostgreSQL reachable", "reachable", f"error: {exc}"[:200], "psycopg connect")

    # 11. Secrets and packaging --------------------------------------------------------------
    try:
        tracked = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,  # noqa: S607
            check=True,
        ).stdout.split("\x00")
        tracked = [f for f in tracked if f]  # NUL-separated: file names may contain spaces
        bad = [
            f
            for f in tracked
            if re.search(
                r"(^|/)(\.env|deploy\.env|terraform\.tfvars|pg_password\.txt)$|"
                r"\.tfstate|\.pem$|credentials.*\.json",
                f,
            )
        ]
        v.check("security", "no secret or state files tracked in git", [], bad, "git ls-files")
        secret_rx = re.compile(
            r"(AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36}|"
            r"AIza[0-9A-Za-z_-]{35})"
        )
        hits = [
            f
            for f in tracked
            if Path(REPO_ROOT, f).suffix not in {".png", ".pptx", ".pdf", ".jar", ".docx"}
            and secret_rx.search(Path(REPO_ROOT, f).read_text(encoding="utf-8", errors="ignore"))
        ]
        v.check("security", "no credential patterns in tracked files", [], hits, "regex scan (AWS, GitHub, GCP keys)")
        raw = [f for f in tracked if f.endswith(".csv") and not f.startswith("Scripts/tests/fixtures/")]
        v.check("security", "raw source data not committed (retrieved from Mendeley instead)", [], raw, "git ls-files")
    except (OSError, subprocess.CalledProcessError):
        v.skip("security", "git-tracked file scan", "not a git checkout")
    compose_file = REPO_ROOT / "Docker" / "docker-compose.yml"
    if compose_file.exists():
        env_text = json.dumps(yaml.safe_load(compose_file.read_text(encoding="utf-8")))
        secret_only = "POSTGRES_PASSWORD_FILE" in env_text and '"POSTGRES_PASSWORD":' not in env_text
        v.check(
            "security",
            "compose passes the database password only as a secret file",
            True,
            secret_only,
            "parsed docker-compose.yml",
            ok=secret_only,
        )
    else:
        v.skip("security", "compose secret handling", "compose file not present (running inside the image)")

    # Report ---------------------------------------------------------------------------------
    seconds = round(time.perf_counter() - t0, 1)
    summary = pd.Series([r.status for r in v.results]).value_counts().to_dict()
    out = Path(settings.local_reports_dir, "validation")
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "batch_id": manifest["batch_id"],
        "seconds": seconds,
        "summary": summary,
        "results": [asdict(r) for r in v.results],
    }
    (out / "verification_report.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    lines = [
        "# Independent verification report",
        "",
        f"Generated {payload['generated_at']} by `python -m verification.verify_all` for batch "
        f"`{manifest['batch_id']}` in {seconds}s.",
        "",
        "Reference values come from the raw source files through `verification/reference.py` (Python standard "
        "library only, no pipeline code). Delta tables are read with delta-rs instead of Spark; PostgreSQL is "
        "checked with independent SQL.",
        "",
        f"**Summary:** {summary}",
        "",
        "| Category | Check | Status | Expected | Actual | Method |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in v.results:
        exp = r.expected if len(r.expected) < 90 else r.expected[:87] + "..."
        act = r.actual if len(r.actual) < 90 else r.actual[:87] + "..."
        lines.append(f"| {r.category} | {r.check} | **{r.status}** | {exp} | {act} | {r.method} |")
    (out / "verification_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Verification: {summary} ({seconds}s) -> {out / 'verification_report.md'}")
    for r in v.results:
        if r.status == "FAIL":
            print(f"FAIL [{r.category}] {r.check}: expected {r.expected} got {r.actual}")
    return 1 if summary.get("FAIL") else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env-file", action="append", default=[])
    parser.add_argument("--skip-postgres", action="store_true")
    args = parser.parse_args()
    from retailiq.pipeline import load_env_file, sync_reports

    for f in args.env_file:
        load_env_file(f)
    settings = load_settings()
    if settings.reports_are_remote:
        sync_reports(settings, "down")
    code = run(skip_postgres=args.skip_postgres)
    if settings.reports_are_remote:
        sync_reports(settings, "up")
    return code


if __name__ == "__main__":
    sys.exit(main())
