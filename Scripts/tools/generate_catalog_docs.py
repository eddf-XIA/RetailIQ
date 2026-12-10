"""Generate data dictionaries and the ERD from the implemented system (not from hand-written specs).

    python Scripts/tools/generate_catalog_docs.py --env-file .local/postgres.env [--mmdc <path-to-mmdc>]

Writes to Docs/generated/catalog/:
  source_data_dictionary.md     source contract + profiled completeness/cardinality
  oltp_data_dictionary.md       PostgreSQL tables, columns, constraints, indexes, row counts (live catalog)
  lakehouse_data_dictionary.md  every Delta table: grain, partitioning, version, rows, schema
  oltp_erd.mmd (+ .png/.svg)    Mermaid ER diagram generated from information_schema / pg_catalog
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts"))

from deltalake import DeltaTable  # noqa: E402
from retailiq.config import load_settings  # noqa: E402
from retailiq.oltp.load import connect  # noqa: E402
from retailiq.pipeline import load_env_file  # noqa: E402
from retailiq.quality.contracts import CONTRACTS  # noqa: E402

OUT = ROOT / "Docs" / "generated" / "catalog"
COLUMNS_SQL = """
SELECT column_name, data_type, is_nullable, column_default, is_generated, generation_expression,
       col_description(format('%%I.%%I', table_schema, table_name)::regclass::oid, ordinal_position)
