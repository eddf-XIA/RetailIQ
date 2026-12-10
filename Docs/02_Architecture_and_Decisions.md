# Architecture and decision records

## 1. System overview

![RetailIQ architecture](diagrams/architecture.png)

RetailIQ is **local-first and cloud-ready**. The same code and the same container images run in three profiles:

| Profile | Where | Storage | Compute | Status |
| --- | --- | --- | --- | --- |
| Local Execution Environment (native) | Windows/Linux/macOS workstation | local filesystem + PostgreSQL 17 | Spark `local[*]` | Run end to end on the full dataset, twice |
| Local Execution Environment (containers) | Docker Compose | named volumes + PostgreSQL 17 container | Spark `local[*]` in the pipeline image | Run end to end in GitHub Actions (Linux runners) |
| Production Deployment Profile | Google Cloud | GCS + Cloud SQL | Cloud Run jobs + Dataproc Serverless | Terraform and scripts statically validated, not applied |

Configuration is entirely environment-driven (`RETAILIQ_*` variables, see `Scripts/retailiq/config.py`). Paths can be
local or `gs://` URIs, and secrets arrive as files (Docker secret, Secret Manager volume).

## 2. Decision records

### ADR-01 Data source: Mendeley "Retail Transactions and Stocks Data", not Kaggle Favorita

- **Context.** The Week 4 planning note and proposal slides 6-9 describe the Kaggle Corporación Favorita grocery
  dataset (stores, holidays, transactions files, `FACT_TRANSACTIONS`). The files actually supplied are the Mendeley
  dataset (DOI 10.17632/27x8mjm8k4.1): apparel and footwear sales and inventory for 40 stores.
- **Decision.** Use the supplied Mendeley dataset only. Do not join any Favorita data: the two share no keys, stores,
  products, dates or geography, so any join would be fabricated.
- **Consequences.** The industry is retail apparel and footwear, not grocery. No holiday, oil-price or transactions
  tables exist, so holiday effects come from a documented US calendar (supported by the two closure days,
  Thanksgiving and Christmas). The rich inventory history enables stock-position analytics that Favorita could not.

### ADR-02 Analytical store: Spark + Delta Lake Lakehouse instead of Snowflake

- **Context.** The proposal planned Snowflake. The specification accepts either a Snowflake star schema or a
  Databricks/Spark/Delta Medallion Lakehouse. The team has no Snowflake account or cloud credits for the build.
- **Decision.** Apache Spark 4.2 + Delta Lake 4.4 with Bronze/Silver/Gold layers, and a dimensional star schema in
  Gold (so the star-schema design from the proposal is kept, on an open table format).
- **Rationale.**
  1. *Reproducibility:* open-source engines run identically on a laptop, in Docker, in GitHub Actions and on
     Dataproc. No trial account or credentials are needed to grade or rerun the project.
  2. *Portability:* Delta tables are Parquet + a JSON transaction log in plain object storage (GCS, S3, local) with
     no vendor lock-in. The same tables are read by Spark (pipeline) and by delta-rs (dashboard, verification).
  3. *Lakehouse capabilities used:* ACID MERGE upserts, `replaceWhere` partition overwrites, schema enforcement,
     time travel and commit history (lineage in `ops/table_versions`), and SCD Type 2 via MERGE.
  4. *Cloud parity:* versions are pinned to Google's Managed Spark (Dataproc Serverless) runtime 4.0, which ships
     Spark 4.2.0 and Delta Lake 4.4.0, so the production profile needs no custom images.
- **Trade-offs.** Snowflake would give managed concurrency, RBAC and zero-ops clustering. Here those are covered by
  GCS IAM plus a read-only dashboard service account. Interactive SQL over Gold uses DuckDB in the dashboard rather
  than a warehouse.

### ADR-03 Two stores with distinct jobs (OLTP vs. Lakehouse)

| Concern | PostgreSQL OLTP (`retail` schema) | Delta Lakehouse (Gold) |
| --- | --- | --- |
| Purpose | System of record for operational reads and writes; integrity enforcement | Analytics, history, features, forecasts, dashboard |
| Model | 3NF, 12 tables, surrogate keys, FKs | Star schema + marts, denormalized for scans |
| Integrity | Declarative: PK, FK, UNIQUE business keys, CHECK, GiST `EXCLUDE` against overlapping inventory intervals, generated columns | Contracts + quarantine in Silver, MERGE on business keys, reconciliation |
| Workload | Point lookups, small transactions, interval containment (`daterange @>`) | Full scans, window functions, 9.4M-row daily snapshot expansion |
| Change handling | Type 1 (current state); history is the transaction itself | SCD Type 2 dimensions; Delta time travel |
| Scale-out | Vertical (Cloud SQL tier) | Horizontal (Dataproc Serverless executors) |

Both stores load from the same verified landing files and are reconciled metric by metric (40/40 equal). The
dashboard reads only the Lakehouse, so analytical queries never load the operational database.