FROM information_schema.columns
WHERE table_schema = %s AND table_name = %s
ORDER BY ordinal_position
"""

LAKE_GRAIN = {
    ("bronze", "sales_raw"): "One row per source sales line per batch, all values as delivered text + lineage",
    ("bronze", "inventory_raw"): "One row per source inventory row per batch, text as delivered + lineage",
    ("silver", "sales_line"): "One typed sales line; key (transaction_date, store, product_no, sales_channel, "
    "sales_type, is_return)",
    ("silver", "inventory_state"): "One typed on-hand state; key (store, product_no, sales_channel, valid_from)",
    ("silver", "product"): "One row per SKU (product_no) with parsed hierarchy codes",
    ("silver", "store"): "One row per store",
    ("silver", "quarantine"): "One row per source row that failed a hard rule (with failed_rules)",
    ("gold", "dim_date"): "One row per calendar day (data coverage + forecast horizon)",
    ("gold", "dim_store"): "One row per store version (SCD Type 2)",
    ("gold", "dim_product"): "One row per SKU version (SCD Type 2)",
    ("gold", "dim_price_status"): "One row per price status",
    ("gold", "fact_sales_line"): "One row per source sales line (atomic transaction fact)",
    ("gold", "fact_inventory_daily"): "One row per store x SKU x day with a recorded on-hand state (periodic snapshot)",
    ("gold", "mart_store_division_weekly"): "One row per store x division x Monday-start week (zero-filled grid)",
    ("gold", "feature_store_division_weekly"): "One row per store x division x complete origin week (features + "
    "targets y_lead_1..4)",
    ("gold", "mart_inventory_risk_store_sku"): "One row per store x SKU as of the data end date",
    ("gold", "forecast_backtest"): "One row per window x origin x target week x horizon x series x model",
    ("gold", "forecast_metrics"): "One row per window x model x breakdown level x segment",
    ("gold", "forecast_future"): "One row per series x forward target week (champion model)",
    ("gold", "forecast_model_registry"): "One row per evaluated model",
    ("gold", "mart_replenishment_store_division"): "One row per store x division as of the data end date",
    ("gold", "ops_dq_results"): "One row per data-quality check of the batch",
    ("ops", "pipeline_runs"): "One row per pipeline run",
    ("ops", "table_versions"): "One row per Delta table per pipeline run",
    ("ops", "reconciliation"): "One row per layer x reconciled metric",
}


def _md(cols: list[str], rows: list) -> str:
    out = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    out += ["| " + " | ".join("" if v is None else str(v).replace("|", "\\|") for v in r) + " |" for r in rows]
    return "\n".join(out)


def source_dictionary(settings) -> str:
    prof_path = Path(settings.local_reports_dir, "profiling", "data_profile.json")
    prof = json.loads(prof_path.read_text(encoding="utf-8")) if prof_path.exists() else {"columns": {}}
    lines = [
        "# Source data dictionary",
        "",
        "Generated from the data contract (`retailiq/quality/contracts.py`) and the profiling run.",
        "Source: Smith (2026), Retail Transactions and Stocks Data v1, Mendeley Data, "
        "doi:10.17632/27x8mjm8k4.1, CC BY 4.0.",
        "",
    ]
    for entity, cols in CONTRACTS.items():
        stats = {c["column"]: c for c in prof["columns"].get(entity, [])}
        lines += [f"## {entity} (`retail_{entity}_ml_apl.csv`)", ""]
        rows = []
        for c in cols:
            s = stats.get(c.name, {})
            rows.append(
                (
                    f"`{c.source}`",
                    f"`{c.name}`",
                    c.kind,
                    "yes" if c.nullable else "no",
                    s.get("null_pct", ""),
                    s.get("distinct", ""),
                    c.description,
                )
            )
        lines += [
            _md(["Source column", "Canonical name", "Type", "Nullable", "Null %", "Distinct", "Meaning"], rows),
            "",
        ]
    return "\n".join(lines)


def oltp_catalog(settings) -> tuple[str, str]:
    with connect(settings) as conn:
        q = lambda sql, *p: conn.execute(sql, p).fetchall()  # noqa: E731
        tables = [
            r[0]
            for r in q("""SELECT table_name FROM information_schema.tables
                                     WHERE table_schema = 'retail' AND table_type = 'BASE TABLE' ORDER BY 1""")
        ]
        audit = [
            r[0]
            for r in q("""SELECT table_name FROM information_schema.tables
                                    WHERE table_schema = 'audit' AND table_type = 'BASE TABLE' ORDER BY 1""")
        ]
        pk = {
            (r[0], r[1])
            for r in q("""SELECT tc.table_name, kcu.column_name FROM information_schema.table_constraints tc
                 JOIN information_schema.key_column_usage kcu USING (constraint_schema, constraint_name)
                 WHERE tc.table_schema IN ('retail','audit') AND tc.constraint_type = 'PRIMARY KEY'""")
        }
        fks = q("""SELECT con.conrelid::regclass::text, a.attname, con.confrelid::regclass::text, af.attname
                   FROM pg_constraint con
                   JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY (con.conkey)
                   JOIN pg_attribute af ON af.attrelid = con.confrelid AND af.attnum = ANY (con.confkey)
                   WHERE con.contype = 'f' AND con.connamespace IN ('retail'::regnamespace, 'audit'::regnamespace)
                   ORDER BY 1, 2""")
        fk_cols = {(t.split(".")[-1], c): f"{rt.split('.')[-1]}.{rc}" for t, c, rt, rc in fks}
        uq = {
            (r[0], r[1])
            for r in q("""SELECT tc.table_name, kcu.column_name FROM information_schema.table_constraints tc
                 JOIN information_schema.key_column_usage kcu USING (constraint_schema, constraint_name)
                 WHERE tc.table_schema = 'retail' AND tc.constraint_type = 'UNIQUE'
                   AND (SELECT count(*) FROM information_schema.key_column_usage k2
                        WHERE k2.constraint_name = tc.constraint_name) = 1""")
        }
        constraints = q("""SELECT conrelid::regclass::text, conname, contype, pg_get_constraintdef(oid)
                           FROM pg_constraint WHERE connamespace = 'retail'::regnamespace AND contype IN ('u','c','x')
                           ORDER BY 1, 2""")
        indexes = q(
            """SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'retail' ORDER BY 1, 2"""
        )
        comments = {
            r[0]: r[1]
            for r in q("""SELECT c.relname, obj_description(c.oid) FROM pg_class c
                    WHERE c.relnamespace = 'retail'::regnamespace AND obj_description(c.oid) IS NOT NULL""")
        }
        version = q("SELECT version()")[0][0]

        lines = [
            "# OLTP data dictionary (PostgreSQL)",
            "",
            f"Generated from the live catalog of `{settings.postgres.database}` ({version.split(',')[0]}).",
            "PK = primary key, FK = foreign key, UK = single-column unique key.",
            "",
        ]
        mer = ["erDiagram"]
        for schema, names in (("retail", tables), ("audit", audit)):
            for t in names:
                cols = q(
                    COLUMNS_SQL,
                    schema,
                    t,
                )
                n = q(f"SELECT count(*) FROM {schema}.{t}")[0][0]
                lines += [
                    f"## {schema}.{t}",
                    "",
                    f"Rows: **{n:,}**" + (f" · {comments[t]}" if t in comments else ""),
                    "",
                ]
                rows = []
                for name, dtype, nullable, default, generated, gen_expr, comment in cols:
                    keys = ",".join(
                        k
                        for k, ok in (("PK", (t, name) in pk), ("FK", (t, name) in fk_cols), ("UK", (t, name) in uq))
                        if ok
                    )
                    extra = f"GENERATED {gen_expr}" if generated == "ALWAYS" else (default or "")
                    rows.append(
                        (f"`{name}`", dtype, nullable, keys, fk_cols.get((t, name), ""), extra[:60], comment or "")
                    )
                lines += [
                    _md(["Column", "Type", "Nullable", "Key", "References", "Default / generated", "Comment"], rows),
                    "",
                ]
                cons = [
                    (name, {"u": "UNIQUE", "c": "CHECK", "x": "EXCLUDE"}[ct], d)
                    for tt, name, ct, d in constraints
                    if tt.split(".")[-1] == t
                ]
                if cons:
                    lines += ["Constraints:", "", _md(["Name", "Type", "Definition"], cons), ""]
                idx = [(i, d.split(" USING ")[-1]) for tt, i, d in indexes if tt == t]
                if idx:
                    lines += ["Indexes:", "", _md(["Index", "Definition"], idx), ""]
                if schema == "retail":
                    mer.append(f"  {t.upper()} {{")
                    for name, dtype, *_ in cols:
                        mark = " ".join(
                            k
                            for k, ok in (
                                ("PK", (t, name) in pk),
                                ("FK", (t, name) in fk_cols),
                                ("UK", (t, name) in uq),
                            )
                            if ok
                        )
                        mer.append(f"    {dtype.replace(' ', '_')} {name}{(' ' + mark) if mark else ''}")
                    mer.append("  }")
        for tbl, col, rt, _rc in fks:
            child, parent = tbl.split(".")[-1], rt.split(".")[-1]
            if tbl.startswith("audit") or rt.startswith("audit"):
                continue
            nullable = q(
                """SELECT is_nullable FROM information_schema.columns
                            WHERE table_schema='retail' AND table_name=%s AND column_name=%s""",
                child,
                col,
            )[0][0]
            left = "|o" if nullable == "YES" else "||"
            mer.append(f'  {parent.upper()} {left}--o{{ {child.upper()} : "{col}"')
    return "\n".join(lines), "\n".join(mer) + "\n"


def lakehouse_dictionary(settings) -> str:
    lines = [
        "# Lakehouse data dictionary (Delta Lake)",
        "",
        f"Generated from the Delta transaction logs under `{settings.lakehouse_root}`.",
        "",
    ]
    for (layer, table), grain in LAKE_GRAIN.items():
        uri = settings.lake_path(layer, table).replace("\\", "/")
        try:
            dt = DeltaTable(uri)
        except Exception as exc:  # noqa: BLE001 - table not materialised in this environment
            lines += [f"## {layer}.{table}", "", f"_Not present: {type(exc).__name__}_", ""]
            continue
        meta = dt.metadata()
        schema = dt.schema().to_arrow()
        rows = dt.to_pyarrow_dataset().count_rows()
        lines += [
            f"## {layer}.{table}",
            "",
            f"- Grain: {grain}",
            f"- Rows: **{rows:,}** · Delta version {dt.version()} · partitioned by "
            f"{', '.join(meta.partition_columns) or 'none'}",
            "",
            _md(["Column", "Type", "Nullable"], [(f"`{f.name}`", str(f.type), f.nullable) for f in schema]),
            "",
        ]
    return "\n".join(lines)


def render(mmd: Path, mmdc: str | None) -> None:
    if not mmdc:
        return
    chrome = os.environ.get("CHROME_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    cfg = OUT / "puppeteer.json"
    cfg.write_text(json.dumps({"executablePath": chrome, "args": ["--no-sandbox"]}), encoding="utf-8")
    theme = OUT / "mermaid-theme.json"
    theme.write_text(
        json.dumps(
            {
                "theme": "base",
                "themeVariables": {
                    "fontFamily": "Arial",
                    "primaryColor": "#FFFFFF",
                    "primaryBorderColor": "#315BCD",
                    "primaryTextColor": "#202124",
                    "lineColor": "#62666D",
                    "tertiaryColor": "#F5F6F8",
                },
            }
        ),
        encoding="utf-8",
    )
    for fmt in ("svg", "png"):
        subprocess.run(
            [
                mmdc,
                "-i",
                str(mmd),
                "-o",
                str(mmd.with_suffix(f".{fmt}")),
                "-p",
                str(cfg),
                "-c",
                str(theme),
                "-b",
                "white",
                "-s",
                "2" if fmt == "png" else "1",
                "-w",
                "2400",
            ],
            check=True,
            shell=os.name == "nt",
        )
    cfg.unlink()
    theme.unlink()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", action="append", default=[])
    parser.add_argument("--mmdc", help="path to mermaid-cli (mmdc) for PNG/SVG rendering")
    args = parser.parse_args()
    for f in args.env_file:
        load_env_file(f)
    settings = load_settings()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "source_data_dictionary.md").write_text(source_dictionary(settings), encoding="utf-8")
    oltp_md, erd = oltp_catalog(settings)
    (OUT / "oltp_data_dictionary.md").write_text(oltp_md, encoding="utf-8")
    (OUT / "oltp_erd.mmd").write_text(erd, encoding="utf-8")
    (OUT / "lakehouse_data_dictionary.md").write_text(lakehouse_dictionary(settings), encoding="utf-8")
    render(OUT / "oltp_erd.mmd", args.mmdc)
    print(f"Catalog docs written to {OUT}")


if __name__ == "__main__":
    main()