### ADR-04 Forecasting grain: store x division x week

Store x SKU x week is 4.7% non-zero, while store x division x week is 86% non-zero with about 23 units per week.
Forecasts are made at the grain that carries signal. SKU-level decisions use rule-based risk indicators instead of
noisy SKU forecasts. See `06_Forecasting_Methodology.md`.

### ADR-05 Inventory semantics: end-of-day states with validity intervals

Profiling showed that on 86.1% of store-SKU-days with sales, the previous day's on-hand minus the same day's on-hand
equals net units sold. In 99.6% of transitions from a recorded state to no state, the prior quantity equals the units
sold that day. Inventory rows are therefore modeled as end-of-day states valid from `Start Date` to `End Date`
(inclusive). The opening stock of day *d* is the state covering *d-1*. Days after a sell-through with no state are
labeled **inferred zero**, never silently filled. This rule raises the explained sales-to-inventory linkage from
73.63% (naive same-day join) to 96.02%.

### ADR-06 Windows host compatibility without unsigned binaries

Spark's Hadoop client calls `winutils.exe` and `hadoop.dll` for POSIX permissions on Windows, and Apache does not
publish them. Instead of downloading community-built binaries, `Scripts/tools/winfs` adds two small, auditable Java
classes that make permission and ownership changes no-ops and list directories with `java.io.File`. They are loaded
only when `os.name == "nt"`. Linux, Docker, CI and Dataproc use unmodified Hadoop.

### ADR-07 Dashboard serving: delta-rs + DuckDB instead of a Spark session

A JVM per dashboard session would add seconds of start-up time and around 1 GB of memory, which is unsuitable for a
scale-to-zero Cloud Run service. The dashboard reads Gold Delta tables with delta-rs, materializes them into an
in-memory DuckDB database (about 250k rows; the 9.4M-row snapshot fact is not served), and runs named SQL queries
(`BI/retailiq_bi/queries.py`). The verification suite calls the same queries and compares the results with
independent recomputations.

### ADR-08 Idempotency and incremental processing

| Layer | Mechanism | Rerun effect | New batch effect |
| --- | --- | --- | --- |
| Landing | SHA-256 match then reuse; deterministic batch id from content hashes | no write | new immutable folder |
| PostgreSQL | `ON CONFLICT` on natural/business keys inside one transaction | 0 inserted, 0 updated | only new keys inserted; closed intervals updated |
| Bronze | partitioned by `_batch_id`, `replaceWhere` on own batch | same partition rewritten | new partition appended |
| Silver | MERGE on business key + content hash; reads only the current batch | 0 inserted, 0 updated | inserts new rows, updates changed rows |
| Gold dims | SCD2 MERGE on `attr_hash` | 0 new, 0 changed | closes changed versions, opens new ones |
| Gold facts/marts | deterministic rebuild from Silver | identical row counts and values | recomputed |

Verified by rerunning the full pipeline (`Docs/08_Validation_and_Testing.md`): identical row counts, identical
forecast metrics, 0 rows inserted.

## 3. Why distributed compute at this volume

The source is 139 MB, which fits on one machine, so "big data" is not the justification. Spark is justified by
the Lakehouse semantics (ACID MERGE, schema enforcement, time travel, the same code path on Dataproc), and by one
genuinely wide transformation: expanding 284,755 validity intervals into a 9,366,984-row daily snapshot. All of this
runs in `local[*]` mode in about 4 minutes. Scaling to more stores or SKUs means changing the master (Dataproc
Serverless autoscaling executors). Tables are already partitioned by month (`fact_sales_line`,
`fact_inventory_daily`) and by batch (Bronze), so additional history prunes cleanly.

## 4. Technology versions (pinned)

| Component | Version | Why |
| --- | --- | --- |
| Python | 3.13 | Dataproc runtime 4.0 parity |
| Apache Spark (PySpark) | 4.2.0 | Dataproc runtime 4.0; highest version supported by delta-spark 4.4 |
| Delta Lake (delta-spark) | 4.4.0 | Dataproc runtime 4.0 |
| Java | 21 (Temurin) | Spark 4 supports 17/21 |
| PostgreSQL | 17.12 | Cloud SQL `POSTGRES_17` |
| pandas / NumPy / PyArrow | 2.3.3 / 2.3.5 / 23.0.1 | pandas 2.x kept for PySpark interop |
| scikit-learn | 1.8.0 | HistGradientBoostingRegressor (Poisson loss) |
| pandera | 0.36.0 | schema contracts |
| deltalake (delta-rs) / DuckDB | 1.7.0 / 1.4.4 | JVM-free serving and verification |
| Streamlit / Plotly | 1.68.0 / 6.7.0 | dashboard |
| Terraform / google provider | 1.17.3 / 8.12.0 | IaC |

Base images are pinned by digest in the Dockerfiles. GitHub Actions are pinned to commit SHAs.
